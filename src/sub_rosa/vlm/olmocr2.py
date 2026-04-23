"""mlx-vlm wrapper around olmOCR-2-7B-1025-4bit.

One model load per session, cached module-globally. Matches the inference
shape proven out in spike/run_section_experiment.py (1288 px renders,
Qwen2.5-VL chat template via apply_chat_template, temperature=0.0).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from mlx_vlm import generate as _generate
from mlx_vlm import load
from mlx_vlm.prompt_utils import apply_chat_template
from mlx_vlm.utils import load_config

MODEL_ID = "mlx-community/olmOCR-2-7B-1025-4bit"

_model: Any = None
_processor: Any = None
_config: Any = None


def load_model() -> tuple[Any, Any, Any]:
    """Load olmOCR-2 + Qwen2.5-VL chat template config once, cache globally."""
    global _model, _processor, _config
    if _model is None:
        _model, _processor = load(MODEL_ID)
        _config = load_config(MODEL_ID)
    return _model, _processor, _config


def generate(
    image_path: Path,
    prompt: str,
    max_tokens: int = 4096,
    temperature: float = 0.0,
) -> str:
    """Run one inference. Return raw text output."""
    model, processor, config = load_model()
    formatted = apply_chat_template(processor, config, prompt, num_images=1)
    result = _generate(
        model,
        processor,
        formatted,
        image=[str(image_path)],
        max_tokens=max_tokens,
        temperature=temperature,
        verbose=False,
    )
    return result.text if hasattr(result, "text") else str(result)
