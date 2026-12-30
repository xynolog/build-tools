#!/usr/bin/env python3
"""The container images a repository's CI uses, each from a package of ours on ghcr.io.

    python3 build-tools/ci-images.py --root . copy <name>     a pulled image's copy
    python3 build-tools/ci-images.py --root . pulled <name>   that copy, present in the engine
    python3 build-tools/ci-images.py --root . built <name>    an image built once, present in the engine
    python3 build-tools/ci-images.py --root . tag <name>      that image's reference, and nothing done
    python3 build-tools/ci-images.py --root . publish         pushes each built one its package lacks
    python3 build-tools/ci-images.py --root . check           no file names an image any other way

The repository declares them in ci-images.json, at its root:

    {
      "package": "xynolog/ci-sdk",
      "pulls": {
        "python": "python:3.12-bookworm",
        "rust": {"command": ["sh", "rust/scripts/rust-toolchain.sh"], "image": "rust:{}-bookworm"}
      },
      "builds": {
        "tools": {
          "dockerfile": "tools/Dockerfile",
          "inputs": ["tools/*.json"],
          "images": {"RUST_IMAGE": "rust"},
          "values": {"RELEASE": {"command": ["cat", "RELEASE"], "value": "{}"}},
          "platform": "amd64"
        }
      },
      "elsewhere": {"scripts/clean-room.sh": "Why this path may ask a public registry."}
    }

"pulls" gives each upstream image a name. A version another file owns is read
by a command, run at the root, whose every line of output makes an image.
`copy` prints the copy of each (ci_registry.py), and refuses one that
build-tools' ci-images does not list. `pulled` prints the same, once the
engine has each: a script that runs one takes it from here, since `docker run`
gives up at the first download that breaks off.

"builds" are the images made once for each change of what they are made from:
the Dockerfile, the inputs (paths at the root, * among them), the images and
values it takes as build arguments, and the platform, which is the machine's
where none is given. Their digest is the tag in ghcr.io/<package>, which
names the organization the repository is in: no other's token may write it. The
build is handed those files alone, at their own paths, so it cannot read one
the tag does not cover. `built` uses the image the engine has, or pulls it; it
builds it only where ghcr.io says the package has no such tag. A pull that
fails is tried again.

`check` reads every file git tracks but prose and lockfiles. A Dockerfile is
handed its images as arguments with no default, a script gets its images from
this one, and only a Dockerfile of "builds" asks a distribution's mirror or
opam. "elsewhere" is for the paths that may do otherwise, each with its reason;
one that excuses nothing is refused, so none outlives what it was about.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import itertools
import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Iterator, NamedTuple

import ci_registry

HERE = Path(__file__).resolve().parent
KEYS = {
    "the declaration": ({"package"}, {"pulls", "builds", "elsewhere"}),
    "pulls": ({"command", "image"}, set()),
    "builds": ({"dockerfile", "inputs"}, {"images", "values", "platform"}),
    "values": ({"command", "value"}, set()),
}
PACKAGE = re.compile(rf"(?:{'|'.join(ci_registry.OWNERS)})/[a-z0-9][a-z0-9._-]*")
ARCHITECTURES = {"x86_64": "amd64", "aarch64": "arm64", "arm64": "arm64"}


def held_to_keys(kind: str, table: dict, where: str) -> dict:
    required, optional = KEYS[kind]
    if not required <= set(table) <= required | optional:
        raise SystemExit(f"ci-images.json: {where} has the keys {sorted(table)}, not {sorted(required)}"
                         + (f" and of {sorted(optional)}" if optional else ""))
    return table


class Declaration:
    def __init__(self, root: Path):
        self.root = root
        table = held_to_keys("the declaration", json.loads((root / "ci-images.json").read_text()), "the file")
        if not PACKAGE.fullmatch(table["package"]):
            raise SystemExit(f"ci-images.json: the package is {table['package']!r}, not <organization>/<name>, "
                             f"the organization one of {', '.join(ci_registry.OWNERS)}")
        self.package: str = f"{ci_registry.HOST}/{table['package']}"
        self.pulls: dict = table.get("pulls", {})
        self.builds: dict = table.get("builds", {})
        self.elsewhere: dict = table.get("elsewhere", {})

    def named(self, table: dict, name: str):
        if name not in table:
            raise SystemExit(f"ci-images.json declares no {name}: it has {sorted(table)}")
        return table[name]

    def lines(self, command: list, text: str) -> list[str]:
        """`text`, once for each line a command prints, with the line in its {}."""
        ran = subprocess.run(command, cwd=self.root, stdout=subprocess.PIPE, text=True)
        if ran.returncode:
            raise SystemExit(f"ci-images.json: {command} exited {ran.returncode}")
        if not ran.stdout.strip():
            raise SystemExit(f"ci-images.json: {command} printed nothing")
        return [text.replace("{}", line) for line in ran.stdout.splitlines()]

    def images(self, name: str) -> list[ci_registry.Image]:
        pull = self.named(self.pulls, name)
        if isinstance(pull, str):
            return [ci_registry.listed_image(pull)]
        held_to_keys("pulls", pull, name)
        return [ci_registry.listed_image(image) for image in self.lines(pull["command"], pull["image"])]

    def one_image(self, name: str) -> ci_registry.Image:
        images = self.images(name)
        if len(images) != 1:
            raise SystemExit(f"ci-images.json: {name} is {len(images)} images, and a build takes one")
        return images[0]

    def one_value(self, name: str, table: dict) -> str:
        held_to_keys("values", table, name)
        return "\n".join(self.lines(table["command"], table["value"]))


class Build:
    """An image made once for each change of what it is made from."""

    def __init__(self, declaration: Declaration, name: str):
        table = held_to_keys("builds", declaration.named(declaration.builds, name), name)
        root = declaration.root
        self.root = root
        self.dockerfile: str = table["dockerfile"]
        self.files = {self.dockerfile}
        for pattern in table["inputs"]:
            matched = {path.relative_to(root).as_posix() for path in root.glob(pattern) if path.is_file()}
            if not matched:
                raise SystemExit(f"ci-images.json: {name}'s input {pattern} matches no file")
            self.files |= matched
        self.images = {argument: declaration.one_image(pull) for argument, pull in table.get("images", {}).items()}
        self.values = {argument: declaration.one_value(argument, value)
                       for argument, value in table.get("values", {}).items()}
        architecture = table["platform"] if "platform" in table else ARCHITECTURES[platform.machine()]
        self.platform = f"linux/{architecture}"
        made_from = {
            "platform": self.platform,
            "dockerfile": self.dockerfile,
            "images": {argument: image.digest for argument, image in self.images.items()},
            "values": self.values,
            "files": {file: [bool((root / file).stat().st_mode & 0o100),
                             hashlib.sha256((root / file).read_bytes()).hexdigest()] for file in self.files},
        }
        digest = hashlib.sha256(json.dumps(made_from, sort_keys=True).encode()).hexdigest()[:16]
        self.reference = f"{declaration.package}:{name}-{architecture}-{digest}"

    def base(self, image: ci_registry.Image) -> str:
        """Where the build reads an image from. One build-tools lists but has not copied yet, as in the pull
        request that lists it, is read from upstream: by its digest, so it is the same image."""
        if ci_registry.published(image.copy) is None:
            print(f"{image.upstream} has no copy yet, so it is read from its own registry", file=sys.stderr)
            return image.upstream
        return image.pinned_copy

    def build(self, runtime: str) -> None:
        arguments = {**{name: self.base(image) for name, image in self.images.items()}, **self.values}
        with tempfile.TemporaryDirectory() as context:
            for file in self.files:
                target = Path(context, file)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(self.root / file, target)
            engine(runtime, "build", "--platform", self.platform, "--tag", self.reference,
                   *(part for name, value in arguments.items() for part in ("--build-arg", f"{name}={value}")),
                   "--file", str(Path(context, self.dockerfile)), context)

    def ensure(self, runtime: str) -> None:
        if present(runtime, self.reference):
            return
        if ci_registry.published(self.reference) is None:
            print(f"ghcr.io has no {self.reference}, so it is built here", file=sys.stderr)
            self.build(runtime)
        else:
            pull_image(runtime, self.platform, self.reference)


def present(runtime: str, reference: str) -> bool:
    return subprocess.run([runtime, "image", "inspect", reference],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def pull_image(runtime: str, on: str, reference: str) -> None:
    """Has the engine pull an image. It keeps the layers it has when a download breaks off, so each try asks for less."""
    for left in reversed(range(ci_registry.TRIES)):
        if subprocess.run([runtime, "image", "pull", "--platform", on, reference], stdout=2).returncode == 0:
            return
        if left:
            print(f"{reference} was not pulled: {left} more tries", file=sys.stderr)
            time.sleep(2 ** (ci_registry.TRIES - left))
    raise SystemExit(f"{runtime} image pull failed")


def engine(runtime: str, *arguments: str) -> None:
    """Runs the container engine, what it prints on standard error: standard output is for the reference."""
    if subprocess.run([runtime, *arguments], stdout=2).returncode:
        raise SystemExit(f"{runtime} {' '.join(arguments[:2])} failed")


def detect_runtime() -> str:
    detected = subprocess.run(["bash", "-c", 'source "$1"; detect_container_runtime', "bash",
                               str(HERE / "container-runtime.sh")], stdout=subprocess.PIPE, text=True)
    if detected.returncode:
        raise SystemExit(detected.returncode)
    return detected.stdout.strip()


# What `check` reads, and what it refuses there.

PROSE_AND_LOCKS = re.compile(r"\.(md|lock|lockfile|sum)$|(^|/)(package-lock\.json|NOTICE)$")
IS_DOCKERFILE = re.compile(r"(dockerfile|containerfile)[^/]*$", re.I)
IS_YAML = re.compile(r"\.ya?ml$")
COMMENT = re.compile(r"\s*(#|//|\*(\s|$))")
HEREDOC = re.compile(r"""<<-?["']?(\w+)["']?""")
# A whole word that is a variable, as a script or a Dockerfile writes one.
VARIABLE = re.compile(r"\$\{?(\w+)\}?")
ENGINE = re.compile(r"""(?:\b(?:docker|podman|container)|\$\{?\w*(?:runtime|engine)\w*\}?"?)\s+"""
                    r"""(?:image\s+|container\s+)?(?:run|create|pull)(?=\s|$)(.*)""", re.I)
WORD = re.compile(r"""(?:"[^"]*"|'[^']*'|[^\s"'])+""")
# The engine's options that take no value; every other one takes the next word.
FLAGS = {"--rm", "-d", "--detach", "-i", "--interactive", "-t", "--tty", "-it", "-ti", "--init", "--privileged",
         "--read-only", "-q", "--quiet"}
# A variable whose name says it holds an image: one given as name:tag, however the
# language writes it, or any one a shell or a build argument is given.
HELD = re.compile(r"""\b\w*image["']?\s*[:=]\s*["']?([a-z0-9][a-z0-9._/-]*:[\w${(][^\s"'`,]*)"""
                  r"""|(?:^|[\s;"'])\w*IMAGE=["']?([a-z0-9][a-z0-9._/-]*)(?=["'\s]|$)""", re.I)
PACKAGES = tuple(f"{ci_registry.HOST}/{owner}/" for owner in ci_registry.OWNERS)
OURS = ("xynolog-", *PACKAGES)
YAML_IMAGE = re.compile(r"""\s*(?:-\s+)?(?:container|image):\s+["']?([^\s"']+)|.*uses:\s+docker://(\S+)""")
BUILDX = re.compile(r"(\s*)-?\s*uses:\s+docker/setup-buildx-action")
MIRROR = re.compile(r"""(?:^|[\s;&|("'`])(apt-get|apt|apk|opam)\s+(?:(?:-\S+|[^\s=-][^\s=]*=\S+)\s+)*"""
                    r"""(?:update|install|add|upgrade|dist-upgrade|init|repository\s+(?:add|set-url)|switch\s+create)\b""")


class Finding(NamedTuple):
    line: int
    what: str


def indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def commands(text: str) -> Iterator[tuple[int, str]]:
    """Each line with its number, the lines a backslash continues joined to it."""
    number, joined = 0, ""
    for at, line in enumerate(text.splitlines(), start=1):
        number = number or at
        if line.rstrip().endswith("\\"):
            joined += line.rstrip()[:-1] + " "
            continue
        yield number, joined + line
        number, joined = 0, ""
    if joined:
        yield number, joined


def engine_image(arguments: str) -> str | None:
    """The image an engine's command line names, or None where the line does not hold it."""
    words = iter(WORD.findall(arguments))
    for word in words:
        if "[@]" in word:
            continue
        if word.startswith("-"):
            if word not in FLAGS and "=" not in word:
                next(words, None)
            continue
        return word.strip("\"'")
    return None


def is_given(image: str) -> bool:
    """Whether a command's image is a variable's, or one of xynolog's own."""
    return image.startswith(("$", *OURS))


def in_dockerfile(text: str) -> Iterator[Finding]:
    stages: set[str] = set()
    defaults: dict[str, bool] = {}

    def refused(image: str) -> bool:
        variable = VARIABLE.fullmatch(image)
        if variable:
            return defaults.get(variable[1], True)
        return not (image in stages or image == "scratch" or image.startswith(PACKAGES))

    heredoc = None
    for number, line in commands(text):
        if heredoc:
            if line.strip() == heredoc:
                heredoc = None
            continue
        if re.match(r"#\s*syntax\s*=", line, re.I):
            yield Finding(number, f"pulls BuildKit's frontend from Docker Hub: {line.strip()}")
        if COMMENT.match(line):
            continue
        opened = HEREDOC.search(line)
        heredoc = opened[1] if opened else None
        words = line.split()
        instruction = words[0].upper() if words else ""
        if instruction == "ARG":
            for argument in words[1:]:
                name, default, _ = argument.partition("=")
                defaults[name] = bool(default)
        if instruction == "FROM":
            image, *rest = [word for word in words[1:] if not word.startswith("--")]
            if refused(image):
                yield Finding(number, f"FROM {image} is no argument without a default")
            if rest:
                stages.add(rest[1])
        for image in re.findall(r"(?:--from=|\bfrom=)([^\s,]+)", line) if instruction in ("COPY", "ADD", "RUN") else ():
            if refused(image) and not image.isdigit():
                yield Finding(number, f"reads from {image}, which is no stage")


def in_yaml(text: str) -> Iterator[Finding]:
    lines = text.splitlines()
    for number, line in enumerate(lines, start=1):
        if COMMENT.match(line):
            continue
        named = YAML_IMAGE.match(line)
        if named:
            image = named[1] or named[2]
            if not is_given(image) and image[0] not in "{|>":
                yield Finding(number, f"names the image {image}")
        step = BUILDX.match(line)
        if step:
            rest = []
            for following in lines[number:]:
                if following.strip() and (indent(following) < len(step[1]) or following.lstrip().startswith("- ")):
                    break
                rest.append(following)
            if not re.search(r"\bimage=\$", "\n".join(rest)):
                yield Finding(number, "sets buildx up with moby/buildkit from Docker Hub: give driver-opts its copy, as image=")


def folded(text: str, number: int) -> str:
    """The lines of YAML below one that are no less indented than it, which a folded command runs on into."""
    line, *below = text.splitlines()[number - 1:]
    return " ".join(itertools.takewhile(lambda each: each.strip() and indent(each) >= indent(line), below))


def in_commands(text: str, yaml: bool) -> Iterator[Finding]:
    for number, line in commands(text):
        if COMMENT.match(line):
            continue
        called = ENGINE.search(line)
        if called:
            image = engine_image(f"{called[1]} {folded(text, number)}" if yaml else called[1])
            if image is not None and not is_given(image):
                yield Finding(number, f"runs or pulls the image {image}")
        for tagged, bare in HELD.findall(line):
            if not is_given(tagged or bare):
                yield Finding(number, f"holds the image {tagged or bare}")


def listed_names() -> re.Pattern:
    """An upstream image the list has, at any version, wherever a file writes it."""
    tags: dict[str, set[str]] = {}
    for image in ci_registry.listed():
        tags.setdefault(image.name, set()).add(image.tag)
    names = "|".join(
        re.escape(name) + ":" + (r"[\w${]" if "/" in name else
                                 rf"(?:\d|\$|\{{\w*\}}|{'|'.join(map(re.escape, sorted(of_name)))})")
        for name, of_name in sorted(tags.items()))
    return re.compile(rf"(?<![\w./:-])(?:docker\.io/(?:library/)?)?(?:{names})[^\s\"'`]*")


def in_any(text: str, names: re.Pattern) -> Iterator[Finding]:
    for number, line in enumerate(text.splitlines(), start=1):
        if COMMENT.match(line):
            continue
        for image in names.findall(line):
            if "/" not in image.partition(":")[2]:
                yield Finding(number, f"names the image {image}")
        mirror = MIRROR.search(line)
        if mirror:
            yield Finding(number, f"asks a package mirror: {mirror[0].strip()}")


def findings(path: str, text: str, names: re.Pattern, built: set[str]) -> Iterator[Finding]:
    if IS_DOCKERFILE.search(path):
        yield from in_dockerfile(text)
    if IS_YAML.search(path):
        yield from in_yaml(text)
    yield from in_commands(text, yaml=IS_YAML.search(path) is not None)
    for finding in in_any(text, names):
        if path not in built or not finding.what.startswith("asks a package mirror"):
            yield finding


def tracked(root: Path) -> Iterator[str]:
    listing = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], check=True, stdout=subprocess.PIPE, text=True)
    for path in listing.stdout.split("\0"):
        file = root / path
        if path and path != "ci-images.json" and not PROSE_AND_LOCKS.search(path) and file.is_file() and not file.is_symlink():
            yield path


def check(declaration: Declaration) -> None:
    copies = {image for name in declaration.pulls for image in declaration.images(name)}
    builds = [Build(declaration, name) for name in declaration.builds]
    built = {build.dockerfile for build in builds}
    names = listed_names()
    refused, needed = [], set()
    for path in tracked(declaration.root):
        text = (declaration.root / path).read_text(errors="replace")
        found = sorted({finding.line: finding for finding in findings(path, text, names, built)}.values())
        excuses = {pattern for pattern in declaration.elsewhere if fnmatch.fnmatchcase(path, pattern)}
        if found and excuses:
            needed |= excuses
        else:
            refused += [f"{path} line {finding.line} {finding.what}" for finding in found]
    if refused:
        raise SystemExit("\n".join([*refused, "CI's images come from our packages on ghcr.io: declare each in "
                                              "ci-images.json, and ask build-tools/ci-images.py for it"]))
    idle = sorted(set(declaration.elsewhere) - needed)
    if idle:
        raise SystemExit(f"ci-images.json: elsewhere excuses nothing in {', '.join(idle)}")
    print(f"{len(copies)} images CI pulls are copies, {len(builds)} are built once, and no file names another")


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, required=True, help="the repository whose ci-images.json is read")
    parsers = parser.add_subparsers(dest="command", required=True)
    for command in ("copy", "pulled", "built", "tag"):
        parsers.add_parser(command).add_argument("name")
    for command in ("publish", "check"):
        parsers.add_parser(command)
    arguments = parser.parse_args(argv)
    declaration = Declaration(arguments.root.resolve())
    if arguments.command == "copy":
        print("\n".join(image.pinned_copy for image in declaration.images(arguments.name)))
    elif arguments.command == "pulled":
        runtime = detect_runtime()
        for image in declaration.images(arguments.name):
            if not present(runtime, image.pinned_copy):
                pull_image(runtime, f"linux/{ARCHITECTURES[platform.machine()]}", image.pinned_copy)
            print(image.pinned_copy)
    elif arguments.command == "tag":
        print(Build(declaration, arguments.name).reference)
    elif arguments.command == "built":
        build = Build(declaration, arguments.name)
        build.ensure(detect_runtime())
        print(build.reference)
    elif arguments.command == "publish":
        for name in declaration.builds:
            build = Build(declaration, name)
            if ci_registry.published(build.reference) is None:
                runtime = detect_runtime()
                build.ensure(runtime)
                engine(runtime, "image", "push", build.reference)
    else:
        check(declaration)


if __name__ == "__main__":
    main(sys.argv[1:])
