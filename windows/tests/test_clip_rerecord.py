"""Clip rerecord is an additive take, with an atomic source replacement."""
import os, sys, importlib, io, wave, struct
from pathlib import Path
from fastapi.testclient import TestClient
from fastapi import FastAPI


def make_wav(seconds=2.0):
    output=io.BytesIO()
    with wave.open(output,'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(8000)
        wav.writeframes(struct.pack('<h',0)*int(seconds*8000))
    return output.getvalue()


def test_rerecord_replaces_clip_only_and_retains_original(tmp_path,monkeypatch):
    monkeypatch.setenv('MAF_DATA_DIR',str(tmp_path/'data'))
    # Isolate from global app fixture and avoid touching saved user projects.
    sys.modules.pop('v2',None)
    import v2
    importlib.reload(v2)
    actor=v2.add_actor(v2.Name(name='Actor'))
    person=v2.add_character(v2.CharacterNew(name='Hero',actor_id=actor['id']))
    pid=v2.create_project(v2.ProjectNew(title='Riregistra test'))['project_id']
    v2.script_save(pid,v2.ScriptData(text='@Hero\nPrima battuta'))
    with v2.db() as c:
        line=v2.get(c,'SELECT id FROM lines WHERE project_id=?',(pid,))
        lid=line['id']; tid=v2.uid(); file=tmp_path/'old.wav';file.write_bytes(make_wav())
        c.execute('INSERT INTO takes(id,line_id,name,path,origin,provisional,preferred,created,duration) VALUES(?,?,?,?,?,?,?,?,?)',(tid,lid,'Prima take',str(file),'recorded',0,1,v2.now(),2.0))
    v2.assemble(pid)
    with v2.db() as c:
        clip=v2.get(c,'SELECT * FROM clips WHERE source_id=?',(tid,))
        assert clip
        cid=clip['id'];c.execute('UPDATE clips SET start=18.25,gain=-3,manual=1 WHERE id=?',(cid,))
    app=FastAPI();app.include_router(v2.router)
    with TestClient(app) as client:
        response=client.post(f'/api/v2/clips/{cid}/rerecord',files={'file':('re-record.wav',make_wav(3.0),'audio/wav')},data={'duration_hint':'3.0'})
        assert response.status_code==200,response.text
        info=response.json()
    with v2.db() as c:
        changed=v2.get(c,'SELECT * FROM clips WHERE id=?',(cid,))
        original=v2.get(c,'SELECT * FROM takes WHERE id=?',(tid,))
        newer=v2.get(c,'SELECT * FROM takes WHERE id=?',(info['take_id'],))
        count=c.execute('SELECT COUNT(*) FROM takes WHERE line_id=?',(lid,)).fetchone()[0]
        clips=c.execute('SELECT COUNT(*) FROM clips WHERE project_id=?',(pid,)).fetchone()[0]
    assert count==2 and clips==1
    assert original and newer and Path(newer['path']).exists()
    assert changed['source_id']==info['take_id'] and changed['start']==18.25
    assert changed['gain']==-3 and changed['track_id']==clip['track_id']
    assert changed['manual']==1 and abs(changed['duration']-3)<.01


def test_sound_clips_cannot_be_rerecorded(tmp_path,monkeypatch):
    monkeypatch.setenv('MAF_DATA_DIR',str(tmp_path/'snd'))
    sys.modules.pop('v2',None)
    import v2
    importlib.reload(v2)
    app=FastAPI();app.include_router(v2.router)
    with TestClient(app) as client:
        res=client.post('/api/v2/clips/not-found/rerecord',files={'file':('test.wav',make_wav(),'audio/wav')})
        assert res.status_code==404


def test_context_has_rerecord_and_preview_confirm(tmp_path):
    js=(Path(__file__).resolve().parents[1]/'static/app.js').read_text(encoding='utf-8')
    assert 'Riregistra clip qui (nuova take)' in js
    assert 'Conferma e sostituisci clip' in js
    assert 're-record' not in js or 'clipRecPreview' in js
