"""Regression checks for responsive timeline, waveform rendering and marquee selection."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]/'static'

def test_waveforms_disabled_as_requested_by_user():
    js=(ROOT/'app.js').read_text('utf8')
    assert '<canvas class="clip-real-wave"' not in js
    assert 'renderWaveforms(canvas)' not in js
    assert 'clip-avatar' in js


def test_marquee_only_from_blank_lane_and_preserves_clip_editing():
    js=(ROOT/'app.js').read_text('utf8')
    css=(ROOT/'style.css').read_text('utf8')
    assert "if(e.button!==0||state.view!=='timeline')return" in js
    assert "target.closest('.clip,.track-label,button,input,[draggable=true]')" in js
    assert "canvas.querySelectorAll('.clip[data-cid]')" in js
    assert "state.selected=selected" in js
    assert "pointercancel" in js
    assert 'timeline-marquee' in css
    assert 'onClipDown' in js and 'installMiddleMousePan' in js

def test_timeline_fills_window_and_busts_css_cache():
    css=(ROOT/'style.css').read_text('utf8')
    html=(ROOT/'index.html').read_text('utf8')
    assert '#view-timeline:not([hidden]){display:flex;flex-direction:column;width:100%;max-width:none' in css
    assert '#view-timeline #timelineScroller{flex:1 1 auto;width:100%' in css
    assert 'style.css?v=082' in html and 'app.js?v=082' in html
