"""Batch processing: CSV/JSONL input → structured output with logs."""

import csv
import json
import logging
import os
from pathlib import Path
from typing import List, Optional
from uuid import uuid4

from cuneiscribe.pipeline.gating import assess_transliteration, prepare_translation
from cuneiscribe.knowledge.cuneiform import CuneiformConverter

logger = logging.getLogger("cuneiscribe.batch")

_CSV_FIELDS = (
    "index", "input", "direction", "input_type", "mode", "classify_confidence",
    "classify_warnings", "english", "status", "akkadian", "valid", "validate_score",
    "validate_issues", "cuneiform", "suggestion", "warnings", "validation_score",
    "mapping_coverage", "unknown",
)


def process_batch(
    inputs: List[str],
    translator=None,
    converter: Optional[CuneiformConverter] = None,
    direction: str = "en2ak",
) -> List[dict]:
    """Process a batch of texts with full pipeline logging.

    Args:
        inputs: List of input texts
        translator: AkkadianTranslator instance (None = cuneiform-only mode)
        converter: CuneiformConverter instance
        direction: "en2ak" (English→Akkadian→cuneiform) or "ak2en" (Akkadian→English)

    Returns:
        List of result dicts with all intermediate layers
    """
    if converter is None:
        converter = CuneiformConverter()

    results = []
    stats = {"total": len(inputs), "eligible": 0, "fallback": 0, "rejected": 0, "skipped_no_model": 0}

    for i, text in enumerate(inputs):
        row = {"index": i, "input": text, "direction": direction}

        if direction == "en2ak":
            cls, decision = prepare_translation(text, translator, converter)
            row.update(
                input_type=cls.input_type.value, mode=cls.suggested_mode,
                classify_confidence=cls.confidence, classify_warnings=cls.warnings,
                status=decision.status, akkadian=decision.akkadian,
            )
            if decision.validation is not None:
                row.update(valid=decision.validation.valid, validate_score=decision.validation.score,
                           validate_issues=decision.validation.issues)
            row["cuneiform"] = decision.mapping.text if decision.suggestion != "fallback" else ""

        elif direction == "ak2en":
            if translator is not None:
                row["english"] = translator.to_english(text)
                row["status"] = "translated"
            else:
                row["english"] = ""
                row["status"] = "skipped_no_model"
            # The suggestion refers to the input signs. Preserve the translation and lookup text.
            decision = assess_transliteration(text, converter)
            row["cuneiform"] = decision.mapping.text

        else:
            results.append(row)
            continue

        row.update(
            suggestion=decision.suggestion, warnings=decision.warnings,
            validation_score=decision.validation.score if decision.validation is not None else None,
            mapping_coverage=decision.mapping.coverage if decision.mapping is not None else None,
            unknown=decision.mapping.unknown if decision.mapping is not None else None,
        )
        if decision.status in ("fallback", "rejected", "skipped_no_model"):
            stats[decision.status] += 1
        elif decision.suggestion != "fallback":
            stats["eligible"] += 1
        results.append(row)

    logger.info(
        f"Batch complete: {stats['total']} items, "
        f"{stats['eligible']} eligible for display, {stats['fallback']} fallback, "
        f"{stats['rejected']} rejected, {stats['skipped_no_model']} skipped (no model)"
    )
    return results


def read_input(path: str) -> List[str]:
    """Read input from CSV, JSONL or plain text (one item per line).

    Blank JSONL lines are skipped, a UTF-8 byte order mark is accepted and an
    empty CSV is an empty batch. A malformed JSONL line names its line number.
    """
    p = Path(path)
    texts = []
    if p.suffix == ".jsonl":
        with open(p, encoding="utf-8-sig") as f:
            for lineno, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except ValueError as exc:
                    raise ValueError(f"{p}:{lineno}: invalid JSON: {exc}") from exc
                if not isinstance(obj, dict):
                    raise ValueError(f"{p}:{lineno}: expected a JSON object with a 'text' or 'input' field")
                texts.append(obj.get("text", obj.get("input", "")))
    elif p.suffix == ".csv":
        with open(p, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                return []
            col = next((name for name in ["text", "input", "transliteration", "english"]
                        if name in reader.fieldnames), reader.fieldnames[0])
            for row in reader:
                texts.append(row[col])
    else:
        with open(p, encoding="utf-8-sig") as f:
            texts = [line.strip() for line in f if line.strip()]
    return texts


def _write_csv(results, stream):
    extra_fields = sorted({key for row in results for key in row}.difference(_CSV_FIELDS))
    writer = csv.DictWriter(stream, fieldnames=[*_CSV_FIELDS, *extra_fields])
    writer.writeheader()
    for row in results:
        writer.writerow({
            key: json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
            for key, value in row.items()
        })


def write_output(results: List[dict], path: str):
    """Atomically replace a CSV, JSONL, or JSON export after writing the full batch."""
    p = Path(path)
    try:
        previous_mode = p.stat().st_mode & 0o777
    except FileNotFoundError:
        previous_mode = None
    staged = p.with_name(f".cuneiscribe-{uuid4().hex}.tmp")
    # New exports follow the umask. Replacements stay private until the write completes.
    create_mode = 0o666 if previous_mode is None else 0o600
    fd = os.open(staged, os.O_CREAT | os.O_EXCL | os.O_WRONLY, create_mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            if p.suffix == ".csv":
                _write_csv(results, stream)
            elif p.suffix == ".jsonl":
                for row in results:
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            else:
                json.dump(results, stream, ensure_ascii=False, indent=2)
        if previous_mode is not None:
            staged.chmod(previous_mode)
        os.replace(staged, p)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    logger.info(f"Output written to {path} ({len(results)} rows)")
