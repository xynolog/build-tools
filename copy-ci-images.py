#!/usr/bin/env python3
"""Copy to ghcr.io/xynolog/ci-build-tools the images ci-images lists.

    python3 copy-ci-images.py missing              the listed images with no copy yet, as JSON
    python3 copy-ci-images.py copy <image>         copies one of them
    python3 copy-ci-images.py check                each missing one is there to copy, for Linux alone

A copy is the whole upstream index, every platform of it, so it has the digest
upstream gives it (ci_registry.py names it by that digest). Only the workflow
ci-images.yml copies, on a push to main; a pull request checks.
"""

import argparse
import json
import subprocess
import sys

import ci_registry


def missing() -> list:
    absent = []
    for image in ci_registry.listed():
        held = ci_registry.published(image.copy)
        if held is None:
            absent.append(image)
        elif held != image.digest:
            raise SystemExit(f"{image.copy} holds {held}, not {image.digest}")
    return absent


def source(upstream: str) -> str:
    """Where skopeo reads an image from: by its digest, with Docker Hub's names written out."""
    tagged, digest = upstream.split("@")
    name = tagged.rsplit(":", 1)[0]
    first = name.split("/")[0]
    if first == name:
        name = f"docker.io/library/{name}"
    elif "." not in first:
        name = f"docker.io/{name}"
    return f"docker://{name}@{digest}"


def check(image) -> None:
    inspected = subprocess.run(
        ["skopeo", "inspect", "--raw", "--retry-times", "3", source(image.upstream)],
        check=True, stdout=subprocess.PIPE, text=True)
    platforms = {(entry["platform"]["os"], entry["platform"]["architecture"])
                 for entry in json.loads(inspected.stdout)["manifests"]}
    if any(system == "windows" for system, _ in platforms):
        raise SystemExit(f"{image.upstream} holds Windows images, which are under Microsoft's own terms: "
                         "list a tag of it that is for Linux alone")
    if ("linux", "amd64") not in platforms:
        raise SystemExit(f"{image.upstream} has no linux/amd64 image: {sorted(platforms)}")
    print(f"{image.upstream} is there to copy")


def main(argv: list) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("missing")
    commands.add_parser("check")
    commands.add_parser("copy").add_argument("image")
    arguments = parser.parse_args(argv)
    if arguments.command == "missing":
        print(json.dumps([image.upstream for image in missing()]))
    elif arguments.command == "check":
        for image in missing():
            check(image)
    else:
        image = ci_registry.listed_image(arguments.image)
        subprocess.run(["skopeo", "copy", "--all", "--preserve-digests", "--retry-times", "3",
                        source(image.upstream), f"docker://{image.copy}"], check=True)
        held = ci_registry.published(image.copy)
        if held != image.digest:
            raise SystemExit(f"{image.copy} holds {held}, not {image.digest}")


if __name__ == "__main__":
    main(sys.argv[1:])
