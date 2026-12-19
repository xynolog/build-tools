#!/usr/bin/env bash
# toolchain-image.sh PROJECT...: hold each dune project to the OCaml
# toolchain's pins (check-toolchain.py) and to building through the pinned
# opam overlay with every locked source on GitHub (opam-overlay.py), then tag
# the toolchain's image xynolog-ocaml-toolchain. ci-images.json declares the
# image, and ci-images.py makes sure the engine has it: built once for each
# change of the Dockerfile, the pins and the base, and pulled after. Its apt
# packages are those of the build that made it, until one of those changes.
#
# toolchain-image.sh --tag prints the image's reference.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd -P)"
TOOLS="$(dirname "$HERE")"

if [[ "$*" == --tag ]]; then
  exec python3 "$TOOLS/ci-images.py" --root "$TOOLS" tag ocaml-toolchain
fi
if (($# == 0)) || [[ " $* " == *' --tag '* ]]; then
  echo 'Usage: toolchain-image.sh PROJECT... | --tag' >&2
  exit 2
fi

source "$TOOLS/container-runtime.sh"
python3 "$HERE/check-toolchain.py" "$@"
python3 "$HERE/opam-overlay.py" projects "$@"
IMAGE="$(python3 "$TOOLS/ci-images.py" --root "$TOOLS" built ocaml-toolchain)"
RUNTIME="$(detect_container_runtime)"
"$RUNTIME" image tag "$IMAGE" xynolog-ocaml-toolchain
