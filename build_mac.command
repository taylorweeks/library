#!/bin/bash
# Builds "T-Studio.dmg" on this Mac. Everything it downloads stays in the .build folder next to it.
# Run it in Terminal:  type  bash  and a space, drag this file into the window, press Return.
set -euo pipefail
cd "$(dirname "$0")"
trap 'echo; echo "The build stopped before it finished. The lines above say why."' ERR

echo "1/5  Getting the build tools"
UV="$(command -v uv || true)"
if [ -z "$UV" ]; then
  UV="$PWD/.build/uv/uv"
  [ -x "$UV" ] || curl -LsSf https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL="$PWD/.build/uv" sh
fi
export UV_PYTHON_INSTALL_DIR="$PWD/.build/python"
"$UV" venv --quiet --clear --managed-python --python 3.13 .build/venv
"$UV" pip install --quiet --upgrade --python .build/venv/bin/python -r requirements.txt

echo "2/5  Testing the parts"
{ .build/venv/bin/python tests/test_app.py && .build/venv/bin/python tests/test_updater.py; } > .build/tests.txt 2>&1 || { tail -40 .build/tests.txt; false; }

echo "3/5  Building the app (a few minutes)"
.build/venv/bin/pyinstaller --noconfirm --log-level WARN --distpath dist --workpath .build/work App.spec > .build/build.txt 2>&1 || { tail -40 .build/build.txt; false; }

echo "4/5  Testing the finished app"
if [ "$(uname)" != "Darwin" ]; then
  "dist/Studio/Studio" --self-test
  echo "Not a Mac, so there is no .dmg to make."
  exit 0
fi
"dist/Studio.app/Contents/MacOS/Studio" --self-test

echo "5/5  Making the .dmg"
rm -rf .build/dmg "T-Studio.dmg"
mkdir -p .build/dmg
ditto "dist/Studio.app" ".build/dmg/Studio.app"
ln -s /Applications .build/dmg/Applications
made=""
for try in 1 2 3 4 5; do   # macOS is sometimes briefly "busy" here
  if hdiutil create -quiet -volname "T-Studio" -srcfolder .build/dmg -ov -format UDZO "T-Studio.dmg"; then made=yes; break; fi
  sleep 5
done
[ -n "$made" ]

echo
echo "Done. Drag T-Studio into Applications in the window that opens. (A copy you build yourself stays where you put it.)"
[ -n "${CI:-}" ] || open "T-Studio.dmg"
