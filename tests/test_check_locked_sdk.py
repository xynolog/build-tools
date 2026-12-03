"""check-locked-sdk.py holds a lock's sdk to the one the locked cli's own lock names, read from GitHub."""

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "check-locked-sdk.py"
spec = importlib.util.spec_from_file_location("check_locked_sdk", SCRIPT)
check_locked_sdk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_locked_sdk)

SDK = "a" * 40
OTHER_SDK = "b" * 40
CLI = "c" * 40
SCHEMA = "xynolog-upstream-lock/v1"


class CheckLockedSdk(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fetched = []

    def lock(self, **lock):
        (self.root / "upstream.lock.json").write_text(json.dumps(lock))

    def check(self, cli_lock):
        """Runs the check with GitHub answering cli_lock, and returns what it printed."""

        def urlopen(url):
            self.fetched.append(url)
            return io.BytesIO(json.dumps(cli_lock).encode())

        printed = io.StringIO()
        with mock.patch("urllib.request.urlopen", urlopen), redirect_stdout(printed):
            check_locked_sdk.main(["--root", str(self.root)])
        return printed.getvalue()

    def test_passes_a_lock_whose_sdk_is_the_one_its_cli_locks(self):
        self.lock(schema=SCHEMA, sdk={"commit": SDK}, cli={"commit": CLI})
        printed = self.check({"schema": SCHEMA, "sdk": {"commit": SDK}, "images": {"commit": "d" * 40}})
        self.assertEqual(self.fetched, [f"https://raw.githubusercontent.com/xynolog/cli/{CLI}/upstream.lock.json"])
        self.assertIn(f"sdk {SDK} is the one cli {CLI} builds with", printed)

    def test_refuses_a_lock_whose_sdk_is_not_the_one_its_cli_locks(self):
        self.lock(schema=SCHEMA, sdk={"commit": SDK}, cli={"commit": CLI})
        with self.assertRaises(SystemExit) as refused:
            self.check({"schema": SCHEMA, "sdk": {"commit": OTHER_SDK}})
        self.assertIn(f"builds with the sdk at {OTHER_SDK}", str(refused.exception))

    def test_refuses_a_commit_that_is_not_a_full_hash(self):
        self.lock(schema=SCHEMA, sdk={"commit": SDK[:7]}, cli={"commit": CLI})
        with self.assertRaises(SystemExit) as refused:
            self.check({"schema": SCHEMA, "sdk": {"commit": SDK}})
        self.assertIn("not a full commit hash", str(refused.exception))
        self.assertEqual(self.fetched, [])

    def test_refuses_a_cli_lock_whose_sdk_commit_is_not_a_full_hash(self):
        self.lock(schema=SCHEMA, sdk={"commit": SDK}, cli={"commit": CLI})
        with self.assertRaises(SystemExit) as refused:
            self.check({"schema": SCHEMA, "sdk": {"commit": "main"}})
        self.assertIn("names the sdk by 'main'", str(refused.exception))

    def test_refuses_a_lock_of_another_schema(self):
        self.lock(schema="xynolog-upstream-lock/v2", sdk={"commit": SDK}, cli={"commit": CLI})
        with self.assertRaises(SystemExit) as refused:
            self.check({"schema": SCHEMA, "sdk": {"commit": SDK}})
        self.assertIn("is not xynolog-upstream-lock/v1", str(refused.exception))

    def test_refuses_a_cli_lock_of_another_schema(self):
        self.lock(schema=SCHEMA, sdk={"commit": SDK}, cli={"commit": CLI})
        with self.assertRaises(SystemExit) as refused:
            self.check({"schema": "xynolog-upstream-lock/v2", "sdk": {"commit": SDK}})
        self.assertIn("is not xynolog-upstream-lock/v1", str(refused.exception))

    def test_a_lock_without_a_cli_fails_on_the_missing_entry(self):
        self.lock(schema=SCHEMA, sdk={"commit": SDK})
        with self.assertRaises(KeyError):
            self.check({"schema": SCHEMA, "sdk": {"commit": SDK}})


if __name__ == "__main__":
    unittest.main()
