#!/bin/sh
# Show BidonaOS live-install build progress from the mounted target and log.
set -eu
TARGET=${1:-/mnt}
LOG=${BIDONA_INSTALL_LOG:-/tmp/bidona-installer.log}

installed=$(ls "$TARGET/var/db/bidonov/installed" 2>/dev/null | wc -l | tr -d ' ')
echo "Installed packages in target: $installed / ~625 for full Plasma"
echo "Approx packages still to install: $((625 - installed > 0 ? 625 - installed : 0))"

if [ -r "$LOG" ]; then
    top=$(grep -aE 'Building package [0-9]+/[0-9]+:' "$LOG" | tail -n 1 || true)
    if [ -n "$top" ]; then
        echo "Top-level package progress: $top"
    fi
    echo "Latest build activity:"
    tail -n 12 "$LOG" | grep -aE '^-> |Building package|Starting build|failed|ERROR' | tail -n 8 || true
fi
