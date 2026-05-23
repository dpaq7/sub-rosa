# Sub Rosa first-time install guide

This guide is for the first setup of Sub Rosa on your Mac.

Sub Rosa runs on your computer. During installation it downloads the software
dependencies and local OCR model it needs. After installation, your PDF files
and extracted case content are processed locally on your Mac.

## Before you start

You will need:

- A Mac with Apple Silicon: M1, M2, M3, or newer.
- Your Mac admin password.
- A stable internet connection.
- About 8 GB of free disk space.
- 30-45 minutes for the first install.

The slow part is the local OCR model download. It is about 5.6 GB.

## What Dan will send

Dan will send you a secure download link for a file named
`first_time_install.zip`.

Dan may also send the current desktop app DMG, or ask you to download it from:

```text
https://github.com/dpaq7/sub-rosa/releases/tag/v0.1.2
```

The current DMG file is named:

```text
Sub.Rosa_0.1.2_aarch64.dmg
```

Do not rename the zip file or the folder inside it.

For first-time setup, you need the full unzipped `sub-rosa` folder and the
one-time installer below. The DMG gives you the desktop app, but the local
model and Python dependencies are still set up by `install.sh`.

## Install steps

1. Download `first_time_install.zip`.
2. Download `Sub.Rosa_0.1.2_aarch64.dmg`, if Dan sent it separately or pointed
   you to the GitHub release.
3. Double-click `first_time_install.zip` to unzip it.
4. Confirm that Finder created a folder named `sub-rosa`.
5. Open Finder.
6. In the menu bar, click **Go** > **Go to Folder...**.
7. Paste this path and press Enter:

```text
~/Applications
```

8. If the folder does not exist, create it.
9. Move the unzipped `sub-rosa` folder into this `Applications` folder.

The final folder should be:

```text
~/Applications/sub-rosa
```

10. Open the **Terminal** app.
11. Paste this command and press Enter:

```bash
cd ~/Applications/sub-rosa
```

12. Paste this command and press Enter:

```bash
./install.sh
```

13. Let the installer run until it says:

```text
=== Sub Rosa install complete ===
```

14. If you downloaded the DMG, double-click it, then drag **Sub Rosa** into
    `~/Applications`, replacing any existing copy.

The installer may ask for your Mac password so it can install Homebrew or other
local tools. This is the same password you use to log in to your Mac.

## What gets installed

The installer sets up:

- Homebrew, if your Mac does not already have it.
- Python 3.12.
- uv, the Python package manager used by Sub Rosa.
- Sub Rosa's Python dependencies.
- The local OCR model.
- A spaCy language model used for anonymization.
- Working folders at `~/sub_rosa_inputs` and `~/sub_rosa_outputs`.
- `Sub Rosa.app` in your Applications folder. If Dan sent a DMG, copy that app
  after `install.sh` finishes so you have the newest desktop build.
- `SubRosa.command` as a fallback launcher.

## First launch

After the installer finishes:

1. In Finder, click **Go** > **Go to Folder...**.
2. Paste `~/Applications` and press Enter.
3. Double-click **Sub Rosa**.
4. Wait while the desktop window starts the local engine.

If macOS says the app is from an unidentified developer:

1. Right-click **Sub Rosa**.
2. Click **Open**.
3. Click **Open** again in the confirmation window.

This is expected for the current beta build. It should only be needed the first
time.

## Updating an existing install

If Sub Rosa was already installed once and Dan only sends a newer DMG:

1. Quit Sub Rosa.
2. Double-click the new DMG.
3. Drag **Sub Rosa** into `~/Applications`, replacing the old copy.
4. Launch **Sub Rosa** again.

You do not need to rerun `install.sh` for a normal desktop app update unless
Dan specifically asks you to.

## Fallback launch

If Dan asks you to use the fallback launcher:

1. In Finder, click **Go** > **Go to Folder...**.
2. Paste `~/Applications` and press Enter.
3. Double-click **SubRosa.command**.
4. Leave the Terminal window open while using Sub Rosa.

The fallback opens Sub Rosa in your browser at:

```text
http://localhost:8501
```

## After install

Use the separate usage guide for day-to-day work:

```text
docs/client-usage-guide.md
```

In short:

1. Open **Sub Rosa**.
2. Upload one SSA-3368-BK PDF.
3. Click **Run extraction**.
4. Review the extracted and anonymized fields.
5. Download the anonymized markdown.
6. Download the evaluation JSON and email it to Dan.

## Privacy note

The install process downloads software dependencies and model files from the
internet. The document processing workflow itself runs locally. Your PDF,
extracted fields, review corrections, and case text are not sent to Dan or to a
cloud model by Sub Rosa.

The evaluation JSON you send to Dan contains counts, categories, timing, and
your feedback. It should not contain patient-specific text.

## If something goes wrong

Call or text Dan. Do not spend time debugging it yourself.

If Dan asks for the install log, it is here:

```text
~/sub_rosa_setup.log
```

Common install issues:

- The model download is slow. This is normal on first install.
- If the internet drops, rerun `./install.sh`.
- If Sub Rosa does not open, the fallback launcher may still work.
- If macOS blocks the app, right-click it and choose **Open**.
