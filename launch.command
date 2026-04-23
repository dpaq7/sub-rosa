#!/bin/bash
# Sub Rosa launcher — double-clickable from the Applications folder.
#
# install.sh copies this file to ~/Applications/SubRosa.command and
# chmod +x it. macOS Finder opens .command files in Terminal.
#
# The wait at the end keeps the Terminal window open and the Streamlit
# process alive until the user closes the window.

set -e

# Resolve the repo. Client's install puts the repo at ~/Applications/sub-rosa;
# allow override via env for developers.
SUB_ROSA_HOME="${SUB_ROSA_HOME:-$HOME/Applications/sub-rosa}"

if [ ! -d "$SUB_ROSA_HOME" ]; then
    echo "ERROR: Sub Rosa not found at $SUB_ROSA_HOME"
    echo "Contact Dan — install may be incomplete."
    read -n 1 -s -r -p "Press any key to close this window..."
    exit 1
fi

cd "$SUB_ROSA_HOME"

echo "Starting Sub Rosa..."
uv run streamlit run src/sub_rosa/app.py --server.headless=true --server.port=8501 &
STREAMLIT_PID=$!

# Give Streamlit a moment to bind the port before we open the browser.
sleep 2

open "http://localhost:8501"

echo ""
echo "Sub Rosa is running in your browser."
echo "Close this Terminal window when you're finished."
echo ""
wait $STREAMLIT_PID
