"""HuggingFace Spaces entry point.

Set the Space SDK to "gradio", install cuneiscribe and point
CUNEISCRIBE_MAPPING_PATH at your own JSON sign table.
"""

import os
from cuneiscribe.interfaces.demo import create_demo

# On HF Spaces, model path from env var or default
model_path = os.environ.get("CUNEISCRIBE_MODEL", None)
if model_path:
    from cuneiscribe.models.translator import AkkadianTranslator, ModelSourceError
    try:
        AkkadianTranslator(model_path).check_source()
    except ModelSourceError as exc:
        raise SystemExit(f"CUNEISCRIBE_MODEL: {exc}") from exc

demo = create_demo(model_path=model_path)
demo.launch()
