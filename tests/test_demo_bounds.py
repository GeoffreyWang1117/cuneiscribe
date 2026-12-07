"""Exercise the registered Web callbacks, including the real SVG serializer."""

from xml.etree import ElementTree as ET

import pytest

from cuneiscribe import AkkadianTranslator, CuneiformConverter
from cuneiscribe.interfaces import renderer
from cuneiscribe.pipeline import gating


SVG = "{http://www.w3.org/2000/svg}"
BUTTONS = ["Convert", "Craft Tablet", "Translate"]
AKKADIAN = "{d}a <gap>"


def forbidden(*args, **kwargs):
    pytest.fail("Rejected request reached a downstream operation")


def check_rejection(button, result, reason):
    if button == "Convert":
        glyphs, image, status, warning = result
        assert (glyphs, image) == ("", "")
    elif button == "Craft Tablet":
        translation, glyphs, image, warning, status = result
        assert (translation, glyphs, image) == ("", "", "")
    else:
        assert reason in result.lower()
        return
    assert "reject" in status.lower()
    assert reason in warning.lower()


@pytest.mark.parametrize("button", BUTTONS)
def test_input_at_limit(monkeypatch, registered_callbacks, button):
    source = ("The king" if button == "Craft Tablet" else AKKADIAN).rjust(2000)

    def translate(self, text):
        assert text == source
        return "the king" if button == "Translate" else AKKADIAN

    monkeypatch.setattr(AkkadianTranslator, "to_english", translate)
    monkeypatch.setattr(AkkadianTranslator, "to_akkadian", translate)
    callback, panels = registered_callbacks[button]
    result = callback(source)
    if button == "Translate":
        assert panels == 1 and result == "the king"
    else:
        assert len(result) == panels
        glyphs, image = result[:2] if button == "Convert" else result[1:3]
        assert glyphs == "𒀀 …"
        assert ET.fromstring(image).find(SVG + "text").text == glyphs


@pytest.mark.parametrize("button", BUTTONS)
@pytest.mark.parametrize("source,reason", [("a".rjust(2001), "2000"), ("a\x00b", "xml")],
                         ids=["over-limit", "invalid-xml"])
def test_invalid_input_stops_before_work(monkeypatch, registered_callbacks, button, source, reason):
    monkeypatch.setattr(gating, "classify", forbidden)
    monkeypatch.setattr(CuneiformConverter, "convert_detailed", forbidden)
    monkeypatch.setattr(AkkadianTranslator, "to_akkadian", forbidden)
    monkeypatch.setattr(AkkadianTranslator, "to_english", forbidden)
    monkeypatch.setattr(renderer.TabletRenderer, "render_svg", forbidden)
    callback, _ = registered_callbacks[button]
    check_rejection(button, callback(source), reason)


@pytest.mark.parametrize("button", ["Convert", "Craft Tablet"])
@pytest.mark.parametrize("bound", ["characters", "lines"])
@pytest.mark.parametrize("extra", [0, 1], ids=["at-limit", "over-limit"])
def test_mapped_tablet_bounds(monkeypatch, registered_callbacks, button, bound, extra):
    if bound == "characters":
        # The brackets around one unknown reading expand the mapped output.
        transliteration = "a " + "q" * (1996 + extra)
        expected = "𒀀 [" + "q" * (1996 + extra) + "]"
        assert len(expected) == 2000 + extra
        reason = "2000"
    else:
        # Six two-glyph words fit in the demo renderer's 18-character line.
        transliteration = " ".join(["a-na"] * (6 * 40 + extra))
        reason = "40"
    if extra:
        monkeypatch.setattr(renderer.svgwrite, "Drawing", forbidden)
    monkeypatch.setattr(AkkadianTranslator, "to_akkadian", lambda self, text: transliteration)
    callback, _ = registered_callbacks[button]
    result = callback(transliteration if button == "Convert" else "The king " * 50)
    if extra:
        check_rejection(button, result, reason)
    else:
        glyphs, image = result[:2] if button == "Convert" else result[1:3]
        root = ET.fromstring(image)
        if bound == "characters":
            assert glyphs == expected
        else:
            assert len(root.findall(SVG + "line")) == 40


@pytest.mark.parametrize("button", ["Craft Tablet", "Translate"])
@pytest.mark.parametrize("output,reason", [("a" * 2001, "2000"), ("q\x00z", "xml")],
                         ids=["over-limit", "invalid-xml"])
def test_invalid_translation(monkeypatch, registered_callbacks, button, output, reason):
    monkeypatch.setattr(AkkadianTranslator, "to_akkadian", lambda self, text: output)
    monkeypatch.setattr(AkkadianTranslator, "to_english", lambda self, text: output)
    monkeypatch.setattr(CuneiformConverter, "convert_detailed", forbidden)
    callback, _ = registered_callbacks[button]
    check_rejection(button, callback("a"), reason)


def test_generated_translation_at_limit(monkeypatch, registered_callbacks):
    english = "𒀀" * 2000
    monkeypatch.setattr(AkkadianTranslator, "to_english", lambda self, text: english)
    translate, _ = registered_callbacks["Translate"]
    assert translate(AKKADIAN) == english

    akkadian = AKKADIAN.rjust(2000)
    monkeypatch.setattr(AkkadianTranslator, "to_akkadian", lambda self, text: akkadian)
    craft, _ = registered_callbacks["Craft Tablet"]
    translation, glyphs, image, _, _ = craft("The king")
    assert (translation, glyphs) == (akkadian, "𒀀 …")
    assert ET.fromstring(image).find(SVG + "text").text == glyphs


def test_svg_preserves_literal_body_and_caption(registered_callbacks):
    convert, _ = registered_callbacks["Convert"]
    source = 'a <note>&"x"'
    glyphs, image, _, _ = convert(source)
    root = ET.fromstring(image)
    control = ET.fromstring(convert("a qzzzz")[1])
    assert glyphs == '𒀀 [<note>&"x"]'
    assert list(root.itertext()) == [glyphs, "[approximate] " + source]
    assert [node.text for node in root.findall(SVG + "text")] == list(root.itertext())
    assert {node.tag for node in root.iter()} == {SVG + tag for tag in ("svg", "defs", "rect", "line", "text")}
    assert [(n.tag, n.attrib) for n in root.iter()] == [(n.tag, n.attrib) for n in control.iter()]
