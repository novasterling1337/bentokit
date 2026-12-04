#!/usr/bin/env bash
# compile.sh [name ...]: compiles the native macOS Swift binaries (bin/<name>) from src/<name>.swift using swiftc -O.
# Without arguments, builds every src/*.swift tool (compose, glassword, backdrop, glyph, symbol, squircle).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if ! command -v swiftc >/dev/null 2>&1; then
  echo "compile.sh: swiftc not found. Install Xcode Command Line Tools: xcode-select --install" >&2
  exit 127
fi

if [ $# -gt 0 ]; then
  NAMES=("$@")
else
  NAMES=()
  for f in "$ROOT"/src/*.swift; do
    NAMES+=("$(basename "$f" .swift)")
  done
fi

for n in "${NAMES[@]}"; do
  [ -f "$ROOT/src/$n.swift" ] || { echo "compile.sh: missing src/$n.swift" >&2; exit 64; }
done

mkdir -p "$ROOT/bin"
cd "$ROOT"
for n in "${NAMES[@]}"; do
  echo "compile.sh: swiftc -O src/$n.swift -> bin/$n"
  swiftc -O "src/$n.swift" -o "bin/.$n.new"
  mv -f "bin/.$n.new" "bin/$n"
done
echo "compile.sh: ready (${#NAMES[@]} tool(s) in $ROOT/bin)"
