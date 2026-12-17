#!/usr/bin/env bash
# Set up the pinned Lean, Mathlib and REPL used by the prover. Linux, needs several GB of disk.
# Usage: scripts/setup_lean.sh [target dir, default backend/lean]
#
# DeepSeek's Mathlib fork is official commit d1d1e4b with only lakefile.lean and lake-manifest.json
# changed, to add the REPL. Those files are part of Mathlib's cache key, so we use the official
# commit (whose prebuilt cache can match) and build the REPL fork separately.
set -euo pipefail

TOOLCHAIN=leanprover/lean4:v4.9.0-rc1
MATHLIB_COMMIT=d1d1e4b72c6e009edd97cabe1d661b021fe8eeae
REPL_COMMIT=3334a97b268ecc67beb36a75787f7e831208a724

backend="$(cd "$(dirname "$0")/.." && pwd)"
target="${1:-$backend/lean}"
mkdir -p "$target"
target="$(cd "$target" && pwd)"
export PATH="$HOME/.elan/bin:$PATH"

if ! command -v elan >/dev/null; then
  curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh | sh -s -- -y --default-toolchain none
fi
elan toolchain list | grep -q 'v4.9.0-rc1' || elan toolchain install "$TOOLCHAIN"

checkout() { # directory, url, commit
  [ -d "$1/.git" ] || git init -q "$1"
  git -C "$1" fetch -q --depth 1 "$2" "$3"
  git -C "$1" checkout -q "$3"
}

checkout "$target/repl" https://github.com/xinhjBrant/repl.git "$REPL_COMMIT"
(cd "$target/repl" && lake build repl)

checkout "$target/mathlib4" https://github.com/leanprover-community/mathlib4.git "$MATHLIB_COMMIT"
cd "$target/mathlib4"
lake exe cache get || true
if [ ! -f .lake/build/lib/Mathlib.olean ]; then
  cat >&2 <<MSG
Mathlib's prebuilt cache is not available for this commit, so it must be compiled from source.
That is slow: run it on a machine with many CPU cores, then copy the folder over:
  cd $target/mathlib4 && lake build
MSG
  exit 1
fi
echo "Lean is ready in $target"
if [ "$target" != "$backend/lean" ]; then echo "Run: export TINYPROOF_LEAN_DIR=$target"; fi
