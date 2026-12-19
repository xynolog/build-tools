"""ci_registry.py reads the list of copies, names each one, and asks ghcr.io whether a tag is there."""

import base64
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ci_registry  # noqa: E402

PYTHON = "sha256:" + "a" * 64
OTHER = "sha256:" + "b" * 64
COPY = "ghcr.io/xynolog/ci-build-tools"


class TheList(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "floating" / "Dockerfile"
        self.path.parent.mkdir()
        patch = mock.patch.object(ci_registry, "LISTS", Path(temp.name))
        patch.start()
        self.addCleanup(patch.stop)

    def listed(self, *lines):
        self.path.write_text("\n".join(lines) + "\n")

    def refused(self, reference, message):
        with self.assertRaisesRegex(SystemExit, message):
            ci_registry.listed_image(reference)

    def test_a_listed_image_is_named_by_its_tag_and_the_upstream_digest(self):
        self.listed("# PSF-2.0", f"FROM python:3.12-bookworm@{PYTHON}")
        self.assertEqual(ci_registry.listed_image("python:3.12-bookworm").pinned_copy,
                         f"{COPY}:python-3.12-bookworm-aaaaaaaaaaaa@{PYTHON}")

    def test_a_name_with_a_registry_and_a_path_makes_one_tag(self):
        self.listed(f"FROM mcr.microsoft.com/dotnet/sdk:10.0@{PYTHON}")
        self.assertEqual(ci_registry.listed_image("mcr.microsoft.com/dotnet/sdk:10.0").pinned_copy,
                         f"{COPY}:mcr.microsoft.com-dotnet-sdk-10.0-aaaaaaaaaaaa@{PYTHON}")

    def test_a_reference_with_the_lists_digest_is_the_same_copy(self):
        self.listed(f"FROM nats:2.15.2-alpine@{PYTHON}")
        self.assertEqual(ci_registry.listed_image(f"nats:2.15.2-alpine@{PYTHON}").pinned_copy,
                         ci_registry.listed_image("nats:2.15.2-alpine").pinned_copy)

    def test_an_image_a_version_and_a_digest_the_list_lacks_are_refused(self):
        self.listed(f"FROM python:3.12-bookworm@{PYTHON}")
        self.refused("redis:8", "redis:8 is not copied")
        self.refused("python:3.13-bookworm", "python:3.13-bookworm is not copied")
        self.refused(f"python:3.12-bookworm@{OTHER}", "is not copied")

    def test_one_tag_listed_at_two_digests_must_be_asked_for_by_digest(self):
        self.listed(f"FROM nats:2-alpine@{PYTHON}", f"FROM nats:2-alpine@{OTHER}")
        self.refused("nats:2-alpine", "by digest")
        self.assertTrue(ci_registry.listed_image(f"nats:2-alpine@{OTHER}").pinned_copy.endswith(OTHER))

    def test_every_list_is_read(self):
        self.listed(f"FROM alpine:3@{PYTHON}")
        pinned = self.path.parent.parent / "pinned" / "Dockerfile"
        pinned.parent.mkdir()
        pinned.write_text(f"FROM nats:2@{OTHER}\n")
        self.assertEqual([image.name for image in ci_registry.listed()], ["alpine", "nats"])

    def test_a_line_that_is_no_pinned_image_is_refused(self):
        for line in ("FROM python:3.12", f"FROM python@{PYTHON}", "RUN true", "FROM ${IMAGE}"):
            self.listed(line)
            self.refused("python:3.12", "line 1")

    def test_an_image_listed_twice_is_refused(self):
        self.listed(f"FROM alpine:3@{PYTHON}", f"FROM alpine:3@{PYTHON}")
        self.refused("alpine:3", "twice")


class WhatGhcrHas(unittest.TestCase):
    """published() against a ghcr.io that answers as the real one does."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.asked = []
        for patch in (mock.patch.object(ci_registry.Path, "home", return_value=self.home),
                      mock.patch.object(ci_registry.time, "sleep")):
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, token=200, manifest=200, fails=0):
        """published() where the token and the manifest are answered by these statuses."""
        def urlopen(request, timeout):
            self.asked.append(request)
            if len(self.asked) <= fails:
                raise urllib.error.URLError("timed out")
            of_token = "/token?" in request.full_url
            status = token if of_token else manifest
            if status != 200:
                raise urllib.error.HTTPError(request.full_url, status, "refused", {}, io.BytesIO())
            answer = mock.MagicMock()
            answer.__enter__.return_value = answer
            answer.read.return_value = json.dumps({"token": "t0k3n"}).encode()
            answer.headers = {"Docker-Content-Digest": PYTHON}
            return answer

        with mock.patch("urllib.request.urlopen", urlopen):
            return ci_registry.published(f"{COPY}:python-aaaa")

    def test_a_tag_that_is_there_gives_its_digest(self):
        self.assertEqual(self.ask(), PYTHON)
        token, manifest = self.asked
        self.assertIn("scope=repository:xynolog/ci-build-tools:pull", token.full_url)
        self.assertEqual(manifest.full_url, "https://ghcr.io/v2/xynolog/ci-build-tools/manifests/python-aaaa")
        self.assertEqual(manifest.get_header("Authorization"), "Bearer t0k3n")

    def test_a_tag_that_is_not_there_is_none(self):
        self.assertIsNone(self.ask(manifest=404))

    def test_a_package_ghcr_will_not_show_is_no_absent_tag(self):
        with self.assertRaisesRegex(SystemExit, "403"):
            self.ask(token=403)

    def test_a_registry_that_does_not_answer_is_no_absent_tag(self):
        with self.assertRaisesRegex(SystemExit, "503"):
            self.ask(manifest=503)
        with self.assertRaisesRegex(SystemExit, "timed out"):
            self.ask(fails=99)

    def test_a_registry_that_answers_on_a_later_try_is_believed(self):
        self.assertEqual(self.ask(fails=2), PYTHON)

    def test_the_machines_sign_in_is_used_where_there_is_one(self):
        self.ask()
        self.assertIsNone(self.asked[0].get_header("Authorization"))
        self.asked.clear()
        (self.home / ".docker").mkdir()
        auth = base64.b64encode(b"user:pass").decode()
        (self.home / ".docker" / "config.json").write_text(json.dumps({"auths": {"ghcr.io": {"auth": auth}}}))
        self.ask()
        self.assertEqual(self.asked[0].get_header("Authorization"), f"Basic {auth}")


if __name__ == "__main__":
    unittest.main()
