# Sub Rosa Tauri release guide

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

The DMG contains the desktop shell and bundled Sub Rosa source needed to start
the localhost-only Streamlit app. It does **not** contain the Python virtualenv,
the spaCy model, or the olmOCR model weights.

For the current beta release, the client still needs the one-time `install.sh`
run so Homebrew, Python, uv, dependencies, spaCy, and the local model cache are
installed. After that, they launch `Sub Rosa.app`.

## Client drop

Use the existing client install flow, but include the built Tauri bundle in the
repo drop before running `install.sh`. The installer copies:

- `Sub Rosa.app` to `~/Applications/Sub Rosa.app` when the built app is present
- `SubRosa.command` to `~/Applications/SubRosa.command` as a fallback launcher

If you only send the DMG, the app can show the desktop loading/error shell, but
it will not fully replace first-time setup on a clean Mac.
