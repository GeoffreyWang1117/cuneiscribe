"""Shared source-test fixtures."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


REFERENCE_TABLE = Path(__file__).resolve().parents[1] / "knowledge/sign_tables/transliteration_mapping.json"


@pytest.fixture(scope="session")
def reference_table_path():
    if REFERENCE_TABLE.is_file():
        return REFERENCE_TABLE
    # The unpacked sdist uses the same fixture supplied from outside the archive.
    if not os.environ.get("CUNEISCRIBE_MAPPING_PATH"):
        pytest.fail("Set CUNEISCRIBE_MAPPING_PATH to the repository reference table for these contract tests")
    return Path(os.environ["CUNEISCRIBE_MAPPING_PATH"]).resolve()


@pytest.fixture(autouse=True)
def configure_source_table(monkeypatch):
    if REFERENCE_TABLE.is_file():
        monkeypatch.setenv("CUNEISCRIBE_MAPPING_PATH", str(REFERENCE_TABLE))


@pytest.fixture
def registered_callbacks(monkeypatch):
    """Capture functions actually bound to buttons without starting a Gradio server."""
    from cuneiscribe.interfaces import demo

    callbacks = {}

    class Component:
        def __init__(self, label=None, **kwargs):
            self.label = label

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def click(self, fn, inputs, outputs):
            callbacks[self.label] = (fn, len(outputs))

    components = "Blocks Tabs TabItem Row Column Markdown Button HTML Textbox Examples".split()
    gr = SimpleNamespace(**dict.fromkeys(components, Component), themes=SimpleNamespace(Soft=object))
    monkeypatch.setitem(sys.modules, "gradio", gr)
    demo.create_demo(model_path="stub")
    return callbacks
