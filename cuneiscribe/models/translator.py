"""Neural machine translation: English <-> Akkadian transliteration."""

import importlib
import re
from pathlib import Path
from threading import Lock
from typing import List, Optional, Union

# torch and transformers take seconds to import and most of a gigabyte of memory.
# Sign lookup, rendering and gating never need them, so they are imported when a
# translator first needs them. The module attributes stay available for callers.
_LAZY = {
    "torch": ("torch", None),
    "AutoTokenizer": ("transformers", "AutoTokenizer"),
    "AutoModelForSeq2SeqLM": ("transformers", "AutoModelForSeq2SeqLM"),
}


def __getattr__(name):
    if name not in _LAZY:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module, attribute = _LAZY[name]
    value = importlib.import_module(module)
    return getattr(value, attribute) if attribute else value


class ModelSourceError(ValueError):
    """The caller must supply a usable local checkpoint or explicit Hub source."""


class AkkadianTranslator:
    """Bidirectional English <-> Akkadian translator using fine-tuned ByT5.

    Usage:
        translator = AkkadianTranslator("path/to/model")
        english = translator.to_english("šar-ru dan-nu")
        akkadian = translator.to_akkadian("The mighty king")
    """

    def __init__(self, model_path: Optional[Union[str, Path]] = None, device: Optional[str] = None):
        if not model_path or not str(model_path).strip():
            raise ModelSourceError("Supply model_path as a local checkpoint directory or hf://owner/repo[@revision]")
        self.model_path = model_path
        if device is None:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device = device
        self._model = None
        self._tokenizer = None
        self._load_lock = Lock()

    def _load(self):
        with self._load_lock:
            if self._model is not None:
                return
            source, options = self._resolve_source()
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
            try:
                tokenizer = AutoTokenizer.from_pretrained(source, **options)
                model = AutoModelForSeq2SeqLM.from_pretrained(source, **options)
            except (OSError, ValueError) as exc:
                raise ModelSourceError(f"Cannot load translation model {self.model_path!r}: {exc}") from exc
            model.to(self.device).eval()
            self._tokenizer, self._model = tokenizer, model

    def check_source(self) -> None:
        """Validate the model source now, without loading weights or using the network."""
        self._resolve_source()

    def _resolve_source(self):
        source = str(self.model_path)
        if source.startswith("hf://"):
            source, separator, revision = source.removeprefix("hf://").partition("@")
            if "/" not in source or (separator and not revision.strip()):
                raise ModelSourceError("Use hf://owner/repo or hf://owner/repo@revision")
            from huggingface_hub.utils import validate_repo_id
            try:
                validate_repo_id(source)
            except ValueError as exc:
                raise ModelSourceError(str(exc)) from exc
            # Transformers gives a local path precedence over an identical Hub repo ID.
            if Path(source).exists():
                raise ModelSourceError(f"A local path shadows Hub repository {source!r}. "
                                       "Select the Hub source from a different working directory.")
            options = {"revision": revision or None}
        else:
            directory = Path(source).expanduser()
            if not directory.is_dir():
                raise ModelSourceError(f"Expected a local checkpoint directory at {source!r}. "
                                       "To select a Hub repository, use hf://owner/repo.")
            source = str(directory.resolve())
            options = {"local_files_only": True}

        return source, options

    def _preprocess_akkadian(self, text: str) -> str:
        """Normalize Akkadian transliteration."""
        s = str(text).strip()
        s = re.sub(r"(\.{3,}|…+)", "<big_gap>", s)
        s = re.sub(r"(xx+|\s+x\s+)", "<gap>", s)
        s = re.sub(r"\s+", " ", s).strip()
        return s

    def to_english(self, akkadian: str, num_beams: int = 4, max_length: int = 512) -> str:
        """Translate Akkadian transliteration to English.

        Args:
            akkadian: Akkadian transliteration text
            num_beams: Beam search width
            max_length: Maximum output length

        Returns:
            English translation
        """
        self._load()
        source = f"translate Akkadian to English: {self._preprocess_akkadian(akkadian)}"
        return self._generate(source, num_beams, max_length)

    def to_akkadian(self, english: str, num_beams: int = 4, max_length: int = 512) -> str:
        """Translate English to Akkadian transliteration.

        Args:
            english: English text
            num_beams: Beam search width
            max_length: Maximum output length

        Returns:
            Akkadian transliteration
        """
        self._load()
        source = f"translate English to Akkadian: {english.strip()}"
        return self._generate(source, num_beams, max_length)

    def _generate(self, source: str, num_beams: int, max_length: int) -> str:
        import torch
        enc = self._tokenizer(
            source, return_tensors="pt", max_length=512, truncation=True
        ).to(self.device)
        with torch.no_grad():
            out = self._model.generate(
                **enc,
                max_new_tokens=max_length,
                num_beams=num_beams,
                length_penalty=1.3,
                early_stopping=True,
            )
        return self._tokenizer.decode(out[0], skip_special_tokens=True).strip()

    def translate_batch(
        self, texts: List[str], direction: str = "ak2en", batch_size: int = 8
    ) -> List[str]:
        """Translate a batch of texts.

        Args:
            texts: List of input texts
            direction: "ak2en" or "en2ak"
            batch_size: Batch size for inference

        Returns:
            List of translated texts
        """
        self._load()
        import torch
        results = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            if direction == "ak2en":
                prefix = "translate Akkadian to English: "
                batch = [prefix + self._preprocess_akkadian(t) for t in batch]
            else:
                prefix = "translate English to Akkadian: "
                batch = [prefix + t.strip() for t in batch]

            enc = self._tokenizer(
                batch, return_tensors="pt", max_length=512, truncation=True, padding=True
            ).to(self.device)
            with torch.no_grad():
                out = self._model.generate(
                    **enc, max_new_tokens=512, num_beams=4,
                    length_penalty=1.3, early_stopping=True,
                )
            decoded = self._tokenizer.batch_decode(out, skip_special_tokens=True)
            results.extend([d.strip() for d in decoded])
        return results
