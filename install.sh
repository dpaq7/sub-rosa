#!/bin/bash
# Scrawlv2 client install script.
#
# Dan runs this on the client's Mac during a Zoom install session.
# Wall clock: ~15-30 min (dominated by the ~5.6 GB model download in step 7).
#
# Every step logs to ~/scrawlv2_setup.log with OK/FAIL markers.
# Fails loud at every step; never silently retries.
#
# HARD RULE: Do NOT re-run `uv sync` after step 8 (spaCy download). `uv sync`
# prunes URL-installed packages, so the en_core_web_lg model installed in
# step 8 would disappear. If you extend this script, keep step 8 last.

set -euo pipefail

LOG="$HOME/scrawlv2_setup.log"
REPO="$HOME/Applications/scrawlv2"
: > "$LOG"

# Colors (only to terminal; log file stays plain).
if [ -t 1 ]; then
    GREEN='\033[0;32m'; RED='\033[0;31m'; BLUE='\033[0;34m'; NC='\033[0m'
else
    GREEN=''; RED=''; BLUE=''; NC=''
fi

say()  { printf "${BLUE}== %s${NC}\n" "$1"; echo "== $1" >> "$LOG"; }
ok()   { printf "${GREEN}OK  %s${NC}\n" "$1"; echo "OK  $1" >> "$LOG"; }
fail() { printf "${RED}FAIL %s${NC}\n" "$1"; echo "FAIL $1" >> "$LOG"; echo "    See $LOG for details." >&2; exit 1; }

trap 'fail "aborted on line $LINENO"' ERR

say "Scrawlv2 install starting — log: $LOG"

# ------------------------------------------------------------------
# Step 1: Preflight — macOS + Apple Silicon
# ------------------------------------------------------------------
say "[1/11] Preflight"
UNAME="$(uname -sm)"
echo "uname -sm: $UNAME" >> "$LOG"
case "$UNAME" in
    "Darwin arm64") ok "macOS Apple Silicon detected" ;;
    *) fail "Unsupported platform: '$UNAME' (need Darwin arm64)" ;;
esac

# ------------------------------------------------------------------
# Step 2: Homebrew
# ------------------------------------------------------------------
say "[2/11] Homebrew"
if command -v brew >/dev/null 2>&1; then
    ok "Homebrew already installed ($(brew --version | head -1))"
else
    say "Installing Homebrew — will prompt for admin password"
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" >> "$LOG" 2>&1 \
        || fail "Homebrew installer failed"
    # Add brew to PATH for this shell session (Apple Silicon default prefix).
    if [ -x /opt/homebrew/bin/brew ]; then
        eval "$(/opt/homebrew/bin/brew shellenv)"
    fi
    command -v brew >/dev/null 2>&1 || fail "brew not on PATH after install"
    ok "Homebrew installed"
fi

# ------------------------------------------------------------------
# Step 3: Python 3.12
# ------------------------------------------------------------------
say "[3/11] Python 3.12"
brew install python@3.12 >> "$LOG" 2>&1 || fail "brew install python@3.12 failed"
ok "python@3.12 installed (or already present)"

# ------------------------------------------------------------------
# Step 4: uv
# ------------------------------------------------------------------
say "[4/11] uv"
if command -v uv >/dev/null 2>&1; then
    ok "uv already installed ($(uv --version))"
else
    curl -LsSf https://astral.sh/uv/install.sh | sh >> "$LOG" 2>&1 \
        || fail "uv installer failed"
    # uv installs to ~/.local/bin by default; pull it onto PATH for this shell.
    export PATH="$HOME/.local/bin:$PATH"
    command -v uv >/dev/null 2>&1 || fail "uv not on PATH after install (expected $HOME/.local/bin/uv)"
    ok "uv installed"
fi

# ------------------------------------------------------------------
# Step 5: Repo setup
# ------------------------------------------------------------------
say "[5/11] Repo at $REPO"
mkdir -p "$HOME/Applications"
if [ -d "$REPO/.git" ]; then
    say "Existing git repo — pulling"
    (cd "$REPO" && git pull --ff-only) >> "$LOG" 2>&1 || fail "git pull failed in $REPO"
    ok "Repo updated"
elif [ -d "$REPO" ] && [ -f "$REPO/pyproject.toml" ]; then
    ok "Repo present (non-git, assumed tarball drop)"
else
    fail "No repo at $REPO. Drop the scrawlv2 folder into ~/Applications/ before running this script, or clone into that path."
fi

# ------------------------------------------------------------------
# Step 6: Python deps
# ------------------------------------------------------------------
say "[6/11] uv sync (this may take several minutes)"
(cd "$REPO" && uv sync) >> "$LOG" 2>&1 || fail "uv sync failed — check Python 3.12 on PATH"
ok "Python deps installed"

# ------------------------------------------------------------------
# Step 7: olmOCR-2 model pre-pull (~5.6 GB — slow on first run)
# ------------------------------------------------------------------
say "[7/11] Downloading olmOCR-2 model (~5.6 GB, slow — grab coffee)"
(cd "$REPO" && uv run python scripts/download_model.py) 2>&1 | tee -a "$LOG" \
    || fail "Model download or verification failed"
ok "Model cached and verified"

# ------------------------------------------------------------------
# Step 8: spaCy en_core_web_lg
#
# CRITICAL: This MUST be the last `uv`-touching step. `uv sync` prunes
# URL-installed packages like en_core_web_lg, so if any future edit to this
# script runs `uv sync` after here, the model will disappear and Presidio
# will crash at first run.
# ------------------------------------------------------------------
say "[8/11] spaCy en_core_web_lg (MUST run after final uv sync)"
(cd "$REPO" && uv run python -m spacy download en_core_web_lg) >> "$LOG" 2>&1 \
    || fail "spaCy model download failed"
ok "spaCy en_core_web_lg installed"

# ------------------------------------------------------------------
# Step 9: Client working directories
# ------------------------------------------------------------------
say "[9/11] Client working directories"
mkdir -p "$HOME/scrawlv2_inputs" "$HOME/scrawlv2_outputs"
ok "Created ~/scrawlv2_inputs and ~/scrawlv2_outputs"

# ------------------------------------------------------------------
# Step 10: Launcher install
# ------------------------------------------------------------------
say "[10/11] Launcher"
LAUNCHER_SRC="$REPO/launch.command"
LAUNCHER_DST="$HOME/Applications/Scrawlv2.command"
[ -f "$LAUNCHER_SRC" ] || fail "launch.command missing from $REPO"
cp "$LAUNCHER_SRC" "$LAUNCHER_DST"
chmod +x "$LAUNCHER_DST"
ok "Launcher installed at $LAUNCHER_DST"

# ------------------------------------------------------------------
# Step 11: Smoke test (non-blocking — first live run is the validation)
# ------------------------------------------------------------------
say "[11/11] Smoke test"
if (cd "$REPO" && uv run python -c "import scrawlv2; import scrawlv2.app" ) >> "$LOG" 2>&1; then
    ok "Python package imports cleanly"
else
    fail "scrawlv2 package import failed — see $LOG"
fi
# Don't invoke the full pipeline here — model-load timing on the client's
# machine is not worth gating setup on. First real run is the validation.
ok "Skipping full-pipeline smoke (first live run is the validation)"

# ------------------------------------------------------------------
# Summary
# ------------------------------------------------------------------
echo ""
printf "${GREEN}=== Scrawlv2 install complete ===${NC}\n"
echo ""
echo "What's installed:"
echo "  - Homebrew, python@3.12, uv"
echo "  - Repo:           $REPO"
echo "  - Model cache:    ~/.cache/huggingface/hub/ (olmOCR-2-7B-1025-4bit)"
echo "  - Working dirs:   ~/scrawlv2_inputs/  ~/scrawlv2_outputs/"
echo "  - Launcher:       $LAUNCHER_DST"
echo ""
echo "How to launch:"
echo "  Double-click 'Scrawlv2' in your Applications folder."
echo "  A browser tab will open at http://localhost:8501."
echo ""
echo "If anything breaks, send Dan the log: $LOG"
