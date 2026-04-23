"""Pre-pull olmOCR-2-7B-1025-4bit from HuggingFace.

Run during install.sh to warm the HuggingFace cache so the client's first
live run doesn't stall on a ~5.6 GB download. Idempotent: snapshot_download
is a no-op if the model is already cached.

Exits non-zero on failure so install.sh can halt.
"""
from __future__ import annotations

import sys

from huggingface_hub import snapshot_download

from sub_rosa.vlm.olmocr2 import MODEL_ID


def main() -> int:
    print(f"Pulling {MODEL_ID}...", flush=True)
    try:
        path = snapshot_download(repo_id=MODEL_ID)
    except Exception as exc:  # noqa: BLE001 — surface anything
        print(f"  ERROR: snapshot_download failed: {exc}", flush=True)
        return 1
    print(f"  cached at {path}", flush=True)

    # Sanity: actually load the model. Catches partial/corrupt downloads
    # and confirms mlx-vlm can parse the weights on this machine.
    print("  verifying model loads...", flush=True)
    try:
        from mlx_vlm import load

        model, processor = load(MODEL_ID)
        del model, processor
    except Exception as exc:  # noqa: BLE001
        print(f"  ERROR: mlx_vlm.load failed: {exc}", flush=True)
        return 1

    print("  model loads cleanly", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
