#!/bin/sh
# Prints how to install the nightly job. It changes nothing on this Mac.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
pipeline="$(dirname "$here")"
uv="$(command -v uv || echo /opt/homebrew/bin/uv)"
target="$HOME/Library/LaunchAgents/com.umamap.nightly.plist"
cat <<EOF
Nightly run at 03:30 (or when the Mac next wakes). Nothing has been installed yet.

1. Create the job file:
   sed -e 's|@UV@|$uv|g' -e 's|@PIPELINE@|$pipeline|g' -e 's|@HOME@|$HOME|g' \\
     '$here/com.umamap.nightly.plist.template' > '$target'
2. Check it:
   plutil -lint '$target'
3. Start the schedule:
   launchctl bootstrap gui/$(id -u) '$target'
4. Try it once:
   launchctl kickstart gui/$(id -u)/com.umamap.nightly
   tail -f '$HOME/Library/Logs/umamap-nightly.log'

To remove it:
   launchctl bootout gui/$(id -u)/com.umamap.nightly && rm '$target'

Notes:
- The project is on an external drive. The drive must be connected, and macOS may ask you to allow
  access to removable volumes (System Settings > Privacy & Security > Files and Folders).
- launchd does not read .env files or your shell profile. The run needs no keys.
- The run updates files on this Mac only. It does not deploy the website.
EOF
