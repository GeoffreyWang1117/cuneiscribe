"""Gradio web demo for CuneiScribe with confidence gating."""

import re
from typing import Optional

from cuneiscribe.interfaces.renderer import TabletRenderer

_MAX_TEXT_CHARS = 2000
_MAX_TABLET_LINES = 40
# XML 1.0's Char production applies to literal text nodes, even after escaping.
_INVALID_XML_CHAR = re.compile(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


class _WebDisplayError(ValueError):
    """Feedback for a request that cannot be displayed in the demo."""


def _check_web_text(text: str, label: str = "Translation") -> None:
    if not isinstance(text, str):
        raise _WebDisplayError(f"{label} must be text.")
    if len(text) > _MAX_TEXT_CHARS:
        raise _WebDisplayError(f"{label} exceeds the limit of {_MAX_TEXT_CHARS} characters.")
    if _INVALID_XML_CHAR.search(text):
        raise _WebDisplayError(f"{label} contains a character that XML cannot represent.")


class _WebTabletRenderer(TabletRenderer):
    def _wrap_text(self, text: str) -> list:
        _check_web_text(text, "Cuneiform output")
        lines = super()._wrap_text(text)
        if len(lines) > _MAX_TABLET_LINES:
            raise _WebDisplayError(f"Tablet exceeds the limit of {_MAX_TABLET_LINES} lines.")
        return lines


def create_demo(model_path: Optional[str] = None):
    """Create a Gradio demo with 4-panel display and confidence gating."""
    import gradio as gr
    from cuneiscribe.core import CuneiScribe

    renderer = _WebTabletRenderer(width=600, font_size=30, chars_per_line=18)
    scribe = CuneiScribe(model_path=model_path, renderer=renderer)

    def status_text(result):
        coverage = "n/a" if result.mapping_coverage is None else f"{result.mapping_coverage:.2f}"
        score = "n/a" if result.validation_score is None else f"{result.validation_score:.2f}"
        return f"Validation score: {score} — Mapping coverage: {coverage} — {result.suggestion.upper()}"

    def transliterate_tab(transliteration: str):
        try:
            _check_web_text(transliteration, "Input")
            result = scribe.transliterate_and_render(transliteration)
        except _WebDisplayError as exc:
            return "", "", "REJECTED", str(exc)
        return result.cuneiform, result.image or "", status_text(result), "\n".join(result.warnings)

    def craft_tab(english_text: str):
        try:
            _check_web_text(english_text, "Input")
            result = scribe.craft(english_text, check_translation=_check_web_text)
        except _WebDisplayError as exc:
            return "", "", "", str(exc), "REJECTED"
        return (result.akkadian, result.cuneiform, result.image or "",
                "\n".join(result.warnings), status_text(result))

    def translate_to_english(akkadian_text: str):
        try:
            _check_web_text(akkadian_text, "Input")
            if scribe.translator is None:
                return "No model loaded"
            translation = scribe.translator.to_english(akkadian_text)
            _check_web_text(translation)
            return translation
        except _WebDisplayError as exc:
            return str(exc)

    with gr.Blocks(
        title="CuneiScribe",
        theme=gr.themes.Soft(),
    ) as demo:
        gr.Markdown(
            """
            # CuneiScribe
            ### Bridging a 4,000-year cultural gap

            Read ancient tablets or write your own messages in cuneiform.
            All outputs are approximate — see warnings for details.
            """
        )

        with gr.Tabs():
            # Tab 1: Transliteration -> Cuneiform (no model needed)
            with gr.TabItem("Transliteration -> Cuneiform"):
                gr.Markdown("Enter Akkadian transliteration to see cuneiform signs. No model needed.")
                with gr.Row():
                    with gr.Column():
                        translit_input = gr.Textbox(
                            label="Akkadian Transliteration",
                            placeholder="e.g., LUGAL dan-nu LUGAL KUR aš-šur",
                            lines=2,
                        )
                        translit_btn = gr.Button("Convert", variant="primary")
                    with gr.Column():
                        cuneiform_out1 = gr.Textbox(label="Cuneiform Unicode")
                        tablet_svg1 = gr.HTML(label="Clay Tablet")
                        conf_out1 = gr.Textbox(label="Display assessment")
                        warn_out1 = gr.Textbox(label="Warnings")

                translit_btn.click(
                    transliterate_tab,
                    inputs=[translit_input],
                    outputs=[cuneiform_out1, tablet_svg1, conf_out1, warn_out1],
                )
                gr.Examples(
                    examples=[
                        ["LUGAL dan-nu LUGAL kiš-ša-ti LUGAL KUR aš-šur"],
                        ["a-na {d}aš-šur EN GAL-e EN-ia"],
                        ["um-ma šar-ru-um-ma a-na mar-ia-tim"],
                    ],
                    inputs=[translit_input],
                )

            # Tab 2: English -> Tablet (requires model, with gating)
            if scribe.translator is not None:
                with gr.TabItem("English -> Clay Tablet"):
                    gr.Markdown(
                        "Type English text. The system classifies your input, "
                        "translates to Akkadian, validates the output, and renders "
                        "a tablet — or shows a warning if the result is unreliable."
                    )
                    with gr.Row():
                        with gr.Column():
                            eng_input = gr.Textbox(
                                label="English Text",
                                placeholder="e.g., The mighty king rules the land",
                                lines=2,
                            )
                            eng_btn = gr.Button("Craft Tablet", variant="primary")
                        with gr.Column():
                            ak_out = gr.Textbox(label="Akkadian Transliteration")
                            cun_out = gr.Textbox(label="Cuneiform Unicode")
                            tablet_svg2 = gr.HTML(label="Clay Tablet")
                            warn_out2 = gr.Textbox(label="Warnings / Caveats")
                            conf_out2 = gr.Textbox(label="Display assessment")

                    eng_btn.click(
                        craft_tab,
                        inputs=[eng_input],
                        outputs=[ak_out, cun_out, tablet_svg2, warn_out2, conf_out2],
                    )

                # Tab 3: Akkadian -> English
                with gr.TabItem("Akkadian -> English"):
                    gr.Markdown("Translate Akkadian transliteration to English.")
                    with gr.Row():
                        ak_input = gr.Textbox(label="Akkadian Transliteration", lines=2)
                        ak_btn = gr.Button("Translate", variant="primary")
                    en_output = gr.Textbox(label="English Translation")
                    ak_btn.click(translate_to_english, inputs=[ak_input], outputs=[en_output])

        gr.Markdown(
            """
            ---
            **CuneiScribe** | All outputs are machine-generated approximations.
            Consult Assyriological expertise for research or public-facing use.
            """
        )

    return demo


def launch(model_path: Optional[str] = None, share: bool = False, port: int = 7860):
    if model_path:
        from cuneiscribe.models.translator import AkkadianTranslator, ModelSourceError
        try:
            AkkadianTranslator(model_path).check_source()
        except ModelSourceError as exc:
            raise SystemExit(f"cuneiscribe demo: {exc}") from exc
    demo = create_demo(model_path)
    demo.launch(share=share, server_port=port)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=None)
    parser.add_argument("--share", action="store_true")
    parser.add_argument("--port", type=int, default=7860)
    args = parser.parse_args()
    launch(args.model, args.share, args.port)
