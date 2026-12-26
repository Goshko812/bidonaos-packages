#!/bin/sh
# Show BidonaOS live-install build progress from the mounted target and log.
set -eu
TARGET=${1:-/mnt}
LOG=${BIDONA_INSTALL_LOG:-/tmp/bidona-installer.log}

installed=$(find "$TARGET/var/db/bidonov/installed" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')
left=$((625 - installed))
[ "$left" -ge 0 ] || left=0
echo "Installed packages in target: $installed / ~625 for full Plasma"
echo "Approx packages still to install: $left"

if [ -r "$LOG" ]; then
    top=$(grep -aE 'Building package [0-9]+/[0-9]+:' "$LOG" | tail -n 1 || true)
    if [ -n "$top" ]; then
        echo "Top-level package progress: $top"
    fi
    echo "Latest build activity:"
    tail -n 12 "$LOG" | grep -aE '^-> |Building package|Starting build|failed|ERROR' | tail -n 8 || true
fi
