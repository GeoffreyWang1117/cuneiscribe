"""CuneiScribe CLI: translate, convert, and render with confidence gating."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from cuneiscribe.knowledge.cuneiform import APPROXIMATE_METHODS, MissingSignTableError


def main():
    try:
        _run()
    except MissingSignTableError as exc:
        sys.exit(str(exc))


def _run():
    parser = argparse.ArgumentParser(
        prog="cuneiscribe",
        description="Turn any text into cuneiform clay tablets — reliably.",
        epilog="For sign lookup, set CUNEISCRIBE_MAPPING_PATH to your JSON sign table.",
    )
    sub = parser.add_subparsers(dest="command", help="Available commands")

    # --- cuneiform: transliteration -> cuneiform Unicode ---
    p_cun = sub.add_parser("cuneiform", help="Convert transliteration to cuneiform signs")
    p_cun.add_argument("text", nargs="?", help="Akkadian transliteration")
    p_cun.add_argument("--reverse", action="store_true", help="Cuneiform -> transliteration")
    p_cun.add_argument("--json", action="store_true", help="With --reverse, list all readings in table order")

    # --- render: transliteration -> tablet image (no model needed) ---
    p_rend = sub.add_parser("render", help="Render transliteration as a clay tablet image")
    p_rend.add_argument("text", help="Transliteration or cuneiform text")
    p_rend.add_argument("-o", "--output", default="tablet.svg", help="Output file (svg/png)")
    p_rend.add_argument("--title", default=None, help="Title below tablet")
    p_rend.add_argument("--width", type=int, default=600)
    p_rend.add_argument("--font-size", type=int, default=28)

    # --- translate: English <-> Akkadian ---
    p_trans = sub.add_parser("translate", help="Translate between English and Akkadian")
    p_trans.add_argument("text", help="Text to translate")
    p_trans.add_argument("--to", choices=["en", "ak"], default="ak", help="Target language")
    model_help = "Your local checkpoint directory or hf://owner/repo[@revision]"
    p_trans.add_argument("--model", help="Required for translation. " + model_help)

    # --- craft: full pipeline English -> tablet with confidence gating ---
    p_craft = sub.add_parser("craft", help="English -> cuneiform tablet (with confidence gating)")
    p_craft.add_argument("text", help="English text")
    p_craft.add_argument("-o", "--output", default="tablet.svg", help="Output file")
    p_craft.add_argument("--model", help=model_help)
    p_craft.add_argument("--force", action="store_true", help="Render a quality fallback for research")
    p_craft.add_argument("--json", action="store_true", help="Output full result as JSON")

    # --- classify: check what mode an input would get ---
    p_cls = sub.add_parser("classify", help="Classify input text (name/short/historical/modern/anomalous)")
    p_cls.add_argument("text", help="Text to classify")

    # --- batch: process CSV/JSONL ---
    p_batch = sub.add_parser("batch", help="Batch process CSV/JSONL/TXT file")
    p_batch.add_argument("input", help="Input file (csv/jsonl/txt)")
    p_batch.add_argument("-o", "--output", default="output.jsonl", help="Output file")
    p_batch.add_argument("--model", default=None, help="Model path")
    p_batch.add_argument("--direction", choices=["en2ak", "ak2en"], default="en2ak")

    # --- info: show sign info ---
    p_info = sub.add_parser("info", help="Show cuneiform sign information")
    p_info.add_argument("sign", help="Transliteration value (e.g., 'an', 'LUGAL')")

    # --- check-table: problems in a sign table ---
    p_check = sub.add_parser("check-table", help="Check a sign table for conflicting or unreachable entries")
    p_check.add_argument("table", nargs="?", default=None,
                         help="Sign table JSON (default: $CUNEISCRIBE_MAPPING_PATH)")
    p_check.add_argument("--json", action="store_true", help="Print the full report as JSON")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    if args.command == "cuneiform":
        from cuneiscribe.knowledge.cuneiform import CuneiformConverter, format_readings
        if args.json and not args.reverse:
            p_cun.error("--json requires --reverse")
        conv = CuneiformConverter()
        text = args.text if args.text is not None else sys.stdin.read()
        if args.reverse:
            segments = conv.reverse_candidates(text)
            if args.json:
                print(json.dumps([asdict(segment) for segment in segments], ensure_ascii=False))
            else:
                print(format_readings(segments))
                if any(len(segment.candidates) > 1 for segment in segments):
                    print("Multiple readings. Use --json for all candidates in table order.", file=sys.stderr)
        else:
            print(conv.to_cuneiform(text))

    elif args.command == "render":
        from cuneiscribe.core import CuneiScribe
        from cuneiscribe.interfaces.renderer import TabletRenderer, render_tablet

        renderer = TabletRenderer(width=args.width, font_size=args.font_size)
        output = Path(args.output)
        fmt = "png" if output.suffix.lower() == ".png" else "svg"
        if any(0x12000 <= ord(c) <= 0x1254F for c in args.text):
            render_tablet(renderer, args.text, fmt, args.title, str(output))
            print(f"Saved to {args.output}")
        else:
            result = CuneiScribe(renderer=renderer).transliterate_and_render(
                args.text, format=fmt, title=args.title, output_path=args.output, use_input_title=False,
            )
            for warning in result.warnings:
                print(warning, file=sys.stderr)
            if result.saved_path:
                print(f"Saved to {result.saved_path}")
            else:
                print("Fallback: no tablet rendered", file=sys.stderr)

    elif args.command == "translate":
        from cuneiscribe.models.translator import AkkadianTranslator, ModelSourceError
        if not args.model:
            p_trans.error('supply --model to translate. For lookup without weights, try cuneiscribe cuneiform "nūr-ili"')
        try:
            tr = AkkadianTranslator(args.model)
            print(tr.to_english(args.text) if args.to == "en" else tr.to_akkadian(args.text))
        except ModelSourceError as exc:
            p_trans.error(str(exc))

    elif args.command == "craft":
        from cuneiscribe.core import CuneiScribe
        from cuneiscribe.models.translator import ModelSourceError
        ext = Path(args.output).suffix.lower()
        fmt = "png" if ext == ".png" else "svg"
        try:
            tc = CuneiScribe(model_path=args.model)
            result = tc.craft(args.text, format=fmt, force_render=args.force,
                              output_path=args.output)
        except ModelSourceError as exc:
            p_craft.error(str(exc))

        if args.json:
            out = {
                "input": result.input_text,
                "type": result.input_type,
                "akkadian": result.akkadian,
                "cuneiform": result.cuneiform,
                "confidence": result.confidence,
                "warnings": result.warnings,
                "mode": result.mode,
                "suggestion": result.suggestion,
                "mapping_coverage": result.mapping_coverage,
                "validation_score": result.validation_score,
                "unknown": result.unknown,
                "saved_path": result.saved_path,
                "forced": result.forced,
            }
            print(json.dumps(out, ensure_ascii=False, indent=2))
        else:
            # 4-panel display
            print(f"Input:          {result.input_text}")
            print(f"Type:           {result.input_type}")
            print(f"Akkadian:       {result.akkadian}")
            print(f"Cuneiform:      {result.cuneiform}")
            for label, value in (("Validation score", result.validation_score),
                                 ("Mapping coverage", result.mapping_coverage)):
                display = "n/a" if value is None else f"{value:.2f}"
                print(f"{label}: {display}")
            print(f"Suggestion:     {result.suggestion}")
            if result.warnings:
                print("Warnings:", file=sys.stderr)
                for w in result.warnings:
                    print(f"  - {w}", file=sys.stderr)
            if result.saved_path:
                print(f"Saved to {result.saved_path}")
            else:
                print("(No tablet rendered)")

    elif args.command == "classify":
        from cuneiscribe.pipeline.classifier import classify
        result = classify(args.text)
        print(f"Type:       {result.input_type.value}")
        print(f"Confidence: {result.confidence:.2f}")
        print(f"Mode:       {result.suggested_mode}")
        if result.warnings:
            print("Warnings:")
            for w in result.warnings:
                print(f"  - {w}")

    elif args.command == "batch":
        import logging
        logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(name)s | %(message)s")
        from cuneiscribe.pipeline.batch import process_batch, read_input, write_output

        translator = None
        if args.model:
            from cuneiscribe.models.translator import AkkadianTranslator, ModelSourceError
            try:
                translator = AkkadianTranslator(args.model)
                translator.check_source()
            except ModelSourceError as exc:
                p_batch.error(str(exc))

        try:
            texts = read_input(args.input)
        except (ValueError, OSError) as exc:
            p_batch.error(str(exc))
        print(f"Read {len(texts)} items from {args.input}")

        results = process_batch(texts, translator=translator, direction=args.direction)
        write_output(results, args.output)

        # Print summary
        from collections import Counter
        statuses = Counter(r.get("status", "unknown") for r in results)
        print(f"Done: {dict(statuses)}")

    elif args.command == "info":
        from cuneiscribe.knowledge.cuneiform import CuneiformConverter
        conv = CuneiformConverter()
        info = conv.get_sign_info(args.sign)
        if info:
            print(f"Sign:      {info['transliteration']}")
            print(f"Cuneiform: {info['cuneiform']}")
            print(f"Unicode:   {info['unicode']}")
            if info["name"]:
                print(f"Name:      {info['name']}")
            if info["method"] in APPROXIMATE_METHODS:
                print(f"Caveat:    approximate lookup; {args.sign!r} is not in the table "
                      "and the sign index was dropped")
        else:
            print(f"Sign '{args.sign}' not found in database ({conv.num_signs} signs loaded)")

    elif args.command == "check-table":
        from cuneiscribe.knowledge.table_check import check_table, format_report
        try:
            report = check_table(args.table)
        except ValueError as exc:
            p_check.error(str(exc))
        print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else format_report(report))
        if report["problems"]:
            sys.exit(1)


if __name__ == "__main__":
    main()
