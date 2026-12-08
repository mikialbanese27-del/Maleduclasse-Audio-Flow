"""Smoke checks for v0.7.5 desktop UI and middle-button navigation."""
from pathlib import Path
import re

STATIC=Path(__file__).resolve().parents[1]/'static'

def test_middle_button_pan_connected_without_disabling_zoom():
    text=(STATIC/'app.js').read_text('utf-8')
    assert text.count('installMiddleMousePan(){')==1
    assert "if(e.button!==1)return;" in text
    assert 'e.stopImmediatePropagation()' in text
    assert 'scroller.scrollLeft=pan.scrollX-(e.clientX-pan.x)' in text
    assert 'scroller.scrollTop=pan.scrollY-(e.clientY-pan.y)' in text
    assert 'pointerup' in text and 'pointercancel' in text
    assert "if(e.altKey){e.preventDefault();zoomAtPlayhead" in text

def test_mic_svg_has_no_white_canvas_and_keeps_listening_indicator():
    html=(STATIC/'index.html').read_text('utf-8')
    svg=(STATIC/'microphone_purple.svg').read_text('utf-8')
    js=(STATIC/'app.js').read_text('utf-8')
    assert 'id="dictateScript"' in html
    assert 'microphone_purple.svg' in html
    assert '<circle' in svg and 'fill="#6837c7"' in svg
    assert '<rect' in svg and '<path' in svg
    assert not re.search(r'<rect[^>]+(?:width="64"|width="100%")',svg)
    assert '.classList.add(\'listening\')' in js
    assert '.classList.remove(\'listening\')' in js

def test_theme_and_fresh_urls():
    html=(STATIC/'index.html').read_text('utf-8')
    css=(STATIC/'style.css').read_text('utf-8')
    assert any(f'style.css?v={v}' in html for v in ('077','078','079','080','081','082'))
    assert any(f'app.js?v={v}' in html for v in ('077','078','079','080','081','082'))
    assert '--maf-lime:#d0ff6a' in css
    assert '--maf-violet:#ad7bff' in css
    assert '.timeline-scroller.is-middle-panning' in css
