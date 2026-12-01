"""check-toolchain.py holds each dune project it is given to the pins in toolchain.json, and names every project that disagrees."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

OCAML = Path(__file__).resolve().parents[1] / "ocaml"
SCRIPT = OCAML / "check-toolchain.py"
PINS = json.loads((OCAML / "toolchain.json").read_text())


def check(*arguments):
    return subprocess.run([sys.executable, str(SCRIPT), *arguments], capture_output=True, text=True)


PINNED_LANGUAGE = ".".join(PINS["dune"].split(".")[:2])


def pinned_project(base, name, *, ocaml=PINS["ocaml"], admits=None, formatter_filter="with-test",
                   formatter_library=None, language=PINNED_LANGUAGE):
    """A dune project in base that states the pins, but for those given: its lock holds the
    compiler ocaml, and its package admits that one alone or the range admits gives."""
    root = base / name
    root.mkdir()
    library = f"\n  (ocamlformat-lib (= {formatter_library}))" if formatter_library else ""
    (root / "dune-project").write_text(
        f"{f'(lang dune {language})' if language else ''}\n(package\n (name {name})\n (depends\n  (ocaml {admits or f'(= {ocaml})'}){library}\n"
        f"  (ocamlformat (and :{formatter_filter} (= {PINS['ocamlformat']})))))\n")
    (root / "dune.lock").mkdir()
    (root / "dune.lock" / f"ocaml.{ocaml}.pkg").write_text("(version " + ocaml + ")\n")
    (root / "dune-workspace").write_text(
        f"(lang dune {PINNED_LANGUAGE})\n"
        f"(repository (name pinned) (url \"git+https://github.com/ocaml/opam-repository.git#{PINS['opamRepository']}\"))\n"
        f"(repository (name pinned-overlay) (url \"git+https://github.com/ocaml-dune/opam-overlays.git#{PINS['duneOverlay']}\"))\n"
        f"(repository (name xynolog-overlay) (url \"git+https://github.com/xynolog/opam-overlay.git#{PINS['xynologOverlay']}\"))\n")
    (root / ".ocamlformat").write_text(f"version={PINS['ocamlformat']}\n")
    return root


class CheckToolchain(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def project(self, name, **pins):
        return pinned_project(self.base, name, **pins)

    def test_projects_on_the_pins_agree(self):
        result = check(str(self.project("one")), str(self.project("two", formatter_library=PINS["ocamlformat"])))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_package_admits_a_range_and_its_lock_holds_the_pinned_compiler(self):
        result = check(str(self.project("ranged", admits="(>= 5.5)", formatter_filter="with-dev-setup")))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_compiler_is_the_one_the_lock_holds(self):
        result = check(str(self.project("ranged", ocaml="5.5.0", admits="(>= 5.5)")))
        self.assertEqual(result.returncode, 1)
        self.assertIn("ranged: the compiler is ['5.5.0']", result.stderr)

    def test_every_project_that_disagrees_is_named(self):
        result = check(str(self.project("one", ocaml="5.0.0")), str(self.project("two")),
                       str(self.project("three", formatter_library="0.1.0")))
        self.assertEqual(result.returncode, 1)
        self.assertIn("one: the compiler is ['5.0.0']", result.stderr)
        self.assertIn("three: ocamlformat-lib is ['0.1.0']", result.stderr)
        self.assertNotIn("two:", result.stderr)

    def test_dune_s_language_may_be_older_than_the_pinned_dune(self):
        major, minor = map(int, PINNED_LANGUAGE.split("."))
        result = check(str(self.project("older", language=f"{major}.{minor - 1}")))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_dune_s_language_may_not_be_newer_than_the_pinned_dune(self):
        major, minor = map(int, PINNED_LANGUAGE.split("."))
        result = check(str(self.project("newer", language=f"{major}.{minor + 1}")))
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"newer: dune's language is ['{major}.{minor + 1}'], not one at most the pinned dune's {PINNED_LANGUAGE}",
                      result.stderr)

    def test_dune_s_language_is_named(self):
        result = check(str(self.project("unnamed", language=None)))
        self.assertEqual(result.returncode, 1)
        self.assertIn("unnamed: dune's language is [], not one at most", result.stderr)

    def test_the_base_image_is_the_pinned_one(self):
        result = check("--base-image")
        self.assertEqual(result.stdout.strip(), PINS["baseImage"])

    def test_no_project_is_a_usage_error(self):
        self.assertNotEqual(check().returncode, 0)


if __name__ == "__main__":
    unittest.main()
