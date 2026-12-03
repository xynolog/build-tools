"""checkout-protocol.sh clones GitHub's xynolog/protocol into a destination that does not exist,
under a directory that does not exist either, and checks out the commit the bundle records.

PROTOCOL is a commit on Protocol's main. It needs the network, so CI runs it after the unit
tests, not with them:

    python3 tests/live_checkout_protocol.py -v
"""

import unittest

from test_checkout_protocol import bundle_naming, git, run_script, temporary_directory

PROTOCOL = "4e1f0040cb4e7756f939b751627267fb9d80132a"


class GitHubProtocol(unittest.TestCase):
    def test_clones_protocol_and_checks_out_the_bundles_commit(self):
        destination = temporary_directory(self) / ".build" / "protocol"
        result = run_script(bundle_naming(self, PROTOCOL), destination)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=destination), PROTOCOL)
        self.assertTrue((destination / "specs" / "src").is_dir())


if __name__ == "__main__":
    unittest.main()
