#!/usr/bin/env bash
# checkout-protocol.sh <SDK bundle> <destination> — check Protocol out at <destination>, at the
# commit the SDK bundle records it was built from. A product that pins no Protocol of its own reads
# Protocol's files there: the SDK its upstream.lock.json names decides which Protocol that is.
set -euo pipefail

[[ $# -eq 2 ]] || { echo "Usage: $0 <SDK bundle directory> <destination>" >&2; exit 2; }
manifest="$1/artifacts.json"
[[ -f "$manifest" ]] || { echo "$manifest does not exist" >&2; exit 2; }
commit="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["protocol"]["commit"])' "$manifest")"
exec bash "$(dirname "$0")/checkout-commit.sh" xynolog/protocol "$commit" "$2"
