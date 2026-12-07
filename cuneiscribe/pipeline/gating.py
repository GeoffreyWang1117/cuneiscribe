"""Decide whether a transliteration can be displayed, without drawing a tablet."""

from dataclasses import dataclass
from typing import Callable, Optional

from cuneiscribe.knowledge.cuneiform import APPROXIMATE_METHODS, CuneiformConverter, MappingResult
from cuneiscribe.pipeline.classifier import Classification, InputType, classify
from cuneiscribe.pipeline.validator import ValidationResult, validate


@dataclass
class DisplayDecision:
    akkadian: str
    status: str
    warnings: list[str]
    mapping: Optional[MappingResult] = None
    validation: Optional[ValidationResult] = None

    @property
    def suggestion(self) -> str:
        return "fallback" if self.mapping is None else self.status


def assess_transliteration(
    text: str, converter: CuneiformConverter, source_text: str = "",
) -> DisplayDecision:
    """Combine the rule suggestion and mapping evidence for one transliteration."""
    validation = validate(text, source_text)
    mapping = converter.convert_detailed(text)
    warnings = list(validation.issues)
    suggestion = validation.suggestion
    if mapping.unknown:
        warnings.append(f"Matched {mapping.matched}/{mapping.total} units. "
                        f"Unknown readings: {', '.join(mapping.unknown)}")
        numerals = [reading for reading in mapping.unknown if reading.isdecimal()]
        if numerals:
            warnings.append(f"Bare numerals have no single sign: {', '.join(numerals)}. "
                            "Write counts in ATF notation, e.g. 5(diš) or 3(u)")
    if mapping.total == 0:
        warnings.append("No mappable units in the transliteration")
    approximate = [unit.source for unit in mapping.units if unit.method in APPROXIMATE_METHODS]
    if approximate:
        warnings.append("Approximate lookup, sign index dropped: " + ", ".join(approximate))
    if mapping.matched == 0:
        suggestion = "fallback"
    elif (mapping.matched < mapping.total or approximate) and suggestion == "render":
        suggestion = "render_with_caveat"
    return DisplayDecision(text, suggestion, warnings, mapping, validation)


def prepare_translation(
    text: str, translator, converter: CuneiformConverter,
    *, check_translation: Optional[Callable[[str], None]] = None,
) -> tuple[Classification, DisplayDecision]:
    """Classify before inference and preserve both the source and output diagnostics."""
    classification = classify(text)
    if classification.input_type == InputType.ANOMALOUS:
        decision = DisplayDecision("", "rejected", ["Input rejected: " + "; ".join(classification.warnings)])
    elif translator is None:
        decision = DisplayDecision("", "skipped_no_model", ["No translation model loaded"])
    else:
        translation = translator.to_akkadian(text)
        if check_translation is not None:
            check_translation(translation)
        decision = assess_transliteration(translation, converter, text)
    decision.warnings = classification.warnings + decision.warnings
    return classification, decision
