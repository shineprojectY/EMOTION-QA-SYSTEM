#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if (( $# < 1 )); then
  printf 'Usage: bash tools/ocr_pdfs.sh corpus/FILE.pdf [...]\n' >&2
  exit 2
fi
mkdir -p volumes/ocr
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
swiftc -module-cache-path "$scratch/cache" tools/ocr_pdf.swift -o "$scratch/ocr-pdf"
for path in "$@"; do
  hash=$(shasum -a 256 < "$path")
  hash=${hash%% *}
  output="volumes/ocr/${hash}.json"
  if [[ ! -s "$output" ]]; then
    "$scratch/ocr-pdf" "$path" "$output"
  fi
  printf '%s → %s\n' "$path" "$output"
done
