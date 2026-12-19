# Upstream images copied as those in ../floating/Dockerfile are, but whose digest another file
# owns, named above each. ci_registry.py refuses that file's digest when it is not the one here,
# so the new one is added here first. Dependabot does not read this file.

# ocaml/toolchain.json. OCaml and opam: LGPL-2.1 with OCaml's linking exception.
FROM ocaml/opam:debian-13-ocaml-5.5@sha256:5f3c1eddb76096c9bbdf877998ac7255c5d33fb9f7d8d691a288b70ef530ef8b

# cli's internal/launcher/descriptors.go. NATS and Qdrant: Apache-2.0. Neo4j Community: GPL-3.0.
FROM nats:2.15.2-alpine@sha256:823e7f1d6d8ffe3b30dbd73d4a06bbb939acf94929f7fdf224404da7a05bafb5
FROM qdrant/qdrant:v1.19.1@sha256:12364fe851b9f17356fc88189fc06d1b521262e04659ec7345975b00c9246a10
FROM neo4j:5.26.28-community@sha256:ff32db30b2baff97971e441b46bfd9c832c1b62c970398ef579244c06b21d357

# images' scripts/test-janusgraph-live.sh. JanusGraph: Apache-2.0.
FROM janusgraph/janusgraph:1.2.0@sha256:de20eecf766f639ed31c5c3d6c18e0f82669b83d9ec91f477935643eb7ea2b65

# brand's generate.sh. Debian: each package's own, the GPL among them.
FROM debian:bookworm-slim@sha256:734a72b3d6142a71993b4bc580ca01d8ca687f77a2c422d96a961d3376b179bc
