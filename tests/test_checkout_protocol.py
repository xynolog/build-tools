"""checkout-protocol.sh checks Protocol out at the destination, at the commit the SDK bundle
records, and refuses a destination with local changes, or one that holds files and is no checkout.

The destination here is a clone of a local Protocol repository, so the script fetches from that
and needs no network. tests/live_checkout_protocol.py clones GitHub's."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "checkout-protocol.sh"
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


def bundle_naming(test, protocol):
    """An SDK bundle whose artifacts.json records protocol."""
    bundle = temporary_directory(test)
    (bundle / "artifacts.json").write_text(json.dumps({"protocol": {"commit": protocol}}))
    return bundle


def run_script(*arguments):
    return subprocess.run(["bash", str(SCRIPT), *map(str, arguments)], env=GIT_ENV, capture_output=True, text=True, timeout=60)


class CheckoutProtocol(unittest.TestCase):
    def setUp(self):
        # A Protocol repository of two commits, and a clone of it at the second.
        self.origin = temporary_directory(self)
        git("init", "-q", cwd=self.origin)
        (self.origin / "VERSION").write_text("1\n")
        git("add", "VERSION", cwd=self.origin)
        git("commit", "-q", "-m", "first", cwd=self.origin)
        self.first = git("rev-parse", "HEAD", cwd=self.origin)
        (self.origin / "VERSION").write_text("2\n")
        git("commit", "-q", "-am", "second", cwd=self.origin)
        self.second = git("rev-parse", "HEAD", cwd=self.origin)
        self.checkout = temporary_directory(self) / "protocol"
        # file:// so that the script's shallow fetch is one, as it is from GitHub.
        git("clone", "-q", f"file://{self.origin}", str(self.checkout), cwd=self.origin)

    def test_checks_out_the_commit_the_bundle_records(self):
        result = run_script(bundle_naming(self, self.first), self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.first)
        self.assertEqual((self.checkout / "VERSION").read_text(), "1\n")
        self.assertIn(f"Protocol {self.first} at {self.checkout}", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_a_checkout_already_at_the_commit_is_not_fetched(self):
        git("remote", "set-url", "origin", str(self.origin / "absent"), cwd=self.checkout)
        result = run_script(bundle_naming(self, self.second), self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.second)

    def test_refuses_a_checkout_with_local_changes(self):
        (self.checkout / "VERSION").write_text("changed\n")
        result = run_script(bundle_naming(self, self.first), self.checkout)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{self.checkout} has local changes", result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.second)

    def test_refuses_an_untracked_file_in_the_checkout(self):
        (self.checkout / "stray").write_text("\n")
        result = run_script(bundle_naming(self, self.first), self.checkout)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{self.checkout} has local changes", result.stderr)

    def test_refuses_a_destination_that_holds_files_and_is_no_checkout(self):
        destination = temporary_directory(self) / "protocol"
        destination.mkdir()
        (destination / "README.md").write_text("\n")
        result = run_script(bundle_naming(self, self.first), destination)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{destination} holds files and is no git checkout", result.stderr)
        self.assertEqual([path.name for path in destination.iterdir()], ["README.md"])

    def test_refuses_a_bundle_that_names_protocol_by_no_full_commit(self):
        destination = temporary_directory(self) / "protocol"
        result = run_script(bundle_naming(self, self.first[:12]), destination)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"names Protocol by {self.first[:12]}, not a full commit hash", result.stderr)
        self.assertFalse(destination.exists())

    def test_refuses_a_directory_that_is_no_bundle(self):
        directory = temporary_directory(self)
        result = run_script(directory, self.checkout)
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{directory}/artifacts.json does not exist", result.stderr)

    def test_takes_a_bundle_and_a_destination(self):
        result = run_script(bundle_naming(self, self.first))
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage:", result.stderr)


if __name__ == "__main__":
    unittest.main()
