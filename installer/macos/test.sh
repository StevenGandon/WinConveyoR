#!/bin/bash
# Installs for the whole computer, uses and removes the macOS installer. For a test machine:
# installer/macos/test.sh <file.pkg>
set -euo pipefail
cd "$(dirname "$0")/../.."
. installer/components.sh
PKG="$1"
CHOICES="$(mktemp)"

cat > "$CHOICES" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><array>
  <dict><key>choiceIdentifier</key><string>server</string>
        <key>choiceAttribute</key><string>selected</string>
        <key>attributeSetting</key><integer>1</integer></dict>
  <dict><key>choiceIdentifier</key><string>devtools</string>
        <key>choiceAttribute</key><string>selected</string>
        <key>attributeSetting</key><integer>1</integer></dict>
  <dict><key>choiceIdentifier</key><string>daemon</string>
        <key>choiceAttribute</key><string>selected</string>
        <key>attributeSetting</key><integer>1</integer></dict>
</array></plist>
EOF
sudo installer -pkg "$PKG" -target / -applyChoiceChangesXML "$CHOICES" -verbose

for b in $CLI_BINS $SERVER_BINS $DEVTOOLS_BINS $DAEMON_BINS; do
  test -x "/usr/local/bin/$b" || { echo "::error::/usr/local/bin/$b missing"; exit 1; }
done
test -e /usr/local/lib/libwconr.dylib || { echo "::error::libwconr.dylib not linked into /usr/local/lib"; exit 1; }
test -n "$(ls -A /usr/local/winconveyor/include)" || { echo "::error::headers missing"; exit 1; }
for e in /usr/local/winconveyor/include/*; do
  test -e "/usr/local/include/$(basename "$e")" || { echo "::error::header link missing: $e"; exit 1; }
done

for f in /usr/local/winconveyor/bin/* /usr/local/winconveyor/lib/*.dylib; do
  file "$f" | grep -q Mach-O || continue
  while read -r dep; do
    case "$dep" in
      /usr/lib/*|/System/*) ;;
      /usr/local/winconveyor/lib/*)
        test -e "$dep" || { echo "::error::$f depends on missing $dep"; exit 1; } ;;
      *)
        echo "::error::$f depends on '$dep', which is outside the install tree"
        otool -L "$f"; exit 1 ;;
    esac
  done < <(otool -L "$f" | tail -n +2 | awk '{print $1}')
done

python3 installer/check_programs.py /usr/local/bin

sudo /usr/local/winconveyor/uninstall.sh --yes
test ! -e /usr/local/winconveyor
test ! -e /usr/local/bin/wcr
echo "macOS installer smoke test passed."
