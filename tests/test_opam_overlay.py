"""opam-overlay.py derives each overlay entry from its upstream opam file, rewriting only the url's src, and
holds a dune project to building through the pinned overlay with every locked source on GitHub.

The pinned repositories it reads are served here by git's own HTTP server, behind a GitHub that
refuses the requests a test says it does."""

import contextlib
import http.server
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from test_checkout_commit import GIT_ENV, git, temporary_directory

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


class GitHub(http.server.ThreadingHTTPServer):
    """The git repositories under a directory, served over HTTP but for the requests it refuses."""

    def __init__(self, repositories):
        super().__init__(("127.0.0.1", 0), Request)
        self.repositories = repositories
        self.refuses = lambda path: False
        self.refused = []


class Request(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path, _, query = self.path.partition("?")
        if self.server.refuses(path):
            self.server.refused.append(path)
            self.send_error(503, "Backend.max_conn reached")
            return
        answered = subprocess.run(
            ["git", "http-backend"],
            input=self.rfile.read(int(self.headers.get("Content-Length", 0))),
            env={**GIT_ENV, "GIT_PROJECT_ROOT": str(self.server.repositories), "GIT_HTTP_EXPORT_ALL": "1",
                 "REQUEST_METHOD": self.command, "PATH_INFO": path, "QUERY_STRING": query,
                 "CONTENT_TYPE": self.headers.get("Content-Type", ""),
                 "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding", ""),
                 "GIT_PROTOCOL": self.headers.get("Git-Protocol", "")},
            capture_output=True, check=True).stdout
        head, body = answered.split(b"\r\n\r\n", 1)
        headers = dict(line.split(": ", 1) for line in head.decode().split("\r\n"))
        self.send_response(int(headers.pop("Status", "200").split()[0]))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_GET

    def log_message(self, *arguments):
        pass


class PinnedRepositories(unittest.TestCase):
    """check and add, over an overlay of fix.1 and the pinned repositories GitHub serves."""

    def setUp(self):
        self.github = GitHub(temporary_directory(self))
        self.addCleanup(self.github.server_close)
        serving = threading.Thread(target=self.github.serve_forever)
        serving.start()
        self.addCleanup(serving.join)
        self.addCleanup(self.github.shutdown)
        config = temporary_directory(self) / "gitconfig"
        config.write_text(f'[url "http://127.0.0.1:{self.github.server_port}/"]\n  insteadOf = https://github.com/\n')
        self.slept = []
        entry = overlay.Entry("fix.1", UPSTREAM)
        self.files = {"packages/fix/fix.1/opam": entry.opam, "NOTICE.md": overlay.notice([entry])}
        for patch in (mock.patch.dict(os.environ, {**GIT_ENV, "GIT_CONFIG_GLOBAL": str(config)}),
                      mock.patch.object(overlay.time, "sleep", self.slept.append)):
            patch.start()
            self.addCleanup(patch.stop)
        self.pin(dune={}, opam={"packages/fix/fix.1/opam": UPSTREAM})

    def commit(self, name, files):
        repository = self.github.repositories / f"{name}.git"
        repository.mkdir(parents=True, exist_ok=True)
        git("init", "-q", cwd=repository)
        for path, text in {"repo": 'opam-version: "2.0"\n', **files}.items():
            (repository / path).parent.mkdir(parents=True, exist_ok=True)
            (repository / path).write_text(text)
        git("add", ".", cwd=repository)
        git("commit", "-q", "--allow-empty", "-m", "pinned", cwd=repository)
        return git("rev-parse", "HEAD", cwd=repository)

    def pin(self, *, dune, opam):
        """Pin the overlay's files, and each opam repository's, as the commits GitHub serves."""
        for patch in (mock.patch.dict(overlay.PINS, xynologOverlay=self.commit("xynolog/opam-overlay", self.files)),
                      mock.patch.object(overlay, "UPSTREAMS", [
                          (name, self.commit(name, files))
                          for name, files in (("ocaml-dune/opam-overlays", dune), ("ocaml/opam-repository", opam))])):
            patch.start()
            self.addCleanup(patch.stop)

    def run_main(self, *arguments):
        """What it prints, and what it says went wrong: the message it exits with, or None."""
        printed, failure = io.StringIO(), None
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            try:
                overlay.main([str(argument) for argument in arguments])
            except SystemExit as stopped:
                failure = stopped.code
        return printed.getvalue(), failure

    def test_check_passes_on_an_overlay_the_pinned_repositories_derive(self):
        printed, failure = self.run_main("check")
        self.assertIsNone(failure, printed)
        self.assertEqual(printed, "The pinned opam overlay is what the pinned opam repositories derive\n")
        self.assertEqual(self.slept, [])

    def test_check_names_an_entry_its_pinned_file_does_not_derive(self):
        self.pin(dune={}, opam={"packages/fix/fix.1/opam": UPSTREAM.replace("LGPL-2.0-only", "ISC")})
        printed, failure = self.run_main("check")
        self.assertEqual(failure, 1)
        self.assertIn("fix.1: its entry is not the pinned opam file", printed)

    def test_the_first_repository_that_has_a_version_gives_its_file(self):
        self.pin(dune={"packages/fix/fix.1/opam": UPSTREAM},
                 opam={"packages/fix/fix.1/opam": UPSTREAM.replace("LGPL-2.0-only", "ISC")})
        printed, failure = self.run_main("check")
        self.assertIsNone(failure, printed)

    def test_a_version_neither_repository_has_is_named(self):
        self.files["packages/fix/fix.2/opam"] = UPSTREAM
        self.pin(dune={}, opam={})
        self.assertEqual(self.run_main("check")[1], "fix.2: neither pinned repository has it")

    def test_add_writes_the_entry_the_pinned_file_derives(self):
        checkout = temporary_directory(self)
        printed, failure = self.run_main("add", checkout, "fix.1")
        self.assertIsNone(failure, printed)
        for path, text in self.files.items():
            self.assertEqual((checkout / path).read_text(), text)

    def test_a_repository_refused_once_is_asked_again(self):
        self.github.refuses = lambda path: path not in self.github.refused
        printed, failure = self.run_main("check")
        self.assertIsNone(failure, printed)
        self.assertEqual({path.split(".git/")[0] for path in self.github.refused},
                         {"/xynolog/opam-overlay", "/ocaml-dune/opam-overlays", "/ocaml/opam-repository"})
        self.assertIn("https://github.com/ocaml/opam-repository.git did not give", printed)
        self.assertIn("The requested URL returned error: 503\nAsking again in 2 s", printed)

    def test_a_repository_that_goes_on_refusing_fails_with_its_address_and_status(self):
        self.github.refuses = lambda path: path.startswith("/ocaml/opam-repository.git/")
        _, failure = self.run_main("check")
        self.assertIn(f"https://github.com/ocaml/opam-repository.git did not give {overlay.UPSTREAMS[1][1]}: ", failure)
        self.assertIn("The requested URL returned error: 503", failure)
        self.assertIn("It was asked 6 times", failure)
        self.assertEqual(self.slept, [2, 4, 8, 16, 32])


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
