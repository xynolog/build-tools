"""opam-overlay.py derives each overlay entry from its upstream opam file, rewriting only the url's src, and
holds a dune project to building through the pinned overlay with every locked source on GitHub."""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

OCAML = Path(__file__).resolve().parents[1] / "ocaml"
SCRIPT = OCAML / "opam-overlay.py"
spec = importlib.util.spec_from_file_location("opam_overlay", SCRIPT)
overlay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(overlay)

SHA512 = "ab" + "0" * 126
SHA256 = "cd" + "0" * 62
UPSTREAM = (
    'opam-version: "2.0"\n'
    'license: "LGPL-2.0-only"\n'
    'url {\n'
    '  src:\n'
    '    "https://gitlab.inria.fr/fpottier/fix/-/archive/1/archive.tar.gz"\n'
    '  checksum: [\n'
    '    "md5=00000000000000000000000000000000"\n'
    f'    "sha512={SHA512}"\n'
    '  ]\n'
    '}\n'
    'extra-source "patch" {\n'
    '  src: "https://example.org/patch"\n'
    '}\n'
)
ASSET = f"sha512-{SHA512}.tar.gz"


def run(*arguments):
    return subprocess.run([sys.executable, str(SCRIPT), *arguments], capture_output=True, text=True)


class Entry(unittest.TestCase):
    def test_only_the_url_src_is_rewritten_to_the_asset_named_by_the_strongest_checksum(self):
        entry = overlay.Entry("fix.1", UPSTREAM)
        self.assertEqual(entry.asset, ASSET)
        self.assertEqual(entry.opam, UPSTREAM.replace(
            "https://gitlab.inria.fr/fpottier/fix/-/archive/1/archive.tar.gz", overlay.RELEASE + ASSET))
        self.assertIn('src: "https://example.org/patch"', entry.opam)

    def test_a_url_block_closed_on_its_last_line_and_a_single_checksum(self):
        upstream = ('license: ["ISC"]\nurl {\n  src: "https://erratique.ch/r-1.tbz"\n'
                    f'  checksum: "sha256={SHA256}"}}\ndescription: "{{"\n')
        entry = overlay.Entry("r.1", upstream)
        self.assertEqual(entry.asset, f"sha256-{SHA256}.tbz")
        self.assertEqual(entry.licenses, ["ISC"])
        self.assertTrue(entry.opam.endswith('description: "{"\n'))

    def test_an_archive_without_a_suffix_dune_unpacks_by_is_refused(self):
        with self.assertRaises(SystemExit):
            overlay.Entry("x.1", UPSTREAM.replace("archive.tar.gz", "archive"))

    def test_notice_has_a_row_per_archive_naming_each_package_it_serves(self):
        lib = UPSTREAM.replace("LGPL-2.0-only", "LGPL-2.0-only WITH OCaml-LGPL-linking-exception")
        text = overlay.notice([overlay.Entry("fixLib.1", lib), overlay.Entry("fix.1", UPSTREAM)])
        self.assertEqual(text.count(f"| `{ASSET}` |"), 1)
        self.assertIn("fix.1: LGPL-2.0-only<br>fixLib.1: LGPL-2.0-only WITH OCaml-LGPL-linking-exception", text)


class Differences(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        entry = overlay.Entry("fix.1", UPSTREAM)
        entry.path(self.root).parent.mkdir(parents=True)
        entry.path(self.root).write_text(entry.opam)
        (self.root / "NOTICE.md").write_text(overlay.notice([entry]))

    def test_the_derivation_has_no_differences(self):
        self.assertEqual(overlay.differences(self.root, {"fix.1": UPSTREAM}), [])

    def test_an_entry_whose_checksum_differs_from_upstreams_is_named(self):
        changed = UPSTREAM.replace(SHA512, "ef" + "0" * 126)
        found = overlay.differences(self.root, {"fix.1": changed})
        self.assertIn("fix.1: its entry is not the pinned opam file with src "
                      f"{overlay.RELEASE}sha512-ef{'0' * 126}.tar.gz", found)
        self.assertIn("NOTICE.md is not the one the entries derive", found)

    def test_an_entry_whose_upstream_moved_to_github_is_named(self):
        moved = UPSTREAM.replace("https://gitlab.inria.fr/fpottier/fix/-/archive/1/archive.tar.gz",
                                 "https://github.com/fpottier/fix/archive/1.tar.gz")
        found = overlay.differences(self.root, {"fix.1": moved})
        self.assertIn("fix.1: its archive is on GitHub (https://github.com/fpottier/fix/archive/1.tar.gz), "
                      "so its entry serves nothing", found)


class Projects(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def project(self, *, commit=None, first="xynolog-overlay", source="https://github.com/a/b/archive/1.tar.gz"):
        root = self.base / "project"
        (root / "dune.lock").mkdir(parents=True)
        (root / "dune-workspace").write_text(
            "(lang dune 3.24)\n"
            "(repository\n (name xynolog-overlay)\n"
            f" (url \"git+{overlay.REPOSITORY}.git#{commit or overlay.PINS['xynologOverlay']}\"))\n"
            f"(lock_dir\n (repositories {first} pinned))\n"
            "(lock_dir\n (path \"_build/.dev-tools.locks/ocamlformat\")\n (repositories xynolog-overlay pinned))\n")
        (root / "dune.lock" / "fix.1.pkg").write_text(
            f"(source\n (fetch\n  (url\n   {source})\n  (checksum\n   sha512={SHA512})))\n")
        return root

    def test_a_project_through_the_pinned_overlay_with_github_sources_agrees(self):
        result = run("projects", str(self.project()))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_project_pinning_another_overlay_commit_is_named(self):
        result = run("projects", str(self.project(commit="0" * 40)))
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"dune-workspace pins xynolog/opam-overlay at ['{'0' * 40}']", result.stderr)

    def test_a_lock_dir_listing_another_repository_first_is_named(self):
        result = run("projects", str(self.project(first="pinned-overlay")))
        self.assertEqual(result.returncode, 1)
        self.assertIn("(repositories pinned-overlay pinned) does not list xynolog-overlay, the overlay, first",
                      result.stderr)

    def test_a_source_off_github_is_named_as_a_package_to_add(self):
        upstream = "https://erratique.ch/software/fmt/releases/fmt-1.tbz"
        result = run("projects", str(self.project(source=upstream)))
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"fix.1.pkg fetches {upstream}, off GitHub: add fix.1 to xynolog/opam-overlay", result.stderr)

    def test_sources_reads_a_lock_directory_alone(self):
        lock = self.project(source="http://erratique.ch/h-1.tbz") / "dune.lock"
        result = run("sources", str(lock))
        self.assertEqual(result.returncode, 1)
        self.assertIn("fetches http://erratique.ch/h-1.tbz, off GitHub", result.stderr)

    def test_a_lock_directory_that_is_missing_or_locks_nothing_fails(self):
        empty = self.base / "empty"
        empty.mkdir()
        for lock in [empty, self.base / "missing"]:
            result = run("sources", str(lock))
            self.assertEqual(result.returncode, 1, lock)
            self.assertIn(f"{lock}: locks no package", result.stderr)

    def test_no_operands_is_a_usage_error(self):
        for arguments in [[], ["projects"], ["sources"], ["add", "overlay"], ["check", "extra"]]:
            self.assertNotEqual(run(*arguments).returncode, 0, arguments)


if __name__ == "__main__":
    unittest.main()
