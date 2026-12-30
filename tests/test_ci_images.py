"""ci-images.py gives a repository its CI's images from our packages on ghcr.io, and refuses one named any other way."""

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ci_registry  # noqa: E402

spec = importlib.util.spec_from_file_location("ci_images", ROOT / "ci-images.py")
ci_images = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci_images)

DIGEST = "sha256:" + "a" * 64
OTHER = "sha256:" + "b" * 64
COPIES = "ghcr.io/xynolog/ci-build-tools"
PYTHON = f"{COPIES}:python-3.12-bookworm-aaaaaaaaaaaa@{DIGEST}"
NODE = f"{COPIES}:node-26-bookworm-aaaaaaaaaaaa@{DIGEST}"

# A Docker that has the images named by files in $IMAGES, and lists what a build is handed. A download breaks off for
# each line of $BROKEN.
ENGINE = """#!/bin/sh
printf "%s\\n" "$*" >> "$CALLS"
for last; do :; done
name="$(printf %s "$last" | tr / _)"
case "$1 $2" in
  "image inspect") test -e "$IMAGES/$name" ;;
  "image pull")
    if test -s "$BROKEN"; then sed -i.last 1d "$BROKEN"; exit 1; fi
    test -e "$REGISTRY/$name" ;;
  build\\ *) (cd "$last" && find . -type f | sort) >> "$CALLS" ;;
esac
"""


class Repository(unittest.TestCase):
    """A repository whose CI pulls Python and Node, and builds one image once."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root = base / "repository"
        self.root.mkdir()
        subprocess.run(["git", "init", "--quiet", self.root], check=True)
        listed = base / "lists" / "floating" / "Dockerfile"
        listed.parent.mkdir(parents=True)
        listed.write_text(f"FROM python:3.12-bookworm@{DIGEST}\nFROM node:26-bookworm@{DIGEST}\n"
                          f"FROM debian:trixie-slim@{OTHER}\n")
        self.calls = base / "calls"
        self.images = base / "images"
        self.registry = base / "registry"
        self.broken = base / "broken"
        for directory in (self.images, self.registry, base / "bin"):
            directory.mkdir()
        engine = base / "bin" / "docker"
        engine.write_text(ENGINE)
        engine.chmod(0o755)
        environment = {"PATH": f"{base / 'bin'}:/usr/bin:/bin", "CONTAINER_RUNTIME": "docker",
                       "CALLS": str(self.calls), "IMAGES": str(self.images), "REGISTRY": str(self.registry),
                       "BROKEN": str(self.broken)}
        self.published = mock.Mock(side_effect=lambda reference: DIGEST if self.held(self.registry, reference) else None)
        for patch in (mock.patch.object(ci_registry, "LISTS", base / "lists"),
                      mock.patch.object(ci_registry, "published", self.published),
                      mock.patch.object(ci_images.time, "sleep"),
                      mock.patch.dict(os.environ, environment)):
            patch.start()
            self.addCleanup(patch.stop)
        self.write("node-major", "26\n")
        self.write("tools/Dockerfile", "ARG PYTHON_IMAGE\nARG GREETING\nFROM ${PYTHON_IMAGE}\n"
                                       "COPY tools/pins.json /\nRUN apt-get update && apt-get install -y jq\n")
        self.write("tools/pins.json", "{}")
        self.write("tools/unread", "not an input")
        self.declaration = {
            "package": "xynoros/ci-example",
            "pulls": {"python": "python:3.12-bookworm",
                      "node": {"command": ["cat", "node-major"], "image": "node:{}-bookworm"}},
            "builds": {"tools": {"dockerfile": "tools/Dockerfile", "inputs": ["tools/*.json"],
                                 "images": {"PYTHON_IMAGE": "python"},
                                 "values": {"GREETING": {"command": ["cat", "node-major"], "value": "node {}"}}}},
        }

    @staticmethod
    def held(directory, reference):
        return (directory / reference.replace("/", "_")).exists()

    @staticmethod
    def hold(directory, reference):
        (directory / reference.replace("/", "_")).touch()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def run_tool(self, *arguments):
        """What the tool printed, with the declaration as the test left it."""
        self.write("ci-images.json", json.dumps(self.declaration))
        printed, self.said = io.StringIO(), io.StringIO()
        with redirect_stdout(printed), redirect_stderr(self.said):
            ci_images.main(["--root", str(self.root), *arguments])
        return printed.getvalue().strip()

    def engine_calls(self):
        return [line for line in self.calls.read_text().splitlines() if line != "info"] if self.calls.exists() else []


class Copies(Repository):
    def test_a_name_gives_the_copy_of_the_image_it_stands_for(self):
        self.assertEqual(self.run_tool("copy", "python"), PYTHON)

    def test_a_copy_is_pulled_once_and_a_download_that_breaks_off_is_tried_again(self):
        self.hold(self.registry, PYTHON)
        self.broken.write_text("once\ntwice\n")
        self.assertEqual(self.run_tool("pulled", "python"), PYTHON)
        self.assertEqual([call.split()[1] for call in self.engine_calls()], ["inspect", "pull", "pull", "pull"])
        self.calls.unlink()
        self.hold(self.images, PYTHON)
        self.assertEqual(self.run_tool("pulled", "python"), PYTHON)
        self.assertEqual(self.engine_calls(), [f"image inspect {PYTHON}"])

    def test_a_copy_that_never_comes_ends_the_run(self):
        with self.assertRaisesRegex(SystemExit, "pull failed"):
            self.run_tool("pulled", "python")
        self.assertEqual(len(self.engine_calls()), 1 + ci_registry.TRIES)

    def test_a_version_is_read_from_its_owner(self):
        self.assertEqual(self.run_tool("copy", "node"), NODE)
        self.write("node-major", "27\n")
        with self.assertRaisesRegex(SystemExit, "node:27-bookworm is not copied"):
            self.run_tool("copy", "node")

    def test_a_command_that_prints_several_versions_gives_a_copy_of_each(self):
        self.declaration["pulls"]["all"] = {"command": ["printf", "python:3.12-bookworm\\nnode:26-bookworm\\n"], "image": "{}"}
        self.assertEqual(self.run_tool("copy", "all").splitlines(), [PYTHON, NODE])

    def test_a_command_that_fails_or_prints_nothing_ends_the_run(self):
        self.declaration["pulls"]["node"]["command"] = ["false"]
        with self.assertRaises(SystemExit):
            self.run_tool("copy", "node")
        self.declaration["pulls"]["node"]["command"] = ["true"]
        with self.assertRaisesRegex(SystemExit, "printed nothing"):
            self.run_tool("copy", "node")

    def test_an_undeclared_name_and_an_unknown_key_are_refused(self):
        with self.assertRaisesRegex(SystemExit, "ruby"):
            self.run_tool("copy", "ruby")
        self.declaration["pull"] = {}
        with self.assertRaisesRegex(SystemExit, "pull"):
            self.run_tool("copy", "python")


class BuiltOnce(Repository):
    def tag(self):
        return self.run_tool("tag", "tools")

    def test_the_tag_names_the_image_the_platform_and_the_inputs(self):
        self.assertRegex(self.tag(), r"^ghcr\.io/xynoros/ci-example:tools-(amd64|arm64)-[0-9a-f]{16}$")
        self.assertEqual(self.tag(), self.tag())

    def test_a_package_that_names_no_organization_of_ours_is_refused(self):
        for package in ("ci-example", "someone/ci-example", "xynoros/", "xynoros/a/b", "ghcr.io/xynoros/ci-example"):
            self.declaration["package"] = package
            with self.subTest(package), self.assertRaisesRegex(SystemExit, "xynolog, xynoros"):
                self.tag()

    def test_everything_the_build_reads_moves_the_tag(self):
        seen = {self.tag()}
        for name in ("tools/Dockerfile", "tools/pins.json", "node-major"):
            text = (self.root / name).read_text()
            self.write(name, text.replace("26", "26.1") if name == "node-major" else text + "\n")
            if name == "node-major":
                del self.declaration["pulls"]["node"]
            seen.add(self.tag())
        (self.root / "tools/pins.json").chmod(0o755)
        seen.add(self.tag())
        self.write("tools/more.json", "{}")
        seen.add(self.tag())
        self.declaration["builds"]["tools"]["images"]["PYTHON_IMAGE"] = "debian"
        self.declaration["pulls"]["debian"] = "debian:trixie-slim"
        seen.add(self.tag())
        self.declaration["builds"]["tools"]["platform"] = "s390x"
        seen.add(self.tag())
        self.assertEqual(len(seen), 8)

    def test_a_file_that_is_no_input_is_not_in_the_build_and_moves_nothing(self):
        before = self.tag()
        self.write("tools/unread", "changed")
        self.assertEqual(self.tag(), before)
        self.run_tool("built", "tools")
        self.assertEqual([line for line in self.engine_calls() if line.startswith("./")],
                         ["./tools/Dockerfile", "./tools/pins.json"])

    def test_an_input_that_matches_nothing_is_refused(self):
        self.declaration["builds"]["tools"]["inputs"].append("tools/*.lock")
        with self.assertRaisesRegex(SystemExit, r"tools/\*\.lock"):
            self.tag()

    def test_an_image_this_machine_has_is_used_as_it_is(self):
        self.hold(self.images, self.tag())
        self.assertEqual(self.run_tool("built", "tools"), self.tag())
        self.assertEqual(self.engine_calls(), [f"image inspect {self.tag()}"])
        self.published.assert_not_called()

    def test_an_image_the_package_has_is_pulled(self):
        self.hold(self.registry, self.tag())
        self.assertEqual(self.run_tool("built", "tools"), self.tag())
        self.assertEqual(self.engine_calls(), [f"image inspect {self.tag()}", f"image pull --platform linux/{self.tag().split('tools-')[1].split('-')[0]} {self.tag()}"])

    def test_an_image_the_package_lacks_is_built_and_the_run_says_so(self):
        tag = self.tag()
        self.assertEqual(self.run_tool("built", "tools"), tag)
        self.assertIn(f"has no {tag}", self.said.getvalue())
        build = self.engine_calls()[1]
        self.assertTrue(build.startswith("build "), build)
        for part in (f"--tag {self.tag()} ", "--build-arg PYTHON_IMAGE=", "--build-arg GREETING=node 26 "):
            self.assertIn(part, build)

    def test_a_base_with_no_copy_yet_is_read_from_upstream_by_the_same_digest(self):
        tag = self.tag()
        self.run_tool("built", "tools")
        self.assertIn(f"--build-arg PYTHON_IMAGE=python:3.12-bookworm@{DIGEST} ", self.engine_calls()[1])
        self.assertIn(f"python:3.12-bookworm@{DIGEST} has no copy yet", self.said.getvalue())
        self.calls.unlink()
        self.hold(self.registry, PYTHON.split("@")[0])
        self.run_tool("built", "tools")
        self.assertIn(f"--build-arg PYTHON_IMAGE={PYTHON} ", self.engine_calls()[1])
        self.assertEqual(self.tag(), tag)

    def test_a_package_that_cannot_be_read_builds_nothing(self):
        self.published.side_effect = SystemExit("ghcr.io does not say")
        with self.assertRaisesRegex(SystemExit, "does not say"):
            self.run_tool("built", "tools")
        self.assertEqual(self.engine_calls(), [f"image inspect {self.tag()}"])

    def test_a_download_that_breaks_off_is_tried_again(self):
        self.hold(self.registry, self.tag())
        self.broken.write_text("once\n")
        self.assertEqual(self.run_tool("built", "tools"), self.tag())
        self.assertEqual([call.split()[1] for call in self.engine_calls()], ["inspect", "pull", "pull"])

    def test_a_pull_that_fails_builds_nothing(self):
        self.published.side_effect = None
        self.published.return_value = DIGEST
        with self.assertRaises(SystemExit):
            self.run_tool("built", "tools")
        self.assertFalse([call for call in self.engine_calls() if call.startswith("build")])

    def test_publish_pushes_what_the_package_lacks(self):
        self.run_tool("publish")
        self.assertEqual(self.engine_calls()[-1], f"image push {self.tag()}")
        self.calls.unlink()
        self.hold(self.registry, self.tag())
        self.run_tool("publish")
        self.assertEqual(self.engine_calls(), [])


class NothingElse(Repository):
    """`check`: an image CI uses is a declared one."""

    def check(self):
        self.write("ci-images.json", json.dumps(self.declaration))
        subprocess.run(["git", "-C", self.root, "add", "--all"], check=True)
        return self.run_tool("check")

    def refused(self, name, text, *messages):
        self.write(name, text)
        with self.assertRaises(SystemExit) as refusal:
            self.check()
        for message in (name, *messages):
            self.assertIn(message, str(refusal.exception))
        (self.root / name).unlink()

    def allowed(self, name, text):
        self.write(name, text)
        self.check()

    def test_the_repository_passes(self):
        self.assertIn("2 images", self.check())

    def test_a_declared_image_the_list_lacks_is_refused(self):
        self.declaration["pulls"]["redis"] = "redis:8"
        with self.assertRaisesRegex(SystemExit, "redis:8 is not copied"):
            self.check()

    def test_an_image_a_dockerfile_names_itself_is_refused(self):
        self.refused("a.Dockerfile", "FROM redis:8\n", "line 1", "redis:8")
        self.refused("Containerfile", "FROM scratch\nCOPY --from=redis:8 /a /a\n", "line 2")
        self.refused("b/Dockerfile", "FROM scratch\nRUN --mount=type=bind,from=redis:8 true\n", "line 2")
        self.refused("Dockerfile", "ARG IMAGE=redis:8\nFROM ${IMAGE}\n", "IMAGE")
        self.refused("Dockerfile", "ARG RELEASE\nFROM alpine:${RELEASE}\n", "line 2")
        self.refused("Dockerfile", "# syntax=docker/dockerfile:1\nFROM scratch\n", "line 1")

    def test_a_dockerfile_that_is_handed_its_images_passes(self):
        self.allowed("Dockerfile", "ARG IMAGE\nARG OTHER\nFROM --platform=linux/amd64 ${IMAGE} AS base\nFROM $OTHER\n"
                                   "COPY --from=base /a /a\nFROM base\nFROM scratch\n"
                                   "FROM ghcr.io/xynolog/ci-build-tools:1@sha256:0\n"
                                   "FROM ghcr.io/xynoros/ci-images:1@sha256:0\n")
        self.allowed("Dockerfile", "FROM scratch\nRUN python3 - <<'PYTHON'\nfrom pathlib import Path\nPYTHON\n")

    def test_an_image_after_a_heredoc_is_refused(self):
        self.refused("Dockerfile", "FROM scratch\nRUN python3 - <<'PYTHON'\nfrom pathlib import Path\nPYTHON\nFROM redis:8\n",
                     "line 5", "redis:8")

    def test_an_image_a_script_names_itself_is_refused(self):
        self.refused("a.sh", "docker run --rm redis:8 true\n", "line 1", "redis:8")
        self.refused("a.sh", 'docker run --rm \\\n  --volume "$PWD:/work" \\\n  redis true\n', "line 1", "redis")
        self.refused("a.sh", '"$RUNTIME" run --rm --network=none redis:8\n', "redis:8")
        self.refused("a.sh", "docker pull --quiet redis\n", "redis")
        self.refused("a.sh", 'in_container "node:$NODE_MAJOR-bookworm" true\n', "node:$")
        self.refused("a.sh", "in_container node:26-bookworm true\n", "node:26-bookworm")
        self.refused("a.py", 'run("docker.io/library/debian:trixie-slim")\n', "debian:trixie-slim")

    def test_an_image_held_in_a_variable_is_refused(self):
        for line in ("IMAGE=redis:8", "REDIS_IMAGE=redis", 'local image="redis:$VERSION"', 'IMAGE = "redis:8"',
                     'docker build --build-arg REDIS_IMAGE=redis:8 .', 'docker build --build-arg "IMAGE=redis" .'):
            self.refused("a.sh", line + '\ndocker run "$IMAGE"\n', "line 1", "redis")
        self.refused(".github/workflows/a.yml", "env:\n  REDIS_IMAGE: redis:8\n", "line 2", "redis:8")

    def test_a_variable_that_is_given_its_image_passes(self):
        self.allowed("a.sh", 'IMAGE="$(image python)"\nIMAGE=xynolog-sdk-conformance\nIMAGE=""\nIMAGE_COUNT=3\n'
                             "image = find(images)\n")

    def test_a_script_that_is_given_its_image_passes(self):
        self.allowed("a.sh", 'docker run --rm "${options[@]}" --name redis "$image" true\n'
                             "docker run xynolog-gateway:scan\n# docker run redis:8\n")
        self.allowed("a.mjs", '/**\n * docker run redis:8\n */\nimport { readFileSync } from "node:fs";\n')
        self.allowed("b.sh", 'curl "node:26474/db"\n')

    def test_a_line_is_reported_once(self):
        self.write("a.sh", "docker run --rm node:26-bookworm\n")
        with self.assertRaises(SystemExit) as refusal:
            self.check()
        self.assertEqual(str(refusal.exception).count("a.sh line 1"), 1)

    def test_an_image_a_workflow_names_itself_is_refused(self):
        self.refused(".github/workflows/a.yml", "jobs:\n  a:\n    container: redis:8\n", "line 3", "redis:8")
        self.refused(".github/workflows/a.yml", "    services:\n      a:\n        image: redis:8\n", "redis:8")
        self.refused(".github/workflows/a.yml", "      - uses: docker://redis:8\n", "redis:8")
        self.refused(".github/workflows/a.yml", "      - run: >-\n          docker run --rm\n          node:26-bookworm\n",
                     "line 3", "node:26-bookworm")
        self.refused(".github/workflows/a.yml", "      - name: a\n        run: >-\n          docker run --rm\n"
                                                "          --volume /a:/a\n          redis:8 true\n", "line 3", "redis:8")

    def test_buildx_is_given_the_copy_of_its_builder(self):
        step = "      - uses: docker/setup-buildx-action@v4\n"
        self.refused(".github/workflows/a.yml", step + "      - run: true\n", "line 1", "moby/buildkit")
        self.refused(".github/workflows/a.yml", step + "        with:\n          driver-opts: default-load=true\n", "moby/buildkit")
        self.allowed(".github/workflows/a.yml", step + "        with:\n          driver-opts: |\n"
                                                       "            image=${{ steps.images.outputs.buildkit }}\n")

    def test_a_package_mirror_is_asked_only_by_an_image_built_once(self):
        for command in ("apt-get update", "apt-get -o A=b install -y jq", "sudo apt install jq", "apk add --no-cache jq",
                        "apk upgrade", "opam install . --deps-only", "opam init",
                        "opam repository set-url default x", "opam switch create 5.5"):
            self.refused("a.sh", command + "\n", "line 1", command.split()[0] if "sudo" not in command else "apt")
        self.refused("Dockerfile", "ARG IMAGE\nFROM ${IMAGE}\nRUN apk add jq\n", "line 3")

    def test_a_long_line_of_options_is_read_at_once(self):
        # In a process of its own: a match that backtracks holds this one past any timeout.
        for option in ("-a=b ", "!==! "):
            subprocess.run([sys.executable, "-c", "import runpy, sys; runpy.run_path(sys.argv[1])['MIRROR'].search(sys.argv[2])",
                            ROOT / "ci-images.py", "apt " + option * 60], check=True, timeout=10,
                           env={"PYTHONPATH": str(ROOT)})

    def test_an_exception_names_a_path_and_a_reason_and_is_needed(self):
        self.write("clean-room.sh", "docker run redis:8\n")
        self.declaration["elsewhere"] = {"clean-*.sh": "The clean room resolves from the registries by design."}
        self.check()
        (self.root / "clean-room.sh").unlink()
        with self.assertRaisesRegex(SystemExit, r"clean-\*\.sh"):
            self.check()

    def test_prose_and_lockfiles_are_not_read(self):
        self.allowed("README.md", "Run `docker run redis:8`, or node:26-bookworm.\n")
        self.allowed("worker/NOTICE", "node:26-bookworm\n")


if __name__ == "__main__":
    unittest.main()
