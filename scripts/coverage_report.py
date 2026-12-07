#!/usr/bin/env python3
"""Sign coverage and display decisions for transliterations in an eval JSON (CPU only).

Reads the output of scripts/eval_en2ak.py (run it with --save_all to cover the
whole split) and reports, per field, how many lookup units the sign table
resolves, by which method, which readings stay unknown, and what the display
decision would be. No model is loaded.

    python scripts/coverage_report.py EVAL.json [--mapping TABLE.json] [--json OUT.json]
"""

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

from cuneiscribe.knowledge.cuneiform import CuneiformConverter
from cuneiscribe.pipeline.gating import assess_transliteration


def report(texts, converter, top=10):
    matched = total = fully = 0
    methods, unknown, decisions = Counter(), Counter(), Counter()
    for text in texts:
        mapping = converter.convert_detailed(text)
        matched += mapping.matched
        total += mapping.total
        fully += mapping.total > 0 and mapping.matched == mapping.total
        methods.update(unit.method for unit in mapping.units)
        unknown.update(mapping.unknown)
        decisions[assess_transliteration(text, converter).suggestion] += 1
    return {
        "n": len(texts),
        "matched": matched,
        "total": total,
        "coverage": round(matched / total, 4) if total else None,
        "fully_mapped": fully,
        "methods": dict(methods.most_common()),
        "decisions": dict(decisions.most_common()),
        "top_unknown": unknown.most_common(top),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("eval_json", type=Path)
    ap.add_argument("--mapping", default=os.environ.get("CUNEISCRIBE_MAPPING_PATH"),
                    help="Sign table (default: $CUNEISCRIBE_MAPPING_PATH)")
    ap.add_argument("--fields", nargs="+", default=["predictions", "references"])
    ap.add_argument("--json", type=Path, help="Also write the report as JSON")
    args = ap.parse_args(argv)
    if not args.mapping:
        ap.error("pass --mapping or set CUNEISCRIBE_MAPPING_PATH")

    data = json.loads(args.eval_json.read_text(encoding="utf-8"))
    converter = CuneiformConverter(mapping_path=args.mapping)
    result = {"eval_json": str(args.eval_json), "mapping": str(args.mapping),
              "eval_n": data.get("n"), "fields": {}}
    for name in args.fields:
        if name not in data:
            ap.error(f"{args.eval_json} has no field {name!r}")
        result["fields"][name] = report(data[name], converter)

    for name, r in result["fields"].items():
        print(f"{name}: {r['n']} texts, coverage {r['matched']}/{r['total']} = {r['coverage']}, "
              f"fully mapped {r['fully_mapped']}")
        print(f"  methods:   {r['methods']}")
        print(f"  decisions: {r['decisions']}")
        print(f"  unknown:   {r['top_unknown']}")
    if data.get("n") and any(r["n"] < data["n"] for r in result["fields"].values()):
        print(f"Note: the file holds {min(r['n'] for r in result['fields'].values())} of {data['n']} "
              "evaluated texts; rerun eval_en2ak.py with --save_all for the whole split.", file=sys.stderr)
    if args.json:
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    main()
