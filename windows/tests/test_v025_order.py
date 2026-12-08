from fastapi.testclient import TestClient
from app import app


def test_track_order_existing_and_new():
    with TestClient(app) as client:
        pid = client.post('/api/v2/projects',json={'title':'v025 Order Test'}).json()['project_id']
        def kinds():
            return [x['kind'] for x in client.get(f'/api/v2/projects/{pid}').json()['tracks']]
        assert kinds()==['voice','temp','sfx','ambient','music']
        for k in ['music','voice','sfx','ambient','temp']:
            r=client.post(f'/api/v2/projects/{pid}/tracks',json={'kind':k})
            assert r.status_code==200
        assert kinds()==['voice','voice','temp','temp','sfx','sfx','ambient','ambient','music','music']


def test_sound_seeker_has_no_waveforms():
    from pathlib import Path
    js=(Path(__file__).resolve().parents[1]/'static/app.js').read_text(encoding='utf-8')
    assert 'data-seek-sound=' in js
    assert 'connectSoundSeek' in js
    start=js.index('function renderSounds()')
    end=js.index('function sourceDuration(',start)
    assert 'data-wave="sound:' not in js[start:end]
