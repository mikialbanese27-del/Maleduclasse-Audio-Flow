import os, io, tempfile, wave, math, struct
from pathlib import Path

def generate_wav(t=.32):
    b=io.BytesIO()
    with wave.open(b,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000)
        w.writeframes(b''.join(struct.pack('<h',int(11000*math.sin(2*math.pi*440*i/16000))) for i in range(int(16000*t))))
    return b.getvalue()

def test_main_flow(tmp_path,monkeypatch):
    monkeypatch.setenv('MAF_DATA_DIR',str(tmp_path/'data'))
    monkeypatch.setenv('MALE2_DATA_DIR',str(tmp_path/'old'))
    from fastapi.testclient import TestClient
    from app import app
    with TestClient(app) as c:
        project=c.post('/api/v2/projects',json={'title':'Episodio 01'});assert project.status_code==200,project.text
        pid=project.json()['project_id']
        aid=c.post('/api/v2/actors',json={'name':'Marco'}).json()['id']
        cid=c.post('/api/v2/characters',json={'name':'Professore','actor_id':aid}).json()['id']
        doc='/scena Aula\n\n@Professore\nCiao classe!\n\n/pausa 0.25\n\n@Professore\nInterroghiamo?\n\n/sfx campanella'
        check=c.post(f'/api/v2/projects/{pid}/script/preview',json={'text':doc});assert check.status_code==200,check.text
        saved=c.post(f'/api/v2/projects/{pid}/script/save',json={'text':doc,'expected_revision':0});assert saved.status_code==200,saved.text
        snap=c.get(f'/api/v2/projects/{pid}').json();assert len(snap['lines'])==2
        l=snap['lines'][0];lid=l['id']
        wav=generate_wav(.7)
        t=c.post(f'/api/v2/lines/{lid}/takes',files={'file':('real.wav',wav,'audio/wav')},data={'origin':'recorded','provisional':'false'});assert t.status_code==200,t.text
        tid=t.json()['take_id']
        setpref=c.patch(f'/api/v2/takes/{tid}/preferred',json={'preferred':True});assert setpref.status_code==200
        # Library sound stored in source file and associated with tag; script symbol can be resolved later.
        audio=tmp_path/'chime.wav';audio.write_bytes(generate_wav(.9))
        sound=c.post('/api/v2/sounds',json={'name':'Campanella','kind':'sfx','tag':'campanella','path':str(audio)});assert sound.status_code==200,sound.text
        ass=c.post(f'/api/v2/projects/{pid}/assemble');assert ass.status_code==200,ass.text
        snap=c.get(f'/api/v2/projects/{pid}').json();assert len(snap['clips'])==2,snap['clips']
        cl=next(x for x in snap['clips'] if x['source_type']=='take')
        r=c.patch('/api/v2/clips/'+cl['id'],json={'start':3.,'gain':-4.5,'fade_in':.1,'fade_out':.1,'speed':1.2,'duration':.45});assert r.status_code==200,r.text
        r=c.post('/api/v2/clips/'+cl['id']+'/split',json={'position':3.2});assert r.status_code==200,r.text
        again=c.post(f'/api/v2/projects/{pid}/assemble');assert again.status_code==200,again.text
        assert again.json()['inserted']==0
        wavexport=c.get(f'/api/v2/projects/{pid}/export/wav');assert wavexport.status_code==200,wavexport.text[:200] if wavexport.status_code!=200 else ''
        assert wavexport.content[:4]==b'RIFF'
        # Text changes retain take but remove clips for that dialogue; do not move other audio.
        newer=doc.replace('Ciao classe!','Ciao ragazzi!')
        preview=c.post(f'/api/v2/projects/{pid}/script/preview',json={'text':newer});assert preview.status_code==200
        r=c.post(f'/api/v2/projects/{pid}/script/save',json={'text':newer,'expected_revision':1});assert r.status_code==200,r.text
        snap=c.get(f'/api/v2/projects/{pid}').json();assert snap['lines'][0]['id']==lid
        assert len(snap['lines'][0]['takes'])==1
        assert not any(q['source_type']=='take' for q in snap['clips'])
        assert len([q for q in snap['clips'] if q['source_type']=='sound'])==1
        assert c.get(f'/api/v2/projects/{pid}/package').status_code==200

def test_script_validation_and_cast(tmp_path,monkeypatch):
    # Uses same initialized module; isolates project data by unique name.
    from fastapi.testclient import TestClient
    from app import app
    with TestClient(app) as c:
        pid=c.post('/api/v2/projects',json={'title':'Validation test'}).json()['project_id']
        raw='@PERSONAGGIO_INESISTENTE\nQuesto non deve diventare una battuta\n\n/pausa NON_VALIDO\n\n/sfx tag_assente'
        v=c.post(f'/api/v2/projects/{pid}/script/preview',json={'text':raw}).json()
        assert any(x['level']=='error' for x in v['issues'])
        saved=c.post(f'/api/v2/projects/{pid}/script/save',json={'text':raw,'expected_revision':0})
        assert saved.status_code==200
        assert len(c.get(f'/api/v2/projects/{pid}').json()['lines'])==0

def test_late_recording_returns_to_script_slot(tmp_path):
    from fastapi.testclient import TestClient
    from app import app
    with TestClient(app) as c:
        pid=c.post('/api/v2/projects',json={'title':'Late recording demo'}).json()['project_id']
        aid=c.post('/api/v2/actors',json={'name':'Doppiatore Late'}).json()['id']
        c.post('/api/v2/characters',json={'name':'Personaggio Late','actor_id':aid})
        text='/scena AULA\n\n@Personaggio Late\nPrima battuta.\n\n@Personaggio Late\nSeconda battuta.'
        r=c.post(f'/api/v2/projects/{pid}/script/save',json={'text':text,'expected_revision':0});assert r.status_code==200,r.text
        lines=c.get(f'/api/v2/projects/{pid}').json()['lines']
        second=lines[1]['id'];first=lines[0]['id']
        raw=generate_wav(.35)
        c.post(f'/api/v2/lines/{second}/takes',files={'file':('second.wav',raw,'audio/wav')})
        c.post(f'/api/v2/projects/{pid}/assemble')
        snap=c.get(f'/api/v2/projects/{pid}').json()
        later_start=snap['clips'][0]['start']; assert later_start>0
        c.post(f'/api/v2/lines/{first}/takes',files={'file':('first.wav',raw,'audio/wav')})
        c.post(f'/api/v2/projects/{pid}/assemble')
        clips=c.get(f'/api/v2/projects/{pid}').json()['clips']
        assert len(clips)==2
        assert min(clips,key=lambda q:q['start'])['start']==0
        assert max(clips,key=lambda q:q['start'])['start']==later_start

def test_take_management_and_timeline_history(tmp_path):
    from fastapi.testclient import TestClient
    from app import app
    with TestClient(app) as c:
        pid=c.post('/api/v2/projects',json={'title':'Revisions and undo'}).json()['project_id']
        a=c.post('/api/v2/actors',json={'name':'Actor for history'}).json()['id']
        c.post('/api/v2/characters',json={'name':'History Character','actor_id':a})
        doc='/scena Test\n@History Character\nProva lunga.'
        assert c.post(f'/api/v2/projects/{pid}/script/save',json={'text':doc,'expected_revision':0}).status_code==200
        lid=c.get(f'/api/v2/projects/{pid}').json()['lines'][0]['id']
        raw=generate_wav(1.1)
        t=c.post(f'/api/v2/lines/{lid}/takes',files={'file':('original.wav',raw,'audio/wav')},data={'duration_hint':'1.1'});assert t.status_code==200,t.text
        tid=t.json()['take_id'];assert .99<t.json()['duration']<1.2
        assert c.patch(f'/api/v2/takes/{tid}',json={'provisional':True}).status_code==200
        assert c.get(f'/api/v2/projects/{pid}').json()['lines'][0]['takes'][0]['provisional']==1
        c.post(f'/api/v2/projects/{pid}/assemble')
        before=c.get(f'/api/v2/projects/{pid}').json()['clips'];assert len(before)==1
        cl=before[0]
        invalid=c.patch('/api/v2/clips/'+cl['id'],json={'duration':8.0})
        assert invalid.status_code==400
        edited=c.patch('/api/v2/clips/'+cl['id'],json={'start':9.0,'fade_in':.1})
        assert edited.status_code==200,edited.text
        assert c.put(f'/api/v2/projects/{pid}/timeline-state',json={'clips':before}).status_code==200
        assert c.get(f'/api/v2/projects/{pid}').json()['clips'][0]['start']==cl['start']
        assert c.delete(f'/api/v2/takes/{tid}').status_code==200
        assert c.get(f'/api/v2/projects/{pid}').json()['lines'][0]['takes']==[]
