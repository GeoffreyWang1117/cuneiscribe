"""Sign lookup, rendering and gating must not import torch or transformers.

Those take seconds to import and most of a gigabyte of memory, and only
translation needs them. Each check runs in a fresh interpreter, because the
test session itself has long since imported them.
"""

import os
import subprocess
import sys
import textwrap

HEAVY = ("torch", "transformers", "huggingface_hub")


def run(code, reference_table_path):
    env = dict(os.environ, CUNEISCRIBE_MAPPING_PATH=str(reference_table_path),
               PYTHONPATH=os.pathsep.join(path for path in sys.path if path))
    script = textwrap.dedent(code) + textwrap.dedent(f"""
        import sys
        print(",".join(m for m in {HEAVY!r} if m in sys.modules))
    """)
    done = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()[-1]


def test_lookup_render_and_gating_stay_light(reference_table_path):
    loaded = run("""
        from cuneiscribe import CuneiformConverter, CuneiScribe, TabletRenderer
        from cuneiscribe.pipeline.gating import assess_transliteration
        conv = CuneiformConverter()
        assert conv.to_cuneiform("LUGAL") == "𒈗"
        assess_transliteration("šar kiš-ša-ti", conv)
        assert "<svg" in TabletRenderer().render_svg(conv.to_cuneiform("šar"))
        CuneiScribe()
    """, reference_table_path)
    assert loaded == ""


def test_cli_lookup_commands_stay_light(reference_table_path):
    loaded = run(f"""
        import sys
        from cuneiscribe.interfaces import cli
        for argv in (["cuneiform", "LUGAL dan-nu"], ["cuneiform", "--reverse", "𒈗"],
                     ["info", "lugal"], ["check-table", {str(reference_table_path)!r}]):
            sys.argv = ["cuneiscribe", *argv]
            cli.main()
    """, reference_table_path)
    assert loaded == ""


def test_translator_imports_on_demand(reference_table_path, tmp_path):
    loaded = run(f"""
        from cuneiscribe.models.translator import AkkadianTranslator
        translator = AkkadianTranslator({str(tmp_path)!r}, device="cpu")
        translator.check_source()
    """, reference_table_path)
    assert loaded == ""
    # The names callers and tests patch are still reachable from the module.
    loaded = run("""
        from cuneiscribe.models import translator
        from transformers import AutoTokenizer
        assert translator.AutoTokenizer is AutoTokenizer
        assert translator.torch.__name__ == "torch"
        try:
            translator.no_such_name
        except AttributeError:
            pass
        else:
            raise AssertionError("unknown names must still raise AttributeError")
    """, reference_table_path)
    assert loaded.split(",")[:2] == ["torch", "transformers"]
