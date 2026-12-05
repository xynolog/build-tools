"""checkout-protocol.sh checks Protocol out at the destination, at the commit the SDK bundle
records, through checkout-commit.sh, whose tests hold how a checkout is made and refused.

The destination here is a clone of a local repository, so the script fetches from that and needs no
network. tests/live_checkout_protocol.py clones GitHub's."""

import json
import subprocess
import unittest
from pathlib import Path

from test_checkout_commit import GIT_ENV, ClonedRepository, git, temporary_directory

SCRIPT = Path(__file__).resolve().parents[1] / "checkout-protocol.sh"


def bundle_naming(test, protocol):
    """An SDK bundle whose artifacts.json records protocol."""
    bundle = temporary_directory(test)
    (bundle / "artifacts.json").write_text(json.dumps({"protocol": {"commit": protocol}}))
    return bundle


def run_script(*arguments):
    return subprocess.run(["bash", str(SCRIPT), *map(str, arguments)], env=GIT_ENV, capture_output=True, text=True, timeout=60)


class CheckoutProtocol(ClonedRepository):
    def test_checks_out_the_commit_the_bundle_records(self):
        result = run_script(bundle_naming(self, self.first), self.checkout)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.checkout), self.first)
        self.assertIn(f"xynolog/protocol {self.first} at {self.checkout}", result.stderr)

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
