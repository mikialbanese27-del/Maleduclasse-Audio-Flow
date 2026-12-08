"""Drag Explorer audio onto a free point of any track; preserve other clip edits."""
import io, os, sys, importlib, wave
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient

def wav_bytes(seconds=1.25):
    out=io.BytesIO()
    with wave.open(out,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000)
        w.writeframes(b'\x00\x00'*int(seconds*8000))
    return out.getvalue()

def test_external_audio_added_to_any_lane_and_persisted(tmp_path,monkeypatch):
    monkeypatch.setenv('MAF_DATA_DIR',str(tmp_path/'studio'))
    sys.modules.pop('v2',None)
    import v2
    importlib.reload(v2)
    pid=v2.create_project(v2.ProjectNew(title='Test audio trascinato'))['project_id']
    snapshot=v2.project(pid)
    lanes=snapshot['tracks']
    assert lanes
    assert any(t['kind']=='voice' for t in lanes)
    app=FastAPI();app.include_router(v2.router)
    with TestClient(app) as client:
        for idx,track in enumerate(lanes[:3]):
            pos=8.25+idx*2
            response=client.post(f'/api/v2/projects/{pid}/clips/import',
                files={'file':(f'Audio esterno {idx}.wav',wav_bytes(1.25),'audio/wav')},
                data={'track_id':track['id'],'start':str(pos)})
            assert response.status_code==200,response.text
            data=response.json()
            assert data['track_id']==track['id'] and data['start']==pos
            assert abs(data['duration']-1.25)<.05
            with v2.db() as c:
                clip=v2.get(c,'SELECT * FROM clips WHERE id=?',(data['clip_id'],))
                sound=v2.get(c,'SELECT * FROM sounds WHERE id=?',(data['source_id'],))
            assert clip['track_id']==track['id'] and clip['manual']==1
            assert clip['source_type']=='sound' and clip['start']==pos
            assert Path(sound['path']).exists()
            # External file can disappear: a private persisted copy is used.
            assert Path(sound['path']).parent.name=='library'

def test_invalid_track_or_extension_has_no_side_effect(tmp_path,monkeypatch):
    monkeypatch.setenv('MAF_DATA_DIR',str(tmp_path/'studio'))
    sys.modules.pop('v2',None)
    import v2
    importlib.reload(v2)
    pid=v2.create_project(v2.ProjectNew(title='Test input'))['project_id']
    track=v2.project(pid)['tracks'][0]['id']
    app=FastAPI();app.include_router(v2.router)
    with TestClient(app) as client:
        wrong=client.post(f'/api/v2/projects/{pid}/clips/import',files={'file':('bad.wav',wav_bytes(),'audio/wav')},data={'track_id':'invalid','start':'1'})
        assert wrong.status_code==400
        ext=client.post(f'/api/v2/projects/{pid}/clips/import',files={'file':('bad.exe',b'not audio','application/octet-stream')},data={'track_id':track,'start':'1'})
        assert ext.status_code==400
        negative=client.post(f'/api/v2/projects/{pid}/clips/import',files={'file':('a.wav',wav_bytes(),'audio/wav')},data={'track_id':track,'start':'-2'})
        assert negative.status_code==400
    with v2.db() as c:
        assert c.execute('SELECT COUNT(*) FROM sounds').fetchone()[0]==0
        assert c.execute('SELECT COUNT(*) FROM clips').fetchone()[0]==0

def test_ui_has_native_file_drop_and_no_clip_waveforms():
    js=(Path(__file__).resolve().parents[1]/'static/app.js').read_text('utf8')
    assert 'dataTransfer?.files' in js
    assert "form.append('track_id',tid)" in js
    assert "form.append('start',String(position))" in js
    assert "clips/import" in js
    assert 'file-drop-target' in js
    assert '<canvas class="clip-real-wave"' not in js
    assert 'renderWaveforms(canvas)' not in js
    assert 'installTimelineMarquee()' in js
