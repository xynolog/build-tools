"""The images CI pulls from ghcr.io: the list of copies, and what a package of ours there holds.

ci-images.py, which every repository runs, and copy-ci-images.py, which this
one's workflow runs, both read it.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import NamedTuple

HOST = "ghcr.io"
# The organizations whose packages are ours. A run's token writes only those of its repository's own.
OWNERS = ("xynolog", "xynoros")
COPIES = f"{HOST}/xynolog/ci-build-tools"
LISTS = Path(__file__).resolve().parent / "ci-images"

LISTED = re.compile(r"FROM (?P<name>[a-z0-9][a-z0-9._/-]*):(?P<tag>[\w.-]+)@(?P<digest>sha256:[0-9a-f]{64})")
MANIFESTS = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))
TRIES = 4


class Image(NamedTuple):
    """An upstream image on the list."""

    name: str
    tag: str
    digest: str

    @property
    def upstream(self) -> str:
        return f"{self.name}:{self.tag}@{self.digest}"

    @property
    def copy(self) -> str:
        """The tag its copy has, which names the digest too, so that no tag ever moves."""
        short = self.digest[len("sha256:"):][:12]
        return f"{COPIES}:{self.name.replace('/', '-')}-{self.tag}-{short}"

    @property
    def pinned_copy(self) -> str:
        return f"{self.copy}@{self.digest}"


def listed() -> list[Image]:
    """What ci-images/floating/Dockerfile and ci-images/pinned/Dockerfile list."""
    images: list[Image] = []
    for path in sorted(LISTS.glob("*/Dockerfile")):
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            if not line.strip() or line.startswith("#"):
                continue
            match = LISTED.fullmatch(line)
            if match is None:
                raise SystemExit(f"{path} line {number} is not FROM <name>:<tag>@sha256:<digest>: {line}")
            image = Image(**match.groupdict())
            if image in images:
                raise SystemExit(f"{path} line {number} lists {image.upstream} twice")
            images.append(image)
    return images


def listed_image(reference: str) -> Image:
    """The image on the list that a reference names, by <name>:<tag> or with its digest."""
    found = [image for image in listed() if reference in (f"{image.name}:{image.tag}", image.upstream)]
    if not found:
        raise SystemExit(
            f"{reference} is not copied to {COPIES}: build-tools' ci-images does not list it. "
            "Add it there, with its digest and its licence, then move this repository's build-tools pin"
        )
    if len(found) > 1:
        raise SystemExit(f"{reference} is listed at {len(found)} digests: ask for one by digest")
    return found[0]


def sign_in() -> dict[str, str]:
    """This machine's sign-in to ghcr.io, where `docker login` has stored one in its own file."""
    config = Path.home() / ".docker" / "config.json"
    if not config.is_file():
        return {}
    stored = json.loads(config.read_text()).get("auths", {}).get(HOST, {})
    return {"Authorization": f"Basic {stored['auth']}"} if "auth" in stored else {}


def answer(url: str, headers: dict[str, str], method: str) -> tuple[bytes, str | None]:
    """The body, and the digest the registry gives it. An answer of no use is asked for again."""
    for left in reversed(range(TRIES)):
        try:
            request = urllib.request.Request(url, headers=headers, method=method)
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read(), response.headers.get("Docker-Content-Digest")
        except urllib.error.HTTPError as error:
            if not left or (error.code < 500 and error.code != 429):
                raise
        except OSError:
            if not left:
                raise
        time.sleep(2 ** (TRIES - left))
    raise AssertionError("every try returned or raised")


def published(reference: str) -> str | None:
    """The digest a package on ghcr.io has under a tag, or None where it has no such tag.

    Only a 404 for the tag is "no such tag". Anything else that is no digest
    ends the run, so a registry that cannot be read is never taken for an
    image that has to be built.
    """
    package, tag = reference[len(f"{HOST}/"):].split(":")
    try:
        body, _ = answer(f"https://{HOST}/token?service={HOST}&scope=repository:{package}:pull", sign_in(), "GET")
    except OSError as error:
        raise SystemExit(
            f"{HOST} gives no read of {package}: {error}. A package that is private, or that does not "
            "exist, answers 403 to a machine that is not signed in to it"
        )
    headers = {"Authorization": f"Bearer {json.loads(body)['token']}", "Accept": MANIFESTS}
    try:
        _, digest = answer(f"https://{HOST}/v2/{package}/manifests/{tag}", headers, "HEAD")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise SystemExit(f"{HOST} does not say whether it has {reference}: {error}")
    except OSError as error:
        raise SystemExit(f"{HOST} does not say whether it has {reference}: {error}")
    if digest is None:
        raise SystemExit(f"{HOST} has {reference} and gives no digest for it")
    return digest
