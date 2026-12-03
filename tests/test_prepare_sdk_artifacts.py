"""prepare-sdk-artifacts.sh verifies the bundle against the SDK commit and the Protocol that SDK
commit pins, refuses a repository whose own Protocol pin is another, and says where the SDK has
to come from."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "prepare-sdk-artifacts.sh"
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
OTHER_PROTOCOL = "0" * 39 + "1"
# A bundle's verifier that records what it was asked to hold the bundle to.
RECORDING_VERIFIER = """import json, sys
from pathlib import Path
Path(sys.argv[1], "verified-with.json").write_text(json.dumps(sys.argv[2:]))
"""


def git(*arguments, cwd):
    return subprocess.run(["git", *arguments], cwd=cwd, env=GIT_ENV, check=True, capture_output=True, text=True).stdout.strip()


def commit_tree(root, protocol=None, files=()):
    """A repository at root whose one commit holds files and, given protocol, a gitlink to it."""
    git("init", "-q", cwd=root)
    for path in files:
        git("add", path, cwd=root)
    if protocol is not None:
        git("update-index", "--add", "--cacheinfo", f"160000,{protocol},protocol", cwd=root)
    git("commit", "-q", "--allow-empty", "-m", "fixture", cwd=root)
    return git("rev-parse", "HEAD", cwd=root)


def temporary_directory(test):
    return Path(test.enterContext(tempfile.TemporaryDirectory()))


def recording_bundle(directory):
    """An artifact bundle whose verifier records its arguments."""
    (directory / "tools").mkdir(parents=True)
    (directory / "artifacts.json").write_text("{}\n")
    (directory / "tools" / "verify-artifact-bundle.py").write_text(RECORDING_VERIFIER)
    return directory


def consumer(test, protocol=None, checkout=None, lock=None):
    """A repository with build-tools at build-tools/. protocol is its protocol gitlink; checkout,
    a Protocol repository copied to its protocol/; lock, the SDK commit its upstream.lock.json
    locks."""
    root = temporary_directory(test)
    files = []
    if checkout is not None:
        shutil.copytree(checkout, root / "protocol", symlinks=True)
    if lock is not None:
        (root / "upstream.lock.json").write_text(json.dumps({"schema": "xynolog-upstream-lock/v1", "sdk": {"commit": lock}}))
        files.append("upstream.lock.json")
    commit_tree(root, protocol, files)
    (root / "build-tools").mkdir()
    shutil.copy(SCRIPT, root / "build-tools" / SCRIPT.name)
    return root


def protocol_checkout(test):
    """A Protocol repository with one commit, and that commit."""
    root = temporary_directory(test)
    (root / "VERSION").write_text("0.0.0\n")
    return root, commit_tree(root, files=["VERSION"])


def run_script(root, **environment):
    env = {key: value for key, value in os.environ.items() if key not in ("SDK_ARTIFACTS", "SDK_REPO")}
    return subprocess.run(
        ["bash", str(root / "build-tools" / SCRIPT.name), "go"],
        env={**env, **environment}, capture_output=True, text=True, timeout=60,
    )


class PrepareSdkArtifacts(unittest.TestCase):
    def sdk(self, protocol):
        """An SDK checkout pinning protocol, whose resolve-artifact-bundle.sh prints a bundle: the
        checkout, its commit and the bundle."""
        root = temporary_directory(self)
        (root / "scripts").mkdir()
        bundle = recording_bundle(temporary_directory(self) / "bundle").resolve()
        (root / "scripts" / "resolve-artifact-bundle.sh").write_text(f"printf '%s\\n' '{bundle}'\n")
        return root, commit_tree(root, protocol, ["scripts/resolve-artifact-bundle.sh"]), bundle

    def test_verifies_the_bundle_against_the_sdk_checkout_and_its_protocol(self):
        sdk, head, bundle = self.sdk(OTHER_PROTOCOL)
        result = run_script(consumer(self), SDK_REPO=str(sdk))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(bundle))
        self.assertEqual(
            json.loads((bundle / "verified-with.json").read_text()),
            ["--sdk-commit", head, "--protocol-commit", OTHER_PROTOCOL, "--language", "go"],
        )

    def test_a_protocol_pin_that_is_the_sdks_builds(self):
        checkout, protocol = protocol_checkout(self)
        sdk, head, bundle = self.sdk(protocol)
        result = run_script(consumer(self, protocol, checkout), SDK_REPO=str(sdk))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads((bundle / "verified-with.json").read_text()),
            ["--sdk-commit", head, "--protocol-commit", protocol, "--language", "go"],
        )

    def test_refuses_a_protocol_pin_that_is_not_the_sdks(self):
        checkout, protocol = protocol_checkout(self)
        sdk, head, bundle = self.sdk(OTHER_PROTOCOL)
        result = run_script(consumer(self, protocol, checkout), SDK_REPO=str(sdk))
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"protocol submodule pins {protocol}; SDK {head} pins Protocol {OTHER_PROTOCOL}", result.stderr)
        self.assertFalse((bundle / "verified-with.json").exists())

    def test_refuses_a_protocol_checkout_that_is_not_the_pin(self):
        checkout, _ = protocol_checkout(self)
        sdk, _, _ = self.sdk(OTHER_PROTOCOL)
        result = run_script(consumer(self, OTHER_PROTOCOL, checkout), SDK_REPO=str(sdk))
        self.assertEqual(result.returncode, 2)
        self.assertIn("does not match this repository's pin", result.stderr)

    def test_without_a_bundle_or_an_sdk_checkout_names_both(self):
        result = run_script(consumer(self))
        self.assertEqual(result.returncode, 2)
        self.assertIn("Set SDK_REPO to an SDK checkout, or SDK_ARTIFACTS to an artifact bundle.", result.stderr)

    def test_an_sdk_checkout_that_is_not_there_is_named(self):
        root = consumer(self)
        result = run_script(root, SDK_REPO=str(root / "no-sdk"))
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"SDK checkout not found at {root / 'no-sdk'}", result.stderr)


if __name__ == "__main__":
    unittest.main()
