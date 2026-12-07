"""CuneiScribe: end-to-end pipeline with confidence gating."""

from dataclasses import dataclass, field
from typing import Callable, List, Optional, Union

from cuneiscribe.interfaces.renderer import TabletRenderer, render_tablet
from cuneiscribe.knowledge.cuneiform import CuneiformConverter
from cuneiscribe.models.translator import AkkadianTranslator
from cuneiscribe.pipeline.classifier import Classification
from cuneiscribe.pipeline.gating import DisplayDecision, assess_transliteration, prepare_translation


@dataclass
class CraftResult:
    """Display recommendation, diagnostic evidence and output of this request."""
    input_text: str
    input_type: str
    akkadian: str
    cuneiform: str
    image: Optional[Union[str, bytes]]
    confidence: float
    warnings: List[str] = field(default_factory=list)
    mode: str = "experience"
    suggestion: str = "render"
    mapping_coverage: Optional[float] = None
    validation_score: Optional[float] = None
    unknown: Optional[List[str]] = None
    saved_path: Optional[str] = None
    forced: bool = False


class CuneiScribe:
    """Translate, assess and render a tablet, or render a supplied transliteration."""

    def __init__(
        self,
        model_path: Optional[str] = None,
        mapping_path: Optional[str] = None,
        *, renderer: Optional[TabletRenderer] = None,
    ):
        self.translator = AkkadianTranslator(model_path) if model_path else None
        self.converter = CuneiformConverter(mapping_path)
        self.renderer = TabletRenderer() if renderer is None else renderer

    def craft(
        self,
        english_text: str,
        format: str = "svg",
        force_render: bool = False,
        output_path: Optional[str] = None,
        *, check_translation: Optional[Callable[[str], None]] = None,
    ) -> CraftResult:
        """Translate English and render an accepted result.

        An explicit research override may render a quality fallback. The result
        keeps the original suggestion and records whether the override was used.
        A display adapter can supply check_translation to reject generated text
        before validation and mapping. Its exception propagates to the adapter.
        """
        classification, decision = prepare_translation(
            english_text, self.translator, self.converter, check_translation=check_translation,
        )
        return self._render_result(
            english_text, decision, english_text[:80], format, output_path,
            classification=classification, force_render=force_render,
        )

    def transliterate_and_render(
        self, transliteration: str, format: str = "svg",
        title: Optional[str] = None, output_path: Optional[str] = None,
        *, use_input_title: bool = True,
    ) -> CraftResult:
        """Render supplied transliteration, using it as the default title if requested."""
        decision = assess_transliteration(transliteration, self.converter)
        caption = title or (transliteration[:80] if use_input_title else "")
        return self._render_result(transliteration, decision, caption, format, output_path)

    def _render_result(
        self, text: str, decision: DisplayDecision, title: str,
        format: str, output_path: Optional[str],
        *, classification: Optional[Classification] = None, force_render: bool = False,
    ) -> CraftResult:
        mapping = decision.mapping
        score = decision.validation.score if decision.validation is not None else None
        coverage = mapping.coverage if mapping is not None else None
        confidence = coverage if classification is None else score
        result = CraftResult(
            input_text=text, input_type=classification.input_type.value if classification else "transliteration",
            mode=classification.suggested_mode if classification else "experience",
            akkadian=decision.akkadian, cuneiform="", image=None, confidence=confidence or 0.0,
            warnings=decision.warnings, suggestion=decision.suggestion,
            validation_score=score, mapping_coverage=coverage, unknown=mapping.unknown if mapping else None,
        )
        if mapping is None:
            return result
        if result.suggestion == "fallback":
            if not force_render:
                return result
            result.forced = True
            result.warnings.append("Research override: forced rendering of a quality fallback")
        if classification is not None:
            result.warnings.append("Machine-generated Akkadian — approximate rendering, not authentic ancient text")
        result.cuneiform = mapping.text
        if result.suggestion != "render":
            title = f"[approximate] {title}".rstrip()
        result.image = render_tablet(self.renderer, result.cuneiform, format, title, output_path)
        if output_path:
            result.saved_path = str(output_path)
        return result
