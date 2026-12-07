"""checkout-protocol.sh checks Protocol out at the destination, at the commit the SDK bundle
records, through checkout-commit.sh, whose tests hold how a checkout is made and refused, and lays
over it the bundle's printed tree: the files Protocol's printer writes. It refuses a bundle whose
manifest records no tree before it touches the destination. It takes a bundle the SDK's
verify-artifact-bundle.py has passed, which checks the tree's digest, file count and members, so it
checks none of them itself.

One fixture Protocol commits its printed tree, as Protocol did until the tree left it, so a tree
laid over the commit it was printed from leaves the checkout as committed. Another commits none of
it and ignores it, as Protocol does since, so a tree laid at an earlier commit would leave its files
there, ignored, unless they are cleared first. A third commits it, then commits none of it, as
Protocol did when the tree left it: a checkout moved back across that would keep, untracked, the
files only the later tree holds, unless they are cleared by the rules that ignored them.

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
# Files the printer wrote at an earlier commit and writes no longer.
RETIRED = {
    "specs/src/retired/Retired.json": b'{"type": "string"}\n',
    "conformance/sdk/wire/retired.json": b"[]\n",
    "conformance/worker/cases/retired.json": b"{}\n",
}
# Files the printer writes at a later commit and did not at an earlier one.
ADDED = {
    "specs/src/schemas/Added.json": b'{"type": "string"}\n',
    "conformance/sdk/wire/added.json": b"[]\n",
    "conformance/worker/cases/added.json": b"{}\n",
}
# What a Protocol that commits none of its printed tree commits: a .gitignore that ignores each
# printed directory but for its README, and .DS_Store anywhere; the READMEs; and a file the printer
# does not write.
IGNORING_PRINTED = {
    ".gitignore": b".DS_Store\n/specs/*\n!/specs/README.md\n/conformance/sdk/*\n!/conformance/sdk/README.md\n/conformance/worker/*\n!/conformance/worker/README.md\n",
    "specs/README.md": b"Printed\n",
    "conformance/sdk/README.md": b"Printed\n",
    "conformance/worker/README.md": b"Printed\n",
    "definitions/agent.ml": b"(* first *)\n",
}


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


class ClonedProtocol(unittest.TestCase):
    """A Protocol of two commits, each holding the files commits names by path and no others beside
    a README the printer does not write, and a clone of it at the second."""

    commits: tuple[dict[str, bytes], dict[str, bytes]]

    def setUp(self):
        self.origin = temporary_directory(self)
        git("init", "-q", cwd=self.origin)
        (self.origin / "README.md").write_text("Protocol\n")
        self.first, self.second = map(self.commit, self.commits)
        self.checkout = temporary_directory(self) / "checkout"
        # file:// so that the script's shallow fetch is one, as it is from GitHub.
        git("clone", "-q", f"file://{self.origin}", str(self.checkout), cwd=self.origin)

    def commit(self, tree):
        for path in git("ls-files", "-z", cwd=self.origin).split("\0"):
            if path and path != "README.md":
                (self.origin / path).unlink()
        for path, content in tree.items():
            (self.origin / path).parent.mkdir(parents=True, exist_ok=True)
            (self.origin / path).write_bytes(content)
        git("add", "-A", cwd=self.origin)
        git("commit", "-q", "-m", "printed", cwd=self.origin)
        return git("rev-parse", "HEAD", cwd=self.origin)


class CheckoutProtocol(ClonedProtocol):
    """Protocol commits its printed trees."""

    commits = (FIRST_TREE, SECOND_TREE)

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


class CheckoutIgnoringProtocol(ClonedProtocol):
    """Protocol commits none of its printed trees, and ignores them."""

    commits = (IGNORING_PRINTED, {**IGNORING_PRINTED, "definitions/agent.ml": b"(* second *)\n"})

    def test_clears_what_a_tree_laid_at_an_earlier_commit_holds_and_this_tree_does_not(self):
        earlier = run_script(sdk_bundle(self, self.first, {**FIRST_TREE, **RETIRED}), self.checkout)
        self.assertEqual(earlier.returncode, 0, earlier.stderr)
        result = run_script(sdk_bundle(self, self.second, SECOND_TREE), self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in RETIRED:
            self.assertFalse((self.checkout / path).exists(), f"{path} outlived its tree")
        self.assertFalse((self.checkout / "specs/src/retired").exists())
        for path, content in SECOND_TREE.items():
            self.assertEqual((self.checkout / path).read_bytes(), content)
        for path in ("specs/README.md", "conformance/sdk/README.md", "conformance/worker/README.md"):
            self.assertEqual((self.checkout / path).read_bytes(), b"Printed\n")
        self.assertEqual(status(self.checkout), set())

    def test_a_bundle_whose_manifest_records_no_printed_tree_leaves_a_laid_checkout_as_it_was(self):
        laid = run_script(sdk_bundle(self, self.second, SECOND_TREE), self.checkout)
        self.assertEqual(laid.returncode, 0, laid.stderr)
        bundle = sdk_bundle(self, self.first, FIRST_TREE)
        (bundle / "artifacts.json").write_text(json.dumps({"protocol": {"commit": self.first}}))
        result = run_script(bundle, self.checkout)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.second)
        for path, content in SECOND_TREE.items():
            self.assertEqual((self.checkout / path).read_bytes(), content)

    def test_clears_nothing_git_ignores_outside_the_printed_directories(self):
        for path in (".DS_Store", "definitions/.DS_Store"):
            (self.checkout / path).write_bytes(b"kept\n")
        result = run_script(sdk_bundle(self, self.second, SECOND_TREE), self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in (".DS_Store", "definitions/.DS_Store"):
            self.assertEqual((self.checkout / path).read_bytes(), b"kept\n")


class CheckoutProtocolAsItsTreeLeavesIt(ClonedProtocol):
    """Protocol commits its printed tree, then commits none of it and ignores it."""

    commits = (FIRST_TREE, IGNORING_PRINTED)

    def test_moves_a_checkout_from_a_commit_that_commits_its_tree_to_one_that_ignores_it(self):
        earlier = run_script(sdk_bundle(self, self.first, FIRST_TREE), self.checkout)
        self.assertEqual(earlier.returncode, 0, earlier.stderr)
        tree = {**SECOND_TREE, **ADDED}
        result = run_script(sdk_bundle(self, self.second, tree), self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.second)
        for path, content in tree.items():
            self.assertEqual((self.checkout / path).read_bytes(), content)
        self.assertEqual(status(self.checkout), set())

    def test_moves_a_checkout_back_to_a_commit_that_commits_its_tree_from_one_that_ignores_it(self):
        later = run_script(sdk_bundle(self, self.second, {**SECOND_TREE, **ADDED}), self.checkout)
        self.assertEqual(later.returncode, 0, later.stderr)
        bundle = sdk_bundle(self, self.first, FIRST_TREE)
        result = run_script(bundle, self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.first)
        self.assertEqual(status(self.checkout), set())
        again = run_script(bundle, self.checkout)
        self.assertEqual(again.returncode, 0, again.stderr)


if __name__ == "__main__":
    unittest.main()
