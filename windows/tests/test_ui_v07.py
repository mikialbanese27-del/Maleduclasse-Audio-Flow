"""v0.7 UI + durable avatar regression tests, non-destructive temp store."""
import sys
from pathlib import Path
from fastapi.testclient import TestClient


def test_avatar_roundtrip(tmp_path,monkeypatch):
    monkeypatch.setenv('MAF_DATA_DIR',str(tmp_path/'data'))
    monkeypatch.setenv('MAF_TESTING','1')
    for name in ('app','v2','mobile_first_api','sync_api'):
        sys.modules.pop(name,None)
    from app import app
    with TestClient(app) as client:
        pid=client.post('/api/v2/projects',json={'title':'Icon test'}).json()['project_id']
        cid=client.post('/api/v2/characters',json={'name':'Adele Rossi'}).json()['id']
        png=b'\x89PNG\r\n\x1a\n' + b'icon-only-test'
        result=client.post(f'/api/v2/characters/{cid}/avatar',files={'file':('avatar.png',png,'image/png')})
        assert result.status_code==200,result.text
        assert result.json()['avatar_url'].startswith('/api/v2/characters/'+cid+'/avatar?v=')
        assert client.get(f'/api/v2/characters/{cid}/avatar').content==png
        snapshot=client.get(f'/api/v2/projects/{pid}').json()
        assert snapshot['cast']['characters'][0]['avatar_url']
        rejected=client.post(f'/api/v2/characters/{cid}/avatar',files={'file':('evil.txt',b'not image','image/png')})
        assert rejected.status_code==415
        assert client.get(f'/api/v2/characters/{cid}/avatar').content==png


def test_desktop_ui_controls_are_present_and_deprecated_controls_absent():
    static=Path(__file__).resolve().parents[1]/'static'
    html=(static/'index.html').read_text()
    js=(static/'app.js').read_text()
    for name in ('characterQuickRail','insertCharacter','insertSfx','recordStart','toggleTimelineLibrary','addTrack','exportJson'):
        assert name in html+js
    assert 'id="createDemo"' not in html
    assert 'id="packageBtn"' not in html
    assert 'id="zoom"' not in html
    assert 'data-snippet="/sfx "' not in html
    assert 'function renderCharacterRail()' in js
    assert 'function openSfxPicker()' in js
    assert 'v.words} parole' not in js
