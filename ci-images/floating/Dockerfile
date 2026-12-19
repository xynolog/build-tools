# Upstream images copied to ghcr.io/xynolog/ci-build-tools, for CI to pull from there: each one's
# tag, its digest, and the licence it is passed on under. copy-ci-images.py copies them, and
# ci_registry.py names the copies.
#
# No other file states these digests. Dependabot reads this one, as a Dockerfile, and proposes a
# tag's new digest. A new version is added here by hand, before the repository that moves to it.

# Node: MIT.
FROM node:26-bookworm@sha256:7c3962174e5880a36b74e44dccae51732f84818f4223577994084ffbcb2dc9da
FROM node:26-trixie-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e
FROM node:26-alpine@sha256:5f34ae846dc28d3666d2929d94301a3cf79ca946c36f467525ee869dfb171e33
FROM node:24.15.0-bookworm@sha256:f22d6a1f082c02f292e86929b5b0442ac2e5eaf438a5dea9b1566601c3e05940

# Python: PSF-2.0.
FROM python:3.12-bookworm@sha256:bbd44eaa651f18cc0807e7bc5f758bbfc87470bf3e27dd6e471022a9b325dd9d
FROM python:3.12-slim-trixie@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc

# Rust: MIT or Apache-2.0.
FROM rust:1.100.1-bookworm@sha256:06c6f058ead65e977c85a8efe6896e543d0785db44c185831733b58ec74084cd
FROM rust:1.100.0-bookworm@sha256:75d26c23c24cc6ea1cdabf0714a6bff8fd7bf3248716043fd7ae86dac7f41b94
FROM rust:1.100.0-alpine@sha256:8d0e82abfdf9a38071e07cabc5afba4ddbe077631a80e4e742a760c38beadc33
FROM rust:1.89-bookworm@sha256:948f9b08a66e7fe01b03a98ef1c7568292e07ec2e4fe90d88c07bb14563c84ff

# Go: BSD-3-Clause.
FROM golang:1.27.5-bookworm@sha256:d545147393d9f53226bb60624f0f53a6173493c9d3eb456ec800e15b9152036e
FROM golang:1.27.0-bookworm@sha256:ded31c68586d2e49e760acc2e65a884b23d032e9bbbed0ae0c55abd3fcaf4452

# .NET: MIT, in its distributions for Linux.
FROM mcr.microsoft.com/dotnet/sdk:11.0.100-rc.3@sha256:59d092a889fbad09c1a0b0c5dd072c6315125b0294a5cddfa48ec892f63b2ab3
FROM mcr.microsoft.com/dotnet/sdk:10.0@sha256:75e4e163eab3277548a21815b44d3ac4aef3ecfd86150ab7543ba9074555dc2e

# Temurin: GPL-2.0 with the Classpath exception. Its tags that name no Ubuntu release hold
# Windows images too, which are under Microsoft's own terms.
FROM eclipse-temurin:25-jdk-resolute@sha256:0b7981c0306dc94e3ecb33daa687a2c0f6f9b8f47b099c0b5f808e2cd84ebbd2
FROM eclipse-temurin:25-jre-resolute@sha256:1e7c7628a7039379d9c207e91f9532e13cfae43482c2f5c82b6efc901a0d853f

# Maven: Apache-2.0, on Temurin.
FROM maven:3.9-eclipse-temurin-25@sha256:93b8a14ea2f412782e4e842651273b4d903e35cc496284f178fbbe2d67d00976

# Swift: Apache-2.0.
FROM swift:6.4.2@sha256:0384f00cf80f81064a907c249a0ad56a1648906f65075a95b1827e88de666e21
FROM swift:6.4.2-slim@sha256:53cb05862760a5270ec5cb86b8998d819b5fbe8b72ea35811f1f790a1542b51c
FROM swift:6.2-bookworm@sha256:0603d1a95f4db2d00948101ff9c65e13aababb40ffe2024553683695185d11db

# GHC: BSD-3-Clause.
FROM haskell:9.10.3@sha256:365e1baa8ddcde41b5187c3b9b4254c876fe397330b494b71cec48922ce99310
FROM haskell:9.12.4@sha256:163f0f5d06a062fcaa73ead99181d76405c6a8a0de93e3c8a3057621c7f4bc5c

# Debian and Alpine: each package's own, the GPL among them.
FROM debian:trixie-slim@sha256:353279db7fe205451ab3aaf24621c31ce51c344b72fc8a1e9e8003dc03833747
FROM alpine:3.25@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e

# uv: MIT or Apache-2.0.
FROM ghcr.io/astral-sh/uv:0.13.17@sha256:8378047194bd6f361220fb1a9af9cebb3f348ae967f2c7d5997d47fc3dd64fe9

# Typst: Apache-2.0.
FROM ghcr.io/typst/typst:0.15.1@sha256:032e292249bcd378480cc7c142cfa324b63ef8aadeb88d7e7230320c4c9c422f

# BuildKit, which docker/setup-buildx-action starts: Apache-2.0.
FROM moby/buildkit:buildx-stable-1@sha256:806a47f64ca083ba5729962932a9a5221cce2caf09948e20e671161835091f0c
