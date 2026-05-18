#!/bin/bash
# Build a local macOS Tauri release for Sub Rosa.
#
# Outputs:
#   src-tauri/target/release/bundle/macos/Sub Rosa.app
#   src-tauri/target/release/bundle/dmg/*.dmg

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ "$(uname -sm)" != "Darwin arm64" ]; then
    echo "FAIL unsupported build host: $(uname -sm) (need Darwin arm64)"
    exit 1
fi

command -v cargo >/dev/null 2>&1 || { echo "FAIL cargo is required"; exit 1; }
command -v npm >/dev/null 2>&1 || { echo "FAIL npm is required"; exit 1; }
command -v uv >/dev/null 2>&1 || { echo "FAIL uv is required"; exit 1; }

echo "== Running Python tests"
uv run pytest

echo "== Installing Tauri JavaScript tooling"
if [ -f package-lock.json ]; then
    npm ci
else
    npm install
fi

echo "== Building Tauri macOS app and DMG"
npm run desktop:build

echo ""
echo "== Release artifacts"
find src-tauri/target/release/bundle -maxdepth 3 \( -name "*.app" -o -name "*.dmg" \) -print
