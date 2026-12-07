#!/usr/bin/env bash
# checkout-protocol.sh <SDK bundle> <destination> — check Protocol out at <destination>, at the
# commit the SDK bundle records it was built from, and lay over it the bundle's printed tree: the
# files Protocol's printer writes of its definitions. A product that pins no Protocol of its own
# reads Protocol's files there: the SDK its upstream.lock.json names decides which Protocol that is.
set -euo pipefail

[[ $# -eq 2 ]] || { echo "Usage: $0 <SDK bundle directory> <destination>" >&2; exit 2; }
bundle="$1"
destination="$2"
manifest="$bundle/artifacts.json"
[[ -f "$manifest" ]] || { echo "$manifest does not exist" >&2; exit 2; }

# The tree is checked before the checkout moves, so a refused bundle leaves the destination as it was.
recorded="$(python3 - "$manifest" <<'PY'
import hashlib
import json
import sys
import tarfile
from pathlib import Path

manifest = Path(sys.argv[1])
protocol = json.loads(manifest.read_text())["protocol"]
if "tree" not in protocol:
    sys.exit(f"{manifest} records no printed Protocol tree; lock an SDK whose bundles carry one")
tree = protocol["tree"]
archive = manifest.parent / tree["path"]
if not archive.is_file():
    sys.exit(f"{archive}, the printed Protocol tree {manifest} records, does not exist")
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
if digest != tree["sha256"]:
    sys.exit(f"{archive} is not the printed Protocol tree {manifest} records: its sha256 is {digest}, and the manifest's {tree['sha256']}")
with tarfile.open(archive, "r:") as members:
    files = len(members.getmembers())
if files != tree["files"]:
    sys.exit(f"{archive} holds {files} files, and {manifest} counts {tree['files']}")
print(protocol["commit"], tree["path"], sep="\t")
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
