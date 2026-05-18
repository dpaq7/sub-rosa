# Sub Rosa — usage guide

For first-time setup, use [`client-first-time-install.md`](client-first-time-install.md).

## What Sub Rosa does

Sub Rosa takes a scanned SSA-3368-BK PDF from a case file and produces two things: an
anonymized Markdown document ready to hand to a cloud LLM (Claude, ChatGPT, etc.) and
a small JSON feedback file you email to Dan. Everything runs on your Mac. The PDF
never leaves your machine during processing.

## How to launch

Open your **Applications** folder and double-click **Sub Rosa**. A desktop window
opens with the tool.

If Dan tells you to use the fallback launcher, double-click **SubRosa.command** instead.
That version opens a Terminal window and then a browser tab at http://localhost:8501.

## How to process a document

1. On the upload page, drag a PDF in (or click to browse). One file at a time.
2. Click **Run extraction**.
3. Wait about **6 minutes**. A progress bar will show what the pipeline is doing.
   Don't close the window.
4. When it finishes, the **review page** appears automatically.

## How to review the extraction

The review page shows the extracted fields, section by section, alongside a
redacted preview of the markdown.

- Sections with content are **expanded by default**. Skim each one.
- If an extracted value is **wrong**, type the correct value directly into the field.
  Your correction is saved for export.
- If something looks wrong but you don't want to retype it, click the small
  **flag (🚩)** icon next to the field and pick a reason from the dropdown
  (e.g., "unreadable handwriting", "missed field", "wrong value").
- At the **bottom of each section**, mark whether the anonymization looks correct
  for that section (names and identifiers hidden, narrative text preserved).
- At the **very bottom of the page**, give the overall extraction a rating
  (1–5 stars) and leave a comment if anything else is worth flagging.

You do not need to fix everything — flags are enough. Dan reads every flag.

## How to get the markdown

Click **Download markdown**. The file lands in your **Downloads** folder. That's the
anonymized version — safe to paste or attach to a cloud LLM.

## How to send feedback to Dan

1. Click **Preview evaluation JSON** to see what's included. It shows counts and
   categories only — no patient-specific details, no names, no case text.
2. Click **Download evaluation JSON**. The file lands in your Downloads folder.
3. **Email the JSON to Dan** when you're done with a batch of runs. He uses it to
   see where the tool is missing fields and to prioritize fixes.

## Privacy posture

**This tool runs entirely on your Mac. No patient data leaves your machine during
processing. The anonymized markdown is safe to hand to cloud LLMs like Claude or
ChatGPT. The evaluation JSON file you email to Dan contains zero patient-specific
details — only counts, categories, and your own comments.**

## When something goes wrong

**Call Dan.** Don't try to debug anything yourself. If the browser tab says something
odd, snap a screenshot and text it to him.

## Known limits

- **Only SSA-3368-BK** is supported. If you upload another form, the output will
  likely be garbage — that's expected.
- If a claimant is **90 or older**, the Safe Harbor "over-89" exception applies and
  you'll need to hand-edit their age in the markdown before uploading to a cloud LLM.
  The tool doesn't know the claimant's age.
- **Section 4 checkboxes** may occasionally read as empty when the handwriting is
  unusual. Flag them — don't trust silence.
- Extracted **addresses, ZIPs, and phone numbers** are redacted to tokens like
  `<LOCATION>` or `<PHONE_NUMBER>` in the markdown. If you need the actual values
  for your own work, the original PDF still has them untouched.
