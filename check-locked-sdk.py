#!/usr/bin/env python3
"""Refuse an upstream.lock.json whose SDK is not the one its cli builds with.

    python3 build-tools/check-locked-sdk.py --root .

A product that locks both the cli and the SDK runs the cli as its sidecar, built
against the Go module in the product's own SDK bundle. So the SDK commit it
locks is the one the locked cli's own upstream.lock.json names, read from that
cli commit on GitHub.
"""

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

SCHEMA = "xynolog-upstream-lock/v1"


def locked_commit(lock: dict, upstream: str, where: str) -> str:
    commit = lock[upstream]["commit"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise SystemExit(f"{where} names the {upstream} by {commit!r}, not a full commit hash")
    return commit


def held_to_schema(lock: dict, where: str) -> dict:
    if lock["schema"] != SCHEMA:
        raise SystemExit(f"{where}: schema {lock['schema']!r} is not {SCHEMA}")
    return lock


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, required=True, help="the repository whose upstream.lock.json is checked")
    lock_path = parser.parse_args(argv).root / "upstream.lock.json"
    lock = held_to_schema(json.loads(lock_path.read_text()), str(lock_path))
    sdk = locked_commit(lock, "sdk", str(lock_path))
    cli = locked_commit(lock, "cli", str(lock_path))
    url = f"https://raw.githubusercontent.com/xynolog/cli/{cli}/upstream.lock.json"
    with urllib.request.urlopen(url) as response:
        cli_lock = held_to_schema(json.load(response), url)
    cli_sdk = locked_commit(cli_lock, "sdk", url)
    if sdk != cli_sdk:
        raise SystemExit(
            f"{lock_path} locks the sdk at {sdk}; the cli it locks, {cli}, builds with the sdk at {cli_sdk}"
        )
    print(f"sdk {sdk} is the one cli {cli} builds with")


if __name__ == "__main__":
    main(sys.argv[1:])
