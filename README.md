# build-tools

The build scripts the xynolog repositories share. Each repository pins this one
as a git submodule at `build-tools/`, and runs the scripts from there. A
repository takes a fix by moving its pin.

| Script | What it does | How a repository uses it |
|---|---|---|
| `container-runtime.sh` | Picks a container engine that answers (Apple `container`, Docker, Podman, or `CONTAINER_RUNTIME`), without starting one or pulling an image | `source "$ROOT/build-tools/container-runtime.sh"`, then `detect_container_runtime` |
| `make-help.awk` | `make help`: the Makefile's `##` lines, aligned and wrapped | `awk [-v list="$(LIST)"] -f build-tools/make-help.awk Makefile Makefile` |
| `test_make_help.py` | Checks that `make help` lists every public target and nothing else | `python3 build-tools/test_make_help.py --root . [--list '<placeholder>=VARIABLE']` |
| `prepare-sdk-artifacts.sh` | Prints the SDK artifact bundle a product builds from: `SDK_ARTIFACTS` verified against the SDK commit `upstream.lock.json` locks, or one resolved from the `SDK_REPO` checkout and verified against its commit, each with the Protocol that SDK commit pins (read from GitHub for a locked one). A product that keeps a `protocol` submodule must pin that Protocol and have it checked out clean | `bash build-tools/prepare-sdk-artifacts.sh <language>...` |
| `checkout-commit.sh` | Checks a GitHub repository out at a destination, at a commit, fetching only that commit, and making the destination where it does not exist, its files as committed whatever git's line-ending settings (Git for Windows would rewrite them to CRLF). Refuses a commit that is no full hash, a checkout with local changes, untracked files among them, and a destination that holds files and is no checkout. For a product that reads another repository's files at the commit it pins | `bash build-tools/checkout-commit.sh <repository> <commit> <destination>`, the repository named as `xynolog/images` |
| `checkout-protocol.sh` | Checks Protocol out at a destination with `checkout-commit.sh`, at the commit the SDK bundle's `artifacts.json` records it was built from. For a product that pins no Protocol of its own | `bash build-tools/checkout-protocol.sh <bundle directory> <destination>`, the destination `protocol/`, `.local/protocol` or `.build/protocol` |
| `check-locked-sdk.py` | Refuses an `upstream.lock.json` that locks both the cli and the SDK, where the SDK commit is not the one the locked cli's own `upstream.lock.json` names (read from GitHub): the cli is the product's sidecar, built against the product's SDK bundle | `python3 build-tools/check-locked-sdk.py --root .` |
| `prepare-sdk-package.py` | Points a `package.json` at the npm tarballs of a verified SDK artifact bundle, each a `file:` dependency by a path relative to the `package.json` | `python3 build-tools/prepare-sdk-package.py <bundle directory> <package.json>` |
| `advisories.py` | Fails on any published advisory for a dependency in a tracked lockfile (or one CI resolved), or in a tracked dune package lock (asked of OSV's API, as osv-scanner cannot match opam), that `advisories.toml` does not ignore with a reason, and on an ignore that matched nothing | `python3 build-tools/advisories.py --root . [--lockfile PATH]`, with osv-scanner on PATH |
| `install-osv-scanner.sh` | Installs the osv-scanner release `advisories.py` runs, checked against its recorded SHA-256 | `bash build-tools/install-osv-scanner.sh <directory>` |
| `ocaml/toolchain.json` | The OCaml toolchain's pins: the compiler, dune, ocamlformat, the opam repository, dune's overlay and xynolog's (xynolog/opam-overlay), and the image they are built on. Nothing else states them | Read by the three scripts below |
| `ocaml/check-toolchain.py` | Holds each dune project it is given to those pins, and names every one that disagrees | `python3 build-tools/ocaml/check-toolchain.py <project>...`, or `--base-image` for the pinned image |
| `ocaml/opam-overlay.py` | Derives xynolog/opam-overlay: for each package version whose archive is off GitHub, the opam file the pinned repositories give with only its url's src rewritten to an asset of the overlay's `archives` release, named by its checksum, and the overlay's `NOTICE.md`. Holds each dune project to listing the pinned overlay first with every locked source on GitHub, and the pinned overlay to its derivation. dune reads no mirrors, so this is how a lock fetches only from GitHub | `python3 build-tools/ocaml/opam-overlay.py projects <project>...`, `sources <lock directory>...`, `check`, or `add <overlay checkout> <name.version>...` |
| `ocaml/toolchain-image.sh` | Checks the projects with both scripts above, then tags the toolchain's image (`ocaml/Dockerfile`) `xynolog-ocaml-toolchain`. It builds the image from the pinned base only when none has the tag that the Dockerfile and the pins digest to, so an image a CI job loaded from its cache is used as it is | `bash build-tools/ocaml/toolchain-image.sh <project>...`, or `--tag` for that tag |

Only what at least two repositories run belongs here. `tests/` holds the
scripts' own tests; CI runs them, `tests/live_osv_scanner.py` against the real
scanner, `tests/live_sdk_protocol.py` against GitHub's xynolog/sdk, `tests/live_checkout_protocol.py` against GitHub's xynolog/protocol, and `test_make_help.py` against the consumer Makefile in
`tests/consumer/`.
