#!/usr/bin/env bash
# Loads the sources of versions.txt and the parts of Python that build.sh needs into $WORK.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
PYTHON=3.13.16-0
mkdir -p "$WORK"/{dl,src,tools}; cd "$WORK"
[ -d tools/py313 ] || py -3.13 -m venv tools/py313
tools/py313/Scripts/python -m pip -q install cmake ninja nanobind
grep -v '^#' "$HERE/versions.txt" | while read -r name version url; do
  [ "$url" = pypi ] && url=https://files.pythonhosted.org/packages/source/${name:0:1}/$name/$name-$version.tar.gz
  [ -f "dl/$name-$version.tgz" ] || curl -sfL -o "dl/$name-$version.tgz" "$url"
  rm -rf "src/$name"; mkdir -p "src/$name"; tar xzf "dl/$name-$version.tgz" -C "src/$name" --strip-components=1
done
for abi in arm64-v8a x86_64; do
  [ -f "dl/py-$abi.zip" ] || curl -sfL -o "dl/py-$abi.zip" "https://repo1.maven.org/maven2/com/chaquo/python/target/$PYTHON/target-$PYTHON-$abi.zip"
  mkdir -p "src/py-$abi"; unzip -qo "dl/py-$abi.zip" -d "src/py-$abi"
done
