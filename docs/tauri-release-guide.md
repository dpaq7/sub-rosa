# Sub Rosa Tauri release guide

Current release:

- Tag: `v0.1.2`
- GitHub release: `https://github.com/dpaq7/sub-rosa/releases/tag/v0.1.2`
- Uploaded DMG asset: `Sub.Rosa_0.1.2_aarch64.dmg`

## Build

From the repo root on an Apple Silicon Mac:

```bash
npm run release:tauri
```

This runs the Python tests, installs locked Node tooling, builds the Tauri app,
ad-hoc signs the `.app`, and emits:

- `src-tauri/target/release/bundle/macos/Sub Rosa.app`
- `src-tauri/target/release/bundle/dmg/Sub Rosa_<version>_aarch64.dmg`

## What the DMG contains

The DMG contains `Sub Rosa.app`, the desktop shell, the app icon, and bundled
Sub Rosa source needed by the localhost-only Streamlit app. It does **not**
contain the Python virtualenv, the spaCy model, or the olmOCR model weights.

For the current beta release, the client still needs the one-time `install.sh`
run so Homebrew, Python, uv, dependencies, spaCy, and the local model cache are
installed. After that, they launch `Sub Rosa.app`. Existing installs can update
the desktop app by replacing `~/Applications/Sub Rosa.app` from the new DMG.

## First-time client install

For a clean Mac, provide both:

- the latest release DMG, for `Sub Rosa.app`
- `first_time_install.zip`, or another repo drop that creates
  `~/Applications/sub-rosa`

Install order:

1. Unzip or place the full `sub-rosa` folder at `~/Applications/sub-rosa`.
2. Run `cd ~/Applications/sub-rosa && ./install.sh`.
3. Mount the DMG and drag **Sub Rosa** to `~/Applications`, replacing any older
   copy that the install bundle may have included.
4. Launch **Sub Rosa** from `~/Applications`.

If you only send the DMG to a clean Mac, the app can show the desktop loading
or error shell, but it will not fully replace first-time setup.

## Existing client update

For a Mac that has already completed `install.sh`, send the new DMG only:

1. Quit Sub Rosa.
2. Mount the DMG.
3. Drag **Sub Rosa** to `~/Applications`, replacing the old app.
4. Launch **Sub Rosa**.

Rerun `install.sh` only when dependencies, model setup, or repo resources
change.
