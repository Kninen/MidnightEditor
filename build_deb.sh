#!/bin/bash
# Build a .deb package for Midnight Editor (Linux Mint / Ubuntu / Debian).
# Run from the project root: ./build_deb.sh
# Requires: dpkg-dev, debhelper (apt install dpkg-dev debhelper)

set -e
cd "$(dirname "$0")"

# Ensure debian/rules is executable
chmod +x debian/rules 2>/dev/null || true

# Build the package (creates ../midnight-editor_1.0-1_*.deb)
dpkg-buildpackage -us -uc -b

echo
echo "Done. Package: ../midnight-editor_1.0-1_all.deb"
echo "Install with: sudo dpkg -i ../midnight-editor_1.0-1_all.deb"
echo "Fix deps if needed: sudo apt install -f"
