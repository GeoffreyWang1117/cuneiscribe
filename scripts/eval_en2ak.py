#!/usr/bin/env python3
"""En→Ak evaluation on Akkademia validation set.

By default the output JSON keeps the first 50 predictions; --save_all keeps
every prediction so scripts/coverage_report.py can measure sign coverage on the
whole split. --device cpu runs without a GPU (slow; meant for --limit checks).
"""
import argparse
import json
import re
from pathlib import Path

import torch
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
from tqdm.auto import tqdm
import sacrebleu

_V2 = re.compile(r"([aAeEiIuU])(?:2|₂)")
_V3 = re.compile(r"([aAeEiIuU])(?:3|₃)")
_ACUTE = str.maketrans({"a": "á", "e": "é", "i": "í", "u": "ú",
                         "A": "Á", "E": "É", "I": "Í", "U": "Ú"})
_GRAVE = str.maketrans({"a": "à", "e": "è", "i": "ì", "u": "ù",
                         "A": "À", "E": "È", "I": "Ì", "U": "Ù"})
_GAP_BIG = re.compile(r"(\.{3,}|…+|……)")
_GAP_SMALL = re.compile(r"(xx+|\s+x\s+)")


def normalize_tr(s: str) -> str:
    s = s.strip()
    s = s.replace("sz", "š").replace("SZ", "Š")
    s = s.replace("s,", "ṣ").replace("S,", "Ṣ")
    s = s.replace("t,", "ṭ").replace("T,", "Ṭ")
    s = _V2.sub(lambda m: m.group(1).translate(_ACUTE), s)
    s = _V3.sub(lambda m: m.group(1).translate(_GRAVE), s)
    s = _GAP_BIG.sub("<big_gap>", s)
    s = _GAP_SMALL.sub("<gap>", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--data_dir", required=True)
    ap.add_argument("--split", default="valid", choices=["valid", "test"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--batch_size", type=int, default=8)
    ap.add_argument("--max_input", type=int, default=512)
    ap.add_argument("--max_new_tokens", type=int, default=384)
    ap.add_argument("--num_beams", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--save_all", action="store_true", help="Keep every prediction, not the first 50")
    ap.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    src_lines = (data_dir / f"{args.split}.en").read_text(encoding="utf-8").splitlines()
    tgt_lines = (data_dir / f"{args.split}.tr").read_text(encoding="utf-8").splitlines()
    assert len(src_lines) == len(tgt_lines)
    if args.limit:
        src_lines = src_lines[:args.limit]
        tgt_lines = tgt_lines[:args.limit]

    # Drop empty pairs (keeps eval honest)
    pairs = [(s.strip(), normalize_tr(t)) for s, t in zip(src_lines, tgt_lines) if s.strip() and t.strip()]
    src_lines = [p[0] for p in pairs]
    tgt_lines = [p[1] for p in pairs]
    print(f"Eval samples: {len(src_lines)}")

    device = args.device if args.device != "auto" else ("cuda" if torch.cuda.is_available() else "cpu")
    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForSeq2SeqLM.from_pretrained(args.model, torch_dtype=torch.bfloat16).to(device)
    model.eval()

    inputs = [f"translate English to Akkadian: {s}" for s in src_lines]
    preds = []
    with torch.inference_mode():
        for i in tqdm(range(0, len(inputs), args.batch_size)):
            batch = inputs[i:i+args.batch_size]
            enc = tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=args.max_input).to(device)
            out = model.generate(
                **enc,
                max_new_tokens=args.max_new_tokens,
                num_beams=args.num_beams,
                length_penalty=1.0,
                early_stopping=True,
                repetition_penalty=1.1,
            )
            decoded = tok.batch_decode(out, skip_special_tokens=True)
            preds.extend(decoded)

    # Same settings as corpus_bleu / corpus_chrf(word_order=2); the metric objects
    # also give the signature, which the score objects do not carry.
    bleu_metric = sacrebleu.metrics.BLEU()
    chrf_metric = sacrebleu.metrics.CHRF(word_order=2)
    bleu = bleu_metric.corpus_score(preds, [tgt_lines])
    chrf = chrf_metric.corpus_score(preds, [tgt_lines])
    print(f"BLEU:    {bleu.score:.2f}")
    print(f"chrF++:  {chrf.score:.2f}")

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({
        "n": len(src_lines),
        "bleu": bleu.score,
        "chrf": chrf.score,
        "bleu_signature": str(bleu_metric.get_signature()),
        "chrf_signature": str(chrf_metric.get_signature()),
        "settings": {"model": args.model, "split": args.split, "limit": args.limit,
                     "num_beams": args.num_beams, "max_input": args.max_input,
                     "max_new_tokens": args.max_new_tokens, "batch_size": args.batch_size,
                     "device": device},
        "predictions": preds if args.save_all else preds[:50],
        "references": tgt_lines if args.save_all else tgt_lines[:50],
        "sources": src_lines if args.save_all else src_lines[:50],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
