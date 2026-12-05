"""checkout-protocol.sh, from GitHub's xynolog/protocol, checks out the commit a bundle records
at a destination that does not exist, under a directory that does not exist either, and moves an
existing checkout to another bundle's commit.

PROTOCOL and EARLIER_PROTOCOL are commits on Protocol's main. It needs the network, so CI runs it
after the unit tests, not with them:

    python3 tests/live_checkout_protocol.py -v
"""

import unittest

from test_checkout_commit import git, temporary_directory
from test_checkout_protocol import bundle_naming, run_script

PROTOCOL = "4e1f0040cb4e7756f939b751627267fb9d80132a"
EARLIER_PROTOCOL = "37161711684c4433043fee5ef9fbffa7494d207c"


class GitHubProtocol(unittest.TestCase):
    def setUp(self):
        self.destination = temporary_directory(self) / ".local" / "protocol"

    def test_checks_out_the_bundles_commit_at_a_destination_that_does_not_exist(self):
        result = run_script(bundle_naming(self, PROTOCOL), self.destination)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.destination), PROTOCOL)
        self.assertTrue((self.destination / "specs" / "src").is_dir())

    def test_moves_an_existing_checkout_to_the_bundles_commit(self):
        first = run_script(bundle_naming(self, EARLIER_PROTOCOL), self.destination)
        self.assertEqual(first.returncode, 0, first.stderr)
        result = run_script(bundle_naming(self, PROTOCOL), self.destination)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.destination), PROTOCOL)


if __name__ == "__main__":
    unittest.main()
