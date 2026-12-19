"""toolchain-image.sh holds the projects to the pins, then tags the image ci-images.py gives it."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_check_toolchain import pinned_project

ROOT = Path(__file__).resolve().parents[1]


class ToolchainImage(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        # A copy of the scripts, so a test can change what the image is built from.
        self.tools = base / "build-tools"
        shutil.copytree(ROOT / "ocaml", self.tools / "ocaml")
        shutil.copytree(ROOT / "ci-images", self.tools / "ci-images")
        for name in ("container-runtime.sh", "ci-images.py", "ci-images.json", "ci_registry.py"):
            shutil.copy(ROOT / name, self.tools)
        self.script = self.tools / "ocaml" / "toolchain-image.sh"
        self.project = pinned_project(base, "project")
        self.bin = base / "bin"
        self.bin.mkdir()
        self.log = base / "calls"
        self.images = base / "images"
        self.images.mkdir()
        # A Docker that has the images named by files in self.images.
        docker = self.bin / "docker"
        docker.write_text(
            f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{self.log}"\n'
            f'if [ "$1 $2" = "image inspect" ]; then test -e "{self.images}/$(basename "$3")"; fi\n')
        docker.chmod(0o755)
        self.env = {**os.environ, "PATH": f"{self.bin}:/usr/bin:/bin", "CONTAINER_RUNTIME": "docker"}

    def run_script(self, *arguments):
        return subprocess.run(["/bin/bash", str(self.script), *arguments], env=self.env,
                              capture_output=True, text=True, timeout=60)

    def tag(self):
        result = self.run_script("--tag")
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def calls(self):
        return [line for line in self.log.read_text().splitlines() if line != "info"]

    def test_the_tag_names_the_toolchain_image(self):
        self.assertRegex(self.tag(), r"^ghcr\.io/xynolog/ci-build-tools:ocaml-toolchain-(amd64|arm64)-[0-9a-f]{16}$")

    def test_the_pins_move_the_tag(self):
        before = self.tag()
        pins = self.tools / "ocaml" / "toolchain.json"
        pins.write_text(pins.read_text().replace('"ocamlformat": "', '"ocamlformat": "9'))
        self.assertNotEqual(self.tag(), before)

    def test_the_image_is_tagged_for_the_projects(self):
        (self.images / self.tag().split("/")[-1]).touch()
        result = self.run_script(str(self.project))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [f"image inspect {self.tag()}",
                                        f"image tag {self.tag()} xynolog-ocaml-toolchain"])

    def test_a_project_off_the_pins_builds_nothing(self):
        (self.project / ".ocamlformat").write_text("version=0.1.0\n")
        result = self.run_script(str(self.project))
        self.assertEqual(result.returncode, 1)
        self.assertIn(".ocamlformat", result.stderr)
        self.assertFalse(self.log.exists())

    def test_tag_with_projects_is_a_usage_error(self):
        self.assertEqual(self.run_script("--tag", str(self.project)).returncode, 2)
        self.assertEqual(self.run_script().returncode, 2)


if __name__ == "__main__":
    unittest.main()
