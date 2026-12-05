"""prepare-sdk-artifacts.sh, given SDK_ARTIFACTS, reads the Protocol the locked SDK commit pins
from GitHub's xynolog/sdk.

SDK_COMMIT is a commit on the SDK's main, and PROTOCOL the protocol gitlink it holds. It needs
the network, so CI runs it after the unit tests, not with them:

    python3 tests/live_sdk_protocol.py -v
"""

import json
import unittest

from test_prepare_sdk_artifacts import consumer, protocol_checkout, recording_bundle, run_script, temporary_directory

SDK_COMMIT = "f70310f0b079e2a0b2b95eccb5f57ce4154b9949"
PROTOCOL = "7234b3f8e04ae280041ff5b04b5b9321a5c49517"


class LockedSdkProtocol(unittest.TestCase):
    def test_verifies_the_bundle_against_the_locked_sdk_and_its_protocol(self):
        bundle = recording_bundle(temporary_directory(self) / "bundle").resolve()
        result = run_script(consumer(self, lock=SDK_COMMIT), SDK_ARTIFACTS=str(bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(bundle))
        self.assertEqual(
            json.loads((bundle / "verified-with.json").read_text()),
            ["--sdk-commit", SDK_COMMIT, "--protocol-commit", PROTOCOL, "--language", "go"],
        )

    def test_reads_the_protocol_where_git_opens_only_the_bare_repositories_it_is_named(self):
        bundle = recording_bundle(temporary_directory(self) / "bundle").resolve()
        result = run_script(
            consumer(self, lock=SDK_COMMIT),
            SDK_ARTIFACTS=str(bundle),
            GIT_CONFIG_PARAMETERS="'safe.bareRepository=explicit'",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads((bundle / "verified-with.json").read_text()),
            ["--sdk-commit", SDK_COMMIT, "--protocol-commit", PROTOCOL, "--language", "go"],
        )

    def test_refuses_a_protocol_pin_that_is_not_the_locked_sdks(self):
        checkout, protocol = protocol_checkout(self)
        bundle = recording_bundle(temporary_directory(self) / "bundle").resolve()
        result = run_script(consumer(self, protocol, checkout, lock=SDK_COMMIT), SDK_ARTIFACTS=str(bundle))
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"protocol submodule pins {protocol}; SDK {SDK_COMMIT} pins Protocol {PROTOCOL}", result.stderr)
        self.assertFalse((bundle / "verified-with.json").exists())


if __name__ == "__main__":
    unittest.main()
