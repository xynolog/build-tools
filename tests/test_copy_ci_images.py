"""copy-ci-images.py copies what the list names and the package lacks, each whole and under its upstream digest."""

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ci_registry  # noqa: E402

spec = importlib.util.spec_from_file_location("copy_ci_images", ROOT / "copy-ci-images.py")
copy_ci_images = importlib.util.module_from_spec(spec)
spec.loader.exec_module(copy_ci_images)

PYTHON = "sha256:" + "a" * 64
UV = "sha256:" + "b" * 64
PYTHON_TAG = "ghcr.io/xynolog/ci-build-tools:python-3.12-aaaaaaaaaaaa"
LINUX = {"os": "linux", "architecture": "amd64"}


class CopyCiImages(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        listed = Path(temp.name) / "floating" / "Dockerfile"
        listed.parent.mkdir()
        listed.write_text(f"FROM python:3.12@{PYTHON}\nFROM ghcr.io/astral-sh/uv:0.13@{UV}\n")
        self.package = {}
        self.platforms = [LINUX]
        self.ran = []
        for patch in (mock.patch.object(ci_registry, "LISTS", Path(temp.name)),
                      mock.patch.object(ci_registry, "published", self.package.get),
                      mock.patch.object(copy_ci_images.subprocess, "run", self.skopeo)):
            patch.start()
            self.addCleanup(patch.stop)

    def skopeo(self, command, **_):
        self.ran.append(command)
        answer = mock.Mock(stdout=json.dumps({"manifests": [{"platform": p} for p in self.platforms]}))
        if command[:2] == ["skopeo", "copy"]:
            self.package[command[-1][len("docker://"):]] = self.arrives
        return answer

    arrives = PYTHON

    def main(self, *arguments):
        printed = io.StringIO()
        with redirect_stdout(printed):
            copy_ci_images.main(list(arguments))
        return printed.getvalue()

    def test_missing_names_what_the_package_lacks(self):
        self.package[PYTHON_TAG] = PYTHON
        self.assertEqual(json.loads(self.main("missing")), [f"ghcr.io/astral-sh/uv:0.13@{UV}"])

    def test_a_tag_that_holds_another_digest_is_refused(self):
        self.package[PYTHON_TAG] = UV
        with self.assertRaisesRegex(SystemExit, "holds"):
            self.main("missing")

    def test_an_image_is_copied_whole_by_digest(self):
        self.main("copy", f"python:3.12@{PYTHON}")
        self.assertEqual(self.ran[-1], ["skopeo", "copy", "--all", "--preserve-digests", "--retry-times", "3",
                                        f"docker://docker.io/library/python@{PYTHON}", f"docker://{PYTHON_TAG}"])

    def test_a_copy_that_did_not_arrive_under_its_digest_fails(self):
        self.arrives = UV
        with self.assertRaisesRegex(SystemExit, "holds"):
            self.main("copy", f"python:3.12@{PYTHON}")

    def test_where_each_image_is_pulled_from(self):
        for reference, source in (("python:3", "docker.io/library/python"),
                                  ("qdrant/qdrant:v1", "docker.io/qdrant/qdrant"),
                                  ("ghcr.io/astral-sh/uv:0.13", "ghcr.io/astral-sh/uv"),
                                  ("mcr.microsoft.com/dotnet/sdk:10.0", "mcr.microsoft.com/dotnet/sdk")):
            self.assertEqual(copy_ci_images.source(f"{reference}@{UV}"), f"docker://{source}@{UV}")

    def test_check_asks_upstream_only_for_what_is_missing(self):
        self.package[PYTHON_TAG] = PYTHON
        self.main("check")
        self.assertEqual(self.ran, [["skopeo", "inspect", "--raw", "--retry-times", "3",
                                     f"docker://ghcr.io/astral-sh/uv@{UV}"]])

    def test_check_refuses_an_image_with_windows_in_it_or_no_linux_amd64(self):
        self.platforms = [LINUX, {"os": "windows", "architecture": "amd64"}]
        with self.assertRaisesRegex(SystemExit, "Windows"):
            self.main("check")
        self.platforms = [{"os": "linux", "architecture": "arm64"}]
        with self.assertRaisesRegex(SystemExit, "linux/amd64"):
            self.main("check")


if __name__ == "__main__":
    unittest.main()
