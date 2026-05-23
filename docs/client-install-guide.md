# Sub Rosa — install runbook (Dan's reference)

This is my own runbook for the in-person install session. Not for the client.

## Before the Zoom

- [ ] Laptop charged, second monitor ready
- [ ] Client has admin access to their Mac (password at hand)
- [ ] Client is on wired or solid Wi-Fi — model download is 5.6 GB
- [ ] Ship the sub-rosa tarball to the client via secure drop
      (or plan to clone from the private repo during the session)
- [ ] Send the current Tauri DMG as the desktop app artifact:
      `Sub.Rosa_0.1.2_aarch64.dmg`
- [ ] For a fresh install, also send `first_time_install.zip` or otherwise make
      the full `sub-rosa` folder available at `~/Applications/sub-rosa`.
      The DMG alone is not enough for first-time dependency/model setup.
- [ ] Have `spike/inputs/ssa_3386_demo2_full.pdf` handy as a synthetic test
      PDF in case the client doesn't want to use their own for first run
- [ ] `docs/client-usage-guide.md` emailed to the client so it's in their
      inbox when we're done
- [ ] `docs/client-first-time-install.md` available if the client wants written
      first-install instructions

## During the Zoom

1. Get screen-share access. Verify keyboard/mouse if helping directly.
2. Walk the client to their **Applications** folder.
3. Drop the `sub-rosa` folder into `~/Applications/` so the final path is
   `~/Applications/sub-rosa`.
4. Open Terminal. `cd ~/Applications/sub-rosa`.
5. Run `./install.sh`.
6. Narrate what's happening at each step:
   - Step 2 (Homebrew) — **may prompt for admin password**. Explain: "This is
     the Mac asking your password so Homebrew can install. Same password you
     use to log in."
   - Step 7 (model download) — **the slow one**, 5.6 GB. Chat while it runs.
     If the network is flaky, it resumes cleanly if rerun.
   - Step 8 (spaCy) — should be quick, a few hundred MB.
7. Once `install.sh` prints "install complete", mount the current DMG and drag
   **Sub Rosa** into `~/Applications`, replacing any older copy that the install
   bundle may have included.
8. Go back to the Applications folder and **double-click `Sub Rosa`**. The
   desktop app opens directly.
   If the desktop app was not installed from the DMG, double-click
   the fallback `SubRosa.command`; Terminal opens, then a browser tab.
9. Upload the client's first real PDF (or the bundled test PDF). Run extraction.
   Wait ~6 min. Use the time to walk through the review UI conceptually.
10. When review appears: show how to correct a field inline, how to flag, how
   the section-level anonymization check works, how the overall rating works.
11. Show **Download markdown** and **Download evaluation JSON** — have them
    open the files in Finder to confirm they're real.
12. Have the client **email me the evaluation JSON** as a test — that confirms
    their email workflow. I reply immediately on Zoom to close the loop.

## Existing install update

If the client already completed `install.sh` on a prior version:

1. Quit Sub Rosa.
2. Send or download the latest DMG from the GitHub release.
3. Mount it and drag **Sub Rosa** into `~/Applications`, replacing the old app.
4. Launch **Sub Rosa**.
5. Rerun `install.sh` only if dependencies, models, or repo resources changed.

## After the Zoom

- Send the client a follow-up email linking `docs/client-usage-guide.md`.
- Include `docs/client-first-time-install.md` if they need a written install
  record for their office.
- Set a calendar reminder to check in in 7 days.
- I'm on call for any blow-ups in the first week.

## Troubleshooting

- **"Homebrew install hangs"** — almost always network. Ctrl-C and rerun
  `./install.sh`. Each step is idempotent except step 8 (see next warning).
- **"uv sync fails"** — confirm `python3.12 --version` works. If Homebrew put
  python@3.12 somewhere not on PATH, `brew link --force python@3.12`.
- **"Model download is slow"** — expected. 5.6 GB. If it fails mid-way, rerun
  `./install.sh` — the download resumes.
- **"spaCy model missing" at first run** — should not happen after a clean
  install. Recovery: `cd ~/Applications/sub-rosa && uv run python -m spacy
  download en_core_web_lg`. **Do NOT run `uv sync` afterward** — it prunes the
  spaCy model (Phase 3 lesson).
- **"Streamlit doesn't open"** — port 8501 is probably in use. Run
  `lsof -i :8501` to see what's holding it. If it's an old Streamlit from a
  prior session, `kill <pid>` and relaunch.
- **Permission prompts on first launch** ("Sub Rosa can't be opened because it
  is from an unidentified developer") — right-click → Open → Open anyway.
  One-time per Mac. The fallback `SubRosa.command` can show the same prompt.
- **"Sub Rosa cannot start the local engine" after installing only the DMG** —
  confirm the first-time installer has been run. The desktop app still expects
  `uv`, Python dependencies, spaCy, and the local model cache to exist.
- **If all else fails** — grab `~/sub_rosa_setup.log` off the client's machine
  and read it end-to-end. The last `FAIL` line is the root cause.
