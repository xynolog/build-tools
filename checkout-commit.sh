#!/usr/bin/env bash
# checkout-commit.sh <repository> <commit> <destination> — check GitHub's <repository> out at
# <destination>, at <commit>, fetching only that commit. A product reads another repository's
# files there, at the commit it pins.
set -euo pipefail

[[ $# -eq 3 ]] || { echo "Usage: $0 <repository, as xynolog/protocol> <commit> <destination>" >&2; exit 2; }
repository="$1"
commit="$2"
checkout="$3"
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || { echo "$repository is named by $commit, not a full commit hash" >&2; exit 1; }

if [[ ! -e "$checkout/.git" ]]; then
  [[ ! -e "$checkout" || -z "$(ls -A "$checkout")" ]] || {
    echo "$checkout holds files and is no git checkout; remove it, and $repository is checked out there" >&2
    exit 1
  }
  mkdir -p "$checkout"
  git -C "$checkout" init --quiet
  git -C "$checkout" remote add origin "https://github.com/$repository.git"
  # Files as committed, on every system: Git for Windows would otherwise rewrite them to CRLF, and a
  # product reads them byte for byte.
  git -C "$checkout" config core.autocrlf false
fi
[[ -z "$(git -C "$checkout" status --porcelain --untracked-files=all)" ]] || {
  echo "$checkout has local changes; a build reads $repository as committed" >&2
  exit 1
}
if [[ "$(git -C "$checkout" rev-parse --quiet --verify HEAD || true)" != "$commit" ]]; then
  git -C "$checkout" fetch --quiet --depth=1 origin "$commit"
  git -C "$checkout" checkout --quiet --detach "$commit"
fi
echo "$repository $commit at $checkout" >&2
