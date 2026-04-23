#!/bin/bash
# Scrawlv2 launcher — double-clickable from the Applications folder.
#
# install.sh copies this file to ~/Applications/Scrawlv2.command and
# chmod +x it. macOS Finder opens .command files in Terminal.
#
# The wait at the end keeps the Terminal window open and the Streamlit
# process alive until the user closes the window.

set -e

# Resolve the repo. Client's install puts the repo at ~/Applications/scrawlv2;
# allow override via env for developers.
SCRAWLV2_HOME="${SCRAWLV2_HOME:-$HOME/Applications/scrawlv2}"

if [ ! -d "$SCRAWLV2_HOME" ]; then
    echo "ERROR: Scrawlv2 not found at $SCRAWLV2_HOME"
    echo "Contact Dan — install may be incomplete."
    read -n 1 -s -r -p "Press any key to close this window..."
    exit 1
fi

cd "$SCRAWLV2_HOME"

echo "Starting Scrawlv2..."
uv run streamlit run src/scrawlv2/app.py --server.headless=true --server.port=8501 &
STREAMLIT_PID=$!

# Give Streamlit a moment to bind the port before we open the browser.
sleep 2

open "http://localhost:8501"

echo ""
echo "Scrawlv2 is running in your browser."
echo "Close this Terminal window when you're finished."
echo ""
wait $STREAMLIT_PID
