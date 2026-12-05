#!/usr/bin/env bash
set -euo pipefail

# A product builds with the Protocol its SDK commit pins as its protocol
# submodule. That commit is the SDK_REPO checkout's HEAD, or else the one the
# product's upstream.lock.json locks, whose pin is read from GitHub.
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
cd "$ROOT"
if [[ -n "${SDK_ARTIFACTS:-}" ]]; then
  sdk_commit="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["sdk"]["commit"])' "$ROOT/upstream.lock.json")"
  sdk_git="$(mktemp -d)"
  trap 'rm -rf "$sdk_git"' EXIT
  # Named with --git-dir, not found from -C: git with safe.bareRepository=explicit
  # opens no bare repository it has to discover.
  git init -q --bare "$sdk_git"
  git --git-dir="$sdk_git" fetch -q --depth=1 --filter=tree:0 https://github.com/xynolog/sdk.git "$sdk_commit"
  protocol="$(git --git-dir="$sdk_git" ls-tree "$sdk_commit" protocol | awk '{print $3}')"
else
  [[ -n "${SDK_REPO:-}" ]] || {
    echo "Set SDK_REPO to an SDK checkout, or SDK_ARTIFACTS to an artifact bundle." >&2
    exit 2
  }
  [[ -d "$SDK_REPO/scripts" ]] || {
    echo "SDK checkout not found at $SDK_REPO; set SDK_REPO or SDK_ARTIFACTS." >&2
    exit 2
  }
  SDK_REPO="$(cd "$SDK_REPO" && pwd -P)"
  sdk_commit="$(git -C "$SDK_REPO" rev-parse HEAD)"
  protocol="$(git -C "$SDK_REPO" ls-tree HEAD protocol | awk '{print $3}')"
fi

# A product that keeps a protocol submodule pins the SDK's Protocol, and builds
# with that commit checked out as it is.
pinned="$(git -C "$ROOT" ls-tree HEAD protocol | awk '$2 == "commit" {print $3}')"
if [[ -n "$pinned" ]]; then
  [[ "$pinned" == "$protocol" ]] || {
    echo "This repository's protocol submodule pins $pinned; SDK $sdk_commit pins Protocol $protocol." >&2
    exit 2
  }
  [[ "$(git -C "$ROOT/protocol" rev-parse HEAD 2>/dev/null || true)" == "$pinned" ]] || {
    echo "Protocol submodule does not match this repository's pin ($pinned)." >&2
    exit 2
  }
  [[ -z "$(git -C "$ROOT/protocol" status --porcelain --untracked-files=all)" ]] || {
    echo 'Protocol submodule has local changes; pin the intended Protocol revision before building.' >&2
    exit 2
  }
fi

if [[ -n "${SDK_ARTIFACTS:-}" ]]; then
  bundle="$(cd "$SDK_ARTIFACTS" && pwd -P)"
else
  bundle="$(bash "$SDK_REPO/scripts/resolve-artifact-bundle.sh" "$@")"
fi
verify_args=(--sdk-commit "$sdk_commit" --protocol-commit "$protocol")
for language in "$@"; do verify_args+=(--language "$language"); done
python3 "$bundle/tools/verify-artifact-bundle.py" "$bundle" "${verify_args[@]}" >/dev/null
printf '%s\n' "$bundle"
