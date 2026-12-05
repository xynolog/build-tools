"""checkout-commit.sh checks a repository out at the destination, at the commit it is given, and
refuses a destination with local changes, or one that holds files and is no checkout.

The destination here is a clone of a local repository, so the script fetches from that and needs no
network. tests/live_checkout_protocol.py clones GitHub's."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "checkout-commit.sh"
REPOSITORY = "xynolog/fixture"
# The fixtures' commits are made with no user or system git configuration, so the
# machine's own (a signer, hooks) has no say in them.
GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_NAME": "fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
}


def git(*arguments, cwd):
    return subprocess.run(["git", *arguments], cwd=cwd, env=GIT_ENV, check=True, capture_output=True, text=True).stdout.strip()


def temporary_directory(test):
    return Path(test.enterContext(tempfile.TemporaryDirectory()))


def run_script(*arguments):
    return subprocess.run(["bash", str(SCRIPT), *map(str, arguments)], env=GIT_ENV, capture_output=True, text=True, timeout=60)


class ClonedRepository(unittest.TestCase):
    """A repository of two commits, and a clone of it at the second."""

    def setUp(self):
        self.origin = temporary_directory(self)
        git("init", "-q", cwd=self.origin)
        (self.origin / "VERSION").write_text("1\n")
        git("add", "VERSION", cwd=self.origin)
        git("commit", "-q", "-m", "first", cwd=self.origin)
        self.first = git("rev-parse", "HEAD", cwd=self.origin)
        (self.origin / "VERSION").write_text("2\n")
        git("commit", "-q", "-am", "second", cwd=self.origin)
        self.second = git("rev-parse", "HEAD", cwd=self.origin)
        self.checkout = temporary_directory(self) / "checkout"
        # file:// so that the script's shallow fetch is one, as it is from GitHub.
        git("clone", "-q", f"file://{self.origin}", str(self.checkout), cwd=self.origin)


class CheckoutCommit(ClonedRepository):
    def test_checks_out_the_commit(self):
        result = run_script(REPOSITORY, self.first, self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.first)
        self.assertEqual((self.checkout / "VERSION").read_text(), "1\n")
        self.assertIn(f"{REPOSITORY} {self.first} at {self.checkout}", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_a_checkout_already_at_the_commit_is_not_fetched(self):
        git("remote", "set-url", "origin", str(self.origin / "absent"), cwd=self.checkout)
        result = run_script(REPOSITORY, self.second, self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.second)

    def test_refuses_a_checkout_with_local_changes(self):
        (self.checkout / "VERSION").write_text("changed\n")
        result = run_script(REPOSITORY, self.first, self.checkout)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{self.checkout} has local changes; a build reads {REPOSITORY} as committed", result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.second)

    def test_refuses_an_untracked_file_in_the_checkout(self):
        (self.checkout / "stray").write_text("\n")
        result = run_script(REPOSITORY, self.first, self.checkout)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{self.checkout} has local changes", result.stderr)

    def test_refuses_a_destination_that_holds_files_and_is_no_checkout(self):
        destination = temporary_directory(self) / "checkout"
        destination.mkdir()
        (destination / "README.md").write_text("\n")
        result = run_script(REPOSITORY, self.first, destination)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{destination} holds files and is no git checkout; remove it, and {REPOSITORY} is checked out there", result.stderr)
        self.assertEqual([path.name for path in destination.iterdir()], ["README.md"])

    def test_refuses_a_commit_that_is_no_full_hash(self):
        destination = temporary_directory(self) / "checkout"
        result = run_script(REPOSITORY, self.first[:12], destination)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{REPOSITORY} is named by {self.first[:12]}, not a full commit hash", result.stderr)
        self.assertFalse(destination.exists())

    def test_takes_a_repository_a_commit_and_a_destination(self):
        result = run_script(REPOSITORY, self.first)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage:", result.stderr)


if __name__ == "__main__":
    unittest.main()
