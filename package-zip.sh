#!/usr/bin/env bash
# Builds DummyMixer-installable.zip, for Decky Loader > Developer > Install Plugin from ZIP File
set -euo pipefail
cd "$(dirname "$0")"
pnpm install --frozen-lockfile
pnpm run typecheck
pnpm run build
rm -rf out DummyMixer-installable.zip
mkdir -p out/DummyMixer/dist out/DummyMixer/py_modules
cp plugin.json package.json main.py LICENSE README.md out/DummyMixer/
cp dist/index.js out/DummyMixer/dist/
cp py_modules/*.py out/DummyMixer/py_modules/
python3 -c 'import shutil; shutil.make_archive("DummyMixer-installable", "zip", "out", "DummyMixer")'
rm -rf out
echo "Created DummyMixer-installable.zip"
