#!/usr/bin/env bash
# checkout-protocol.sh <SDK bundle> <destination> — check Protocol out at <destination>, at the
# commit the SDK bundle records it was built from, and lay over it the bundle's printed tree: the
# files Protocol's printer writes of its definitions. A product that pins no Protocol of its own
# reads Protocol's files there: the SDK its upstream.lock.json names decides which Protocol that is.
#
# The bundle is one the SDK's verify-artifact-bundle.py has passed, as prepare-sdk-artifacts.sh
# prints and sdk's upstream.yml hands over as sdk-artifacts. That verifier checks the tree's digest,
# file count and members; this script checks none of them.
set -euo pipefail

[[ $# -eq 2 ]] || { echo "Usage: $0 <SDK bundle directory> <destination>" >&2; exit 2; }
bundle="$1"
destination="$2"
manifest="$bundle/artifacts.json"
[[ -f "$manifest" ]] || { echo "$manifest does not exist" >&2; exit 2; }

# Before the checkout moves, so a bundle with no tree leaves the destination as it was.
recorded="$(python3 - "$manifest" <<'PY'
import json
import sys

manifest = sys.argv[1]
with open(manifest) as stream:
    protocol = json.load(stream)["protocol"]
if "tree" not in protocol:
    sys.exit(f"{manifest} records no printed Protocol tree; lock an SDK whose bundles carry one")
print(protocol["commit"], protocol["tree"]["path"], sep="\t")
PY
)"
IFS=$'\t' read -r commit tree <<< "$recorded"

bash "$(dirname "$0")/checkout-commit.sh" xynolog/protocol "$commit" "$destination"
# Not yet: once Protocol commits none of the printed files, git ignores them in the checkout, and a
# tree laid at an earlier commit would stay. Then the ignored files under specs, conformance/sdk and
# conformance/worker are cleared here first (git clean -fdXq).
# -m: each file takes the time it is laid, not the archive's, which is 0 for every member. The
# archive comes on stdin: GNU tar takes a path with a colon before its first slash, as Windows'
# D:\a\_temp, for a remote host's.
tar -C "$destination" -xmf - < "$bundle/$tree"
