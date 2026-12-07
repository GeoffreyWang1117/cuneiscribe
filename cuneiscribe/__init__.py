"""CuneiScribe - Turn any text into cuneiform clay tablets, reliably."""

__version__ = "0.2.1"

from cuneiscribe.core import CuneiScribe, CraftResult
from cuneiscribe.models.translator import AkkadianTranslator
from cuneiscribe.knowledge.cuneiform import CuneiformConverter, MappingResult
from cuneiscribe.interfaces.renderer import TabletRenderer
from cuneiscribe.pipeline.classifier import classify, InputType
from cuneiscribe.pipeline.validator import validate

__all__ = [
    "CuneiScribe", "CraftResult",
    "AkkadianTranslator", "CuneiformConverter", "MappingResult", "TabletRenderer",
    "classify", "InputType", "validate",
]
