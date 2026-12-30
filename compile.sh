#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
source ./compile_linux.cfg

: "${MOD_NAME:?MOD_NAME is required}"
: "${BL_SDK_DIR:?BL_SDK_DIR is required}"

if [[ ! -f "$MOD_NAME/__init__.py" || ! -f "$MOD_NAME/pyproject.toml" ]]; then
    printf 'Error: invalid mod directory: %s\n' "$MOD_NAME" >&2
    exit 1
fi

if [[ ! -d "$BL_SDK_DIR" ]]; then
    printf 'Error: SDK directory not found: %s\n' "$BL_SDK_DIR" >&2
    exit 1
fi

if ! command -v zip >/dev/null 2>&1; then
    printf 'Error: zip command not found.\n' >&2
    exit 1
fi

# Remove Ruff caches so they are not packaged with the mod.
find "$MOD_NAME" -type d -name .ruff_cache -prune -exec rm -rf -- {} +

# Build in a temporary directory on the destination filesystem.
tmp_dir="$(mktemp -d -- "$BL_SDK_DIR/.build.XXXXXXXX")"
trap 'rm -rf -- "$tmp_dir"' EXIT

zip -qr "$tmp_dir/$MOD_NAME.zip" "$MOD_NAME" -x '*/__pycache__/*' '*.pyc' '*.pyo'
mv -f -- "$tmp_dir/$MOD_NAME.zip" "$BL_SDK_DIR/$MOD_NAME.sdkmod"

printf 'Installed: %s\n' "$BL_SDK_DIR/$MOD_NAME.sdkmod"
