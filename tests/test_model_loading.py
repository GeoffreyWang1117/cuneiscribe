"""Exercise one shared translator through both public translation directions."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import Mock

import pytest

from cuneiscribe.models.translator import (
    AkkadianTranslator, AutoModelForSeq2SeqLM, AutoTokenizer, ModelSourceError,
)


def test_concurrent_cold_start(monkeypatch, tmp_path):
    translator = AkkadianTranslator(tmp_path, device="cpu")
    loading = Event()
    contending = Event()
    generating = Barrier(2, timeout=5)
    tokenizer = object()
    model = Mock()
    model.to.return_value = model

    # Observe the second request arriving while the first still holds the real lock.
    lock = translator._load_lock

    class ObservedLock:
        def __enter__(self):
            if lock.locked():
                contending.set()
            return lock.__enter__()

        def __exit__(self, *exc):
            return lock.__exit__(*exc)

    monkeypatch.setattr(translator, "_load_lock", ObservedLock())

    def build_tokenizer(*args, **kwargs):
        loading.set()
        assert contending.wait(5)
        return tokenizer

    def evaluate():
        assert (translator._tokenizer, translator._model) == (None, None)
        return model

    def generate(source, *args):
        assert (translator._tokenizer, translator._model) == (tokenizer, model)
        model.eval.assert_called_once()
        generating.wait()  # Both requests can infer concurrently after publication.
        return source

    model.eval.side_effect = evaluate
    tokenizer_factory = Mock(side_effect=build_tokenizer)
    model_factory = Mock(return_value=model)
    monkeypatch.setattr(AutoTokenizer, "from_pretrained", tokenizer_factory)
    monkeypatch.setattr(AutoModelForSeq2SeqLM, "from_pretrained", model_factory)
    monkeypatch.setattr(translator, "_generate", generate)

    with ThreadPoolExecutor(max_workers=2) as pool:
        forward = pool.submit(translator.to_akkadian, "The king")
        assert loading.wait(5)
        reverse = pool.submit(translator.to_english, "LUGAL")
        assert forward.result(timeout=10) == "translate English to Akkadian: The king"
        assert reverse.result(timeout=10) == "translate Akkadian to English: LUGAL"
    tokenizer_factory.assert_called_once()
    model_factory.assert_called_once()
    model.to.assert_called_once_with("cpu")
    model.eval.assert_called_once()


@pytest.mark.parametrize("failure", ["tokenizer", "model", "to", "eval"])
def test_failed_cold_start_can_retry(monkeypatch, tmp_path, failure):
    translator = AkkadianTranslator(tmp_path, device="cpu")
    tokenizer = Mock()
    model = Mock()
    model.to.return_value = model
    tokenizer_factory = Mock(return_value=tokenizer)
    model_factory = Mock(return_value=model)
    monkeypatch.setattr(AutoTokenizer, "from_pretrained", tokenizer_factory)
    monkeypatch.setattr(AutoModelForSeq2SeqLM, "from_pretrained", model_factory)
    generate = Mock(return_value="translated")
    monkeypatch.setattr(translator, "_generate", generate)

    stage = {"tokenizer": tokenizer_factory, "model": model_factory, "to": model.to, "eval": model.eval}[failure]
    load_error = failure in ("tokenizer", "model")
    stage.side_effect = OSError("test failure") if load_error else RuntimeError("test failure")
    with pytest.raises(ModelSourceError if load_error else RuntimeError, match="test failure"):
        translator.to_english("LUGAL")
    generate.assert_not_called()
    assert (translator._tokenizer, translator._model) == (None, None)

    stage.side_effect = None
    assert translator.to_akkadian("The king") == translator.to_english("LUGAL") == "translated"
    assert (translator._tokenizer, translator._model) == (tokenizer, model)
    assert tokenizer_factory.call_count == 2
    assert model_factory.call_count == (1 if failure == "tokenizer" else 2)
    assert model.to.call_count == (1 if load_error else 2)
    assert model.eval.call_count == (2 if failure == "eval" else 1)
