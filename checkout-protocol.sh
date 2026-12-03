#!/usr/bin/env bash
# checkout-protocol.sh <SDK bundle> <destination> — check Protocol out at <destination>, at the
# commit the SDK bundle records it was built from. A product that pins no Protocol of its own reads
# Protocol's files there: the SDK its upstream.lock.json names decides which Protocol that is.
set -euo pipefail

[[ $# -eq 2 ]] || { echo "Usage: $0 <SDK bundle directory> <destination>" >&2; exit 2; }
manifest="$1/artifacts.json"
checkout="$2"
[[ -f "$manifest" ]] || { echo "$manifest does not exist" >&2; exit 2; }
commit="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["protocol"]["commit"])' "$manifest")"
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || { echo "$manifest names Protocol by $commit, not a full commit hash" >&2; exit 1; }

if [[ ! -e "$checkout/.git" ]]; then
  [[ ! -e "$checkout" || -z "$(ls -A "$checkout")" ]] || {
    echo "$checkout holds files and is no git checkout; remove it, and Protocol is checked out there" >&2
    exit 1
  }
  mkdir -p "$checkout"
  git -C "$checkout" init --quiet
  git -C "$checkout" remote add origin https://github.com/xynolog/protocol.git
fi
[[ -z "$(git -C "$checkout" status --porcelain --untracked-files=all)" ]] || {
  echo "$checkout has local changes; a build reads Protocol as committed" >&2
  exit 1
}
if [[ "$(git -C "$checkout" rev-parse --quiet --verify HEAD || true)" != "$commit" ]]; then
  git -C "$checkout" fetch --quiet --depth=1 origin "$commit"
  git -C "$checkout" checkout --quiet --detach "$commit"
fi
echo "Protocol $commit at $checkout" >&2
