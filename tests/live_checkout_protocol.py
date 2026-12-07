"""checkout-protocol.sh, from GitHub's xynolog/protocol, checks out the commit a bundle records
at a destination that does not exist, under a directory that does not exist either, moves an
existing checkout to another bundle's commit, and checks files out as committed where git is told to
rewrite their line endings, as Git for Windows is. Each bundle's printed tree, laid over its commit,
leaves the checkout as committed.

Each bundle's tree is the JSON its commit tracks under specs, conformance/sdk and conformance/worker,
where Protocol's printer writes, read from a checkout of that commit of its own: the printed files,
while Protocol still commits them.

PROTOCOL and EARLIER_PROTOCOL are commits on Protocol's main. It needs the network, so CI runs it
after the unit tests, not with them:

    python3 tests/live_checkout_protocol.py -v
"""

import subprocess
import tempfile
import unittest
from pathlib import Path

import test_checkout_commit
from test_checkout_commit import GIT_ENV, git, temporary_directory
from test_checkout_protocol import SCRIPT, run_script, sdk_bundle, status

PROTOCOL = "4e1f0040cb4e7756f939b751627267fb9d80132a"
EARLIER_PROTOCOL = "37161711684c4433043fee5ef9fbffa7494d207c"


def committed_tree(checkout, commit):
    """The JSON commit tracks where Protocol's printer writes, by path, read from a checkout of
    commit made at checkout."""
    result = test_checkout_commit.run_script("xynolog/protocol", commit, checkout)
    if result.returncode != 0:
        raise RuntimeError(f"Protocol {commit} was not checked out: {result.stderr}")
    paths = git("ls-files", "-z", "--", "specs", "conformance/sdk", "conformance/worker", cwd=checkout).split("\0")
    return {path: (checkout / path).read_bytes() for path in paths if path.endswith(".json")}


class GitHubProtocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        checkouts = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.trees = {commit: committed_tree(checkouts / commit, commit) for commit in (PROTOCOL, EARLIER_PROTOCOL)}

    def setUp(self):
        self.destination = temporary_directory(self) / ".local" / "protocol"

    def test_checks_out_the_bundles_commit_at_a_destination_that_does_not_exist(self):
        self.assertTrue(self.trees[PROTOCOL])
        result = run_script(sdk_bundle(self, PROTOCOL, self.trees[PROTOCOL]), self.destination)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.destination), PROTOCOL)
        self.assertTrue((self.destination / "specs" / "src").is_dir())
        self.assertEqual(status(self.destination), set())

    def test_moves_an_existing_checkout_to_the_bundles_commit(self):
        first = run_script(sdk_bundle(self, EARLIER_PROTOCOL, self.trees[EARLIER_PROTOCOL]), self.destination)
        self.assertEqual(first.returncode, 0, first.stderr)
        result = run_script(sdk_bundle(self, PROTOCOL, self.trees[PROTOCOL]), self.destination)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.destination), PROTOCOL)
        self.assertEqual(status(self.destination), set())

    def test_checks_files_out_as_committed_where_git_would_rewrite_their_line_endings(self):
        config = temporary_directory(self) / "gitconfig"
        config.write_text("[core]\n\tautocrlf = true\n")
        result = subprocess.run(
            ["bash", str(SCRIPT), str(sdk_bundle(self, PROTOCOL, self.trees[PROTOCOL])), str(self.destination)],
            env={**GIT_ENV, "GIT_CONFIG_GLOBAL": str(config)},
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(b"\r\n", (self.destination / "README.md").read_bytes())


if __name__ == "__main__":
    unittest.main()
