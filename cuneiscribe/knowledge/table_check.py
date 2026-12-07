"""Check a caller-supplied sign table for problems lookup cannot see.

The converter resolves one reading at a time. It cannot notice that two
spellings of the same reading (du3 / du₃, šá / ša₂) point to different signs,
that a key is not NFC and so never matches normalized input, or that the JSON
file repeats a key and the parser silently kept the last value. Those are
reported as problems. Placeholder outputs and the order of reverse lists are
reported as notes: the converter already handles them, but the table author
should know how.
"""

import json
import os
import unicodedata
from pathlib import Path
from typing import Optional

from cuneiscribe.knowledge import cuneiform
from cuneiscribe.knowledge.cuneiform import (
    CuneiformConverter,
    accent_to_index,
    index_spellings,
    is_glyph_string,
)

EXAMPLES = 10


def _load_with_duplicates(path: Path):
    duplicates = []

    def pairs_hook(pairs):
        seen = set()
        for key, _ in pairs:
            if key in seen:
                duplicates.append(key)
            seen.add(key)
        return dict(pairs)

    with path.open(encoding="utf-8") as stream:
        data = json.load(stream, object_pairs_hook=pairs_hook)
    return data, sorted(set(duplicates))


def _conflicts(forward: dict, spell, symmetric: bool) -> list:
    found = []
    for reading, output in forward.items():
        for other in spell(reading):
            # A symmetric relation (du3 <-> du₃) would report each pair twice.
            if other in forward and forward[other] != output and (not symmetric or other > reading):
                found.append({"readings": [reading, other], "outputs": [output, forward[other]]})
    return found


def check_table(mapping_path: Optional[str] = None) -> dict:
    """Report problems and notes for the table at mapping_path (or CUNEISCRIBE_MAPPING_PATH)."""
    # Same path resolution and validation errors as normal use.
    CuneiformConverter(mapping_path)
    path = Path(mapping_path or os.environ.get("CUNEISCRIBE_MAPPING_PATH")
                or Path(cuneiform.__file__).with_name("transliteration_mapping.json"))
    data, duplicates = _load_with_duplicates(path)
    forward = data.get("transliteration_to_unicode", {})
    reverse = data.get("unicode_to_transliteration", {})

    problems = {
        "duplicate_keys": duplicates,
        "non_nfc_keys": [key for key in forward if unicodedata.normalize("NFC", key) != key],
        "index_notation_conflicts": _conflicts(forward, index_spellings, symmetric=True),
        "accent_conflicts": _conflicts(
            forward, lambda reading: [i for i in [accent_to_index(reading)] if i is not None], symmetric=False),
    }
    placeholders = [[key, value] for key, value in forward.items() if not is_glyph_string(value)]
    lists = [[readings] if isinstance(readings, str) else readings for readings in reverse.values()]
    return {
        "path": str(path),
        "forward_entries": len(forward),
        "problems": {name: found for name, found in problems.items() if found},
        "notes": {
            "placeholders": {"count": len(placeholders), "examples": placeholders[:EXAMPLES]},
            "reverse": {
                "entries": len(reverse),
                # A sorted list carries no preference; the plain reverse output then
                # uses the sign-name rule (README, "reverse_candidates").
                "sorted": sum(readings == sorted(readings) for readings in lists),
                "non_glyph_keys": sum(not is_glyph_string(glyphs) for glyphs in reverse),
                # Without a reverse section the converter derives one from the forward table.
                "derived": not reverse,
            },
        },
    }


def format_report(report: dict) -> str:
    notes = report["notes"]
    reverse = notes["reverse"]
    lines = [f"Sign table: {report['path']}", f"{report['forward_entries']} readings"]
    if reverse["derived"]:
        lines.append("No reverse section: reverse lookup lists readings in forward-table order")
    else:
        lines.append(f"{reverse['entries']} reverse entries, {reverse['sorted']} in sorted order "
                     "(no stated preference: plain reverse output uses the sign-name rule)")
        if reverse["non_glyph_keys"]:
            lines.append(f"{reverse['non_glyph_keys']} reverse keys are not glyph strings and are ignored")
    placeholders = notes["placeholders"]
    if placeholders["count"]:
        shown = ", ".join(f"{key} -> {value!r}" for key, value in placeholders["examples"][:5])
        lines.append(f"{placeholders['count']} placeholder outputs count as unresolved, e.g. {shown}")
    if not report["problems"]:
        lines.append("No problems found.")
    for name, found in report["problems"].items():
        shown = "; ".join(" / ".join(item["readings"]) + " -> " + " / ".join(item["outputs"])
                          if isinstance(item, dict) else repr(item) for item in found[:5])
        lines.append(f"PROBLEM {name}: {len(found)}, e.g. {shown}")
    return "\n".join(lines)
