"""checkout-protocol.sh checks Protocol out at the destination, at the commit the SDK bundle
records, through checkout-commit.sh, whose tests hold how a checkout is made and refused, and lays
over it the bundle's printed tree: the files Protocol's printer writes. It refuses a bundle whose
manifest records no tree before it touches the destination. It takes a bundle the SDK's
verify-artifact-bundle.py has passed, which checks the tree's digest, file count and members, so it
checks none of them itself.

The fixture Protocol still commits its printed tree, as Protocol does until the tree leaves it, so
a tree laid over the commit it was printed from leaves the checkout as committed.

The destination here is a clone of a local repository, so the script fetches from that and needs no
network. tests/live_checkout_protocol.py clones GitHub's."""

import io
import json
import os
import shutil
import subprocess
import tarfile
import unittest
from pathlib import Path

from test_checkout_commit import GIT_ENV, git, temporary_directory

SCRIPT = Path(__file__).resolve().parents[1] / "checkout-protocol.sh"
# 2000-01-01, before any file a fixture writes, and after the archive's members' time, 0.
LONG_AGO = 946684800

FIRST_TREE = {
    "specs/src/schemas/Agent.json": b'{"type": "object"}\n',
    "specs/openapi.json": b'{"openapi": "3.1.0"}\n',
    "conformance/sdk/naming/cases.json": b"[]\n",
}
SECOND_TREE = {**FIRST_TREE, "specs/src/schemas/Agent.json": b'{"type": "object", "required": ["id"]}\n'}


def sdk_bundle(test, protocol, tree):
    """An SDK bundle whose artifacts.json records protocol, and the printed tree it carries: tree,
    Protocol's files by their paths from its root, in one archive of files alone, as the SDK packs it."""
    bundle = temporary_directory(test)
    archive = bundle / "protocol" / "tree.tar"
    archive.parent.mkdir()
    with tarfile.open(archive, "w", format=tarfile.USTAR_FORMAT) as packed:
        for path, content in tree.items():
            member = tarfile.TarInfo(path)
            member.size = len(content)
            packed.addfile(member, io.BytesIO(content))
    (bundle / "artifacts.json").write_text(json.dumps({"protocol": {"commit": protocol, "tree": {"path": "protocol/tree.tar"}}}))
    return bundle


def run_script(*arguments):
    return subprocess.run(["bash", str(SCRIPT), *map(str, arguments)], env=GIT_ENV, capture_output=True, text=True, timeout=60)


def status(checkout):
    """The checkout's changes, a line each, as git status names them."""
    result = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=checkout, env=GIT_ENV, check=True, capture_output=True, text=True)
    return set(result.stdout.splitlines())


class PrintedProtocol(unittest.TestCase):
    """A Protocol of two commits that commit their printed trees, beside a file the printer does not
    write, and a clone of it at the second."""

    def setUp(self):
        self.origin = temporary_directory(self)
        git("init", "-q", cwd=self.origin)
        (self.origin / "README.md").write_text("Protocol\n")
        self.first = self.commit(FIRST_TREE)
        self.second = self.commit(SECOND_TREE)
        self.checkout = temporary_directory(self) / "checkout"
        # file:// so that the script's shallow fetch is one, as it is from GitHub.
        git("clone", "-q", f"file://{self.origin}", str(self.checkout), cwd=self.origin)

    def commit(self, tree):
        for path, content in tree.items():
            (self.origin / path).parent.mkdir(parents=True, exist_ok=True)
            (self.origin / path).write_bytes(content)
        git("add", "-A", cwd=self.origin)
        git("commit", "-q", "-m", "printed", cwd=self.origin)
        return git("rev-parse", "HEAD", cwd=self.origin)


class CheckoutProtocol(PrintedProtocol):
    def test_checks_out_the_commit_the_bundle_records(self):
        result = run_script(sdk_bundle(self, self.first, FIRST_TREE), self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.first)
        self.assertIn(f"xynolog/protocol {self.first} at {self.checkout}", result.stderr)
        self.assertEqual(status(self.checkout), set())

    def test_a_tree_laid_over_the_commit_it_was_printed_from_leaves_the_checkout_as_committed(self):
        for path in SECOND_TREE:
            os.utime(self.checkout / path, (LONG_AGO, LONG_AGO))
        bundle = sdk_bundle(self, self.second, SECOND_TREE)
        result = run_script(bundle, self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in SECOND_TREE:
            self.assertGreater((self.checkout / path).stat().st_mtime, LONG_AGO, f"{path} was not laid")
        self.assertEqual(status(self.checkout), set())
        again = run_script(bundle, self.checkout)
        self.assertEqual(again.returncode, 0, again.stderr)

    def test_lays_the_trees_files_as_it_holds_them_each_at_the_time_it_is_laid(self):
        tree = {**SECOND_TREE, "specs/openapi.json": b'{"openapi": "3.2.0"}\n', "conformance/worker/archivist/cases.json": b"{}\n"}
        result = run_script(sdk_bundle(self, self.second, tree), self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        for path, content in tree.items():
            self.assertEqual((self.checkout / path).read_bytes(), content)
            self.assertGreater((self.checkout / path).stat().st_mtime, LONG_AGO)
        self.assertEqual(status(self.checkout), {" M specs/openapi.json", "?? conformance/worker/archivist/cases.json"})

    def test_lays_the_tree_of_a_bundle_whose_path_names_a_drive_as_windows_paths_do(self):
        # A GitHub runner on Windows has RUNNER_TEMP at D:\a\_temp, and GNU tar takes an archive path
        # with a colon before its first slash for a remote host's.
        directory = temporary_directory(self)
        shutil.copytree(sdk_bundle(self, self.first, FIRST_TREE), directory / "D:sdk-artifacts")
        result = subprocess.run(
            ["bash", str(SCRIPT), "D:sdk-artifacts", str(self.checkout)], cwd=directory, env=GIT_ENV, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.first)

    def test_refuses_a_bundle_whose_manifest_records_no_printed_tree(self):
        bundle = sdk_bundle(self, self.first, FIRST_TREE)
        (bundle / "artifacts.json").write_text(json.dumps({"protocol": {"commit": self.first}}))
        destination = temporary_directory(self) / "protocol"
        result = run_script(bundle, destination)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{bundle}/artifacts.json records no printed Protocol tree; lock an SDK whose bundles carry one", result.stderr)
        self.assertFalse(destination.exists())

    def test_refuses_a_directory_that_is_no_bundle(self):
        directory = temporary_directory(self)
        result = run_script(directory, self.checkout)
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{directory}/artifacts.json does not exist", result.stderr)

    def test_takes_a_bundle_and_a_destination(self):
        result = run_script(sdk_bundle(self, self.first, FIRST_TREE))
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage:", result.stderr)


if __name__ == "__main__":
    unittest.main()
