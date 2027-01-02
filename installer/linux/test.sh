#!/bin/bash
# Installs, uses, reduces and removes the Linux installer: installer/linux/test.sh <file.run>
set -euo pipefail
cd "$(dirname "$0")/../.."
. installer/components.sh
RUN="$1"
WORK="$(mktemp -d)"
P="$WORK/prefix"

sh "$RUN" --accept-license --components all --prefix "$P" --no-modify-path

for b in $CLI_BINS $SERVER_BINS $DEVTOOLS_BINS $DAEMON_BINS; do
  test -x "$P/bin/$b" || { echo "::error::$b was not installed"; exit 1; }

  out="$(ldd "$(readlink -f "$P/bin/$b")" 2>&1 || true)"
  if echo "$out" | grep -q 'not found'; then
    echo "::error::$b has unresolved libraries"; echo "$out"; exit 1
  fi
done
test -e "$P/lib/libwconr.so" || { echo "::error::libwconr.so not linked into $P/lib"; exit 1; }
out="$(ldd "$P/lib/libwconr.so" 2>&1 || true)"
if echo "$out" | grep -q 'not found'; then
  echo "::error::libwconr.so (via the $P/lib link) has unresolved libraries"; echo "$out"; exit 1
fi
test -n "$(ls -A "$P/include")" || { echo "::error::headers missing"; exit 1; }

for f in $(for b in $CLI_BINS $DEVTOOLS_BINS $DAEMON_BINS; do echo "$P/lib/winconveyor/bin/$b"; done) "$P"/lib/winconveyor/lib/*.so*; do
  [ -f "$f" ] && [ ! -L "$f" ] || continue
  if readelf -d "$f" 2>/dev/null | grep -E 'RPATH|RUNPATH' | grep -Eq '(\[|:)/'; then
    echo "::error::$(basename "$f") has an absolute RPATH/RUNPATH:"
    readelf -d "$f" | grep -E 'RPATH|RUNPATH'; exit 1
  fi
done

python3 installer/check_programs.py "$P/bin"

sh "$RUN" --accept-license --components cli --prefix "$P" --no-modify-path
test ! -e "$P/bin/wcrmirror" || { echo "::error::server survived downgrade"; exit 1; }
test -z "$(ls -A "$P/include")" || { echo "::error::headers survived downgrade"; exit 1; }

sh "$RUN" --uninstall --prefix "$P" <<< "y"
test ! -e "$P/lib/winconveyor"
echo "Linux installer smoke test passed."
