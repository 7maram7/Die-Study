#!/bin/bash
# Builds the self-contained "Die Study.app" (Python, libraries and models inside), zips it to
# build/Die Study (Mac).zip, checks it, then installs it as /Applications/Die Study.app (the only copy kept,
# so Spotlight shows one Die Study). Die Study must be closed while it installs.
set -e
cd "$(dirname "$0")/.."; R="$PWD"
.venv/bin/pip install -q pyinstaller
.venv/bin/python build/licences.py
rm -rf build/work build/dist
.venv/bin/pyinstaller --noconfirm --windowed --name "Die Study" \
  --icon "$R/build/app.icns" \
  --osx-bundle-identifier org.armnumres.diestudy \
  --add-data "$R/diestudy/icon.png:diestudy" --add-data "$R/diestudy/licences:diestudy/licences" --add-data "$R/docs:diestudy/docs" --exclude-module hdbscan --exclude-module sqlite3 --exclude-module pandas --exclude-module openpyxl --add-data "$R/diestudy/xfeat/xfeat.pt:diestudy/xfeat" --add-data "$R/diestudy/models/loftr_outdoor.ckpt:diestudy/models" --collect-submodules kornia --collect-all kornia_rs \
  --hidden-import sklearn.metrics --collect-all sknetwork --paths "$R" --collect-submodules diestudy \
  --workpath build/work --distpath build/dist --specpath build/work "$R/build/launch.py"
# version, and the oldest macOS it runs on: the newest one that any part of it was built for (a Mac that is too old then says so)
P="build/dist/Die Study.app/Contents/Info.plist"; V=$(.venv/bin/python -c "import diestudy;print(diestudy.__version__)")
MIN=$(find "build/dist/Die Study.app/Contents/Frameworks" -type f \( -name '*.dylib' -o -name '*.so' -o -name Python \) -exec otool -l {} + 2>/dev/null | awk '$1=="minos"{print $2}' | sort -V | tail -1)
plutil -replace CFBundleShortVersionString -string "$V" "$P"; plutil -replace CFBundleVersion -string "$V" "$P"; plutil -replace LSMinimumSystemVersion -string "$MIN" "$P"
plutil -replace NSHumanReadableCopyright -string "© 2026 Aram Manasaryan. Published by ANRO, Armenian Numismatic Research Organization." "$P"
D="build/dist/Die Study.app/Contents/Resources/diestudy/docs/index.html"; sed -i '' "s/@MACOS@/${MIN%.0}/g" "$D"; if grep -q "@MACOS@" "$D"; then echo "instructions not filled in"; exit 1; fi
codesign --force --sign - "build/dist/Die Study.app"; echo "version $V, needs macOS $MIN or later"
# quick check that the built app starts and loads its models (no window)
T=$(mktemp -d); DIESTUDY_SELFTEST="$R/examples/Example coins" DIESTUDY_SELFTEST_OUT="$T" "build/dist/Die Study.app/Contents/MacOS/Die Study" | grep -q LOFTR_OK || { echo SELFTEST_FAILED; exit 1; }
rm -rf "$T"
(cd build/dist && ditto -c -k --sequesterRsrc --keepParent "Die Study.app" "../Die Study (Mac).zip")
if ps -axo comm= | grep -q "Die Study.app/Contents/MacOS/Die Study$"; then echo "Die Study is open: close it and run again to install"; exit 1; fi
rm -rf "/Applications/Die Study.app"
ditto "build/dist/Die Study.app" "/Applications/Die Study.app"
rm -rf build/work build/dist
echo BUILD_OK
