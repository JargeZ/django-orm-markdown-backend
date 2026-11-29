#!/usr/bin/env bash
# Install the pinned iwe release into .tools/ (idempotent).
#
# The backend talks to iwe through its JSON CLI, so the exact version matters:
# bump IWE_VERSION and the checksums together after re-verifying the behavior
# described in docs/references/git-and-filesystem/iwe-programmatic.md.
set -euo pipefail

IWE_VERSION="0.36.0"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOOLS="${ROOT}/.tools"
DEST="${TOOLS}/iwe-${IWE_VERSION}"
BIN_LINK="${TOOLS}/bin/iwe"

if [[ -x "${DEST}/iwe" ]] && "${DEST}/iwe" --version 2>/dev/null | grep -q "${IWE_VERSION}"; then
  mkdir -p "${TOOLS}/bin"
  ln -sfn "${DEST}/iwe" "${BIN_LINK}"
  exit 0
fi

case "$(uname -s)-$(uname -m)" in
  Linux-aarch64 | Linux-arm64)
    TARGET="aarch64-unknown-linux-musl"
    SHA256="bd8e179c9fd201802b7cc7c277ca986e565efce87e0466a454319401d5de7e8b"
    ;;
  Linux-x86_64)
    TARGET="x86_64-unknown-linux-musl"
    SHA256="e45253100799894e37e7b84a902705933b9bbd6b6566545544b14bc6ed9e90bf"
    ;;
  Darwin-arm64)
    TARGET="aarch64-apple-darwin"
    SHA256="439b27167fcb6e0b2e5fd1d744f568cb28a560dc93ab11eb8d646719dfc1d37f"
    ;;
  Darwin-x86_64)
    TARGET="x86_64-apple-darwin"
    SHA256="d6a05c10b2e82e1b8a6a41c17b5ddf054f968ba6fe11dc8a0db47a7c4fd5f0ed"
    ;;
  *)
    echo "install-iwe: unsupported platform $(uname -s)-$(uname -m);" \
      "install iwe ${IWE_VERSION} manually and set DJANGO_MARKDOWN_IWE" >&2
    exit 1
    ;;
esac

ARCHIVE="iwe-v${IWE_VERSION}-${TARGET}.tar.gz"
URL="https://github.com/iwe-org/iwe/releases/download/iwe-v${IWE_VERSION}/${ARCHIVE}"
TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT

echo "install-iwe: downloading ${URL}"
curl --fail --silent --show-error --location --output "${TMP}/${ARCHIVE}" "${URL}"

if command -v sha256sum >/dev/null 2>&1; then
  ACTUAL="$(sha256sum "${TMP}/${ARCHIVE}" | cut -d' ' -f1)"
else
  ACTUAL="$(shasum -a 256 "${TMP}/${ARCHIVE}" | cut -d' ' -f1)"
fi
if [[ "${ACTUAL}" != "${SHA256}" ]]; then
  echo "install-iwe: checksum mismatch for ${ARCHIVE}: ${ACTUAL} != ${SHA256}" >&2
  exit 1
fi

mkdir -p "${TMP}/x" "${DEST}" "${TOOLS}/bin"
tar -xzf "${TMP}/${ARCHIVE}" -C "${TMP}/x" iwe
install -m 0755 "${TMP}/x/iwe" "${DEST}/iwe"
ln -sfn "${DEST}/iwe" "${BIN_LINK}"
echo "install-iwe: installed $("${DEST}/iwe" --version) to ${BIN_LINK}"
