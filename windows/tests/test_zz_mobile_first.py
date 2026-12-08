import hashlib
import importlib
import io
import os
import struct
import sys
import wave
from fastapi.testclient import TestClient
import pytest


def setup_client(tmp_path, monkeypatch):
    monkeypatch.setenv('MAF_DATA_DIR',str(tmp_path/'db'))
    monkeypatch.setenv('MAF_TESTING','1')
    for name in ('app','mobile_first_api','sync_api','v2'):
        sys.modules.pop(name,None)
    import app
    import sync_api
    return TestClient(app.app),sync_api.pairing_key()


def script(pid,title='Prova',revision=0,text='Ciao!',lineid='e'*16,actor='a'*16,char='b'*16):
    return {'project_id':pid,'title':title,'script':'/scena Scena 1\n@Mario\n'+text,
            'base_revision':revision,
            'actors':[{'id':actor,'name':'Alessandro'}],
            'characters':[{'id':char,'name':'Mario','actor_id':actor}],
            'overrides':[],
            'lines':[{'id':lineid,'ordinal':0,'scene':'Scena 1','character_id':char,'text':text}]}

def test_mobile_first_roundtrip_and_conflicts(tmp_path, monkeypatch):
    client,key=setup_client(tmp_path,monkeypatch)
    h={'X-MAF-Key':key}
    pid='c'*16
    assert client.get('/api/sync/state').status_code==401
    created=client.post('/api/sync/projects/upsert',json=script(pid),headers=h)
    assert created.status_code==200,created.text
    assert created.json()['revision']==1
    full=client.get(f'/api/sync/projects/{pid}/full',headers=h).json()
    assert full['script'].endswith('Ciao!')
    assert full['lines'][0]['id']=='e'*16
    assert full['characters'][0]['name']=='Mario'
    assert client.post('/api/sync/projects/upsert',json=script(pid,revision=0,text='Modifica'),headers=h).status_code==409
    # Upload a wave with a real playable duration. It must attach to the unchanged mobile ID.
    file=io.BytesIO()
    with wave.open(file,'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(8000)
        wav.writeframes(struct.pack('<h',0)*800)
    raw=file.getvalue();digest=hashlib.sha256(raw).hexdigest()
    params={'line_id':'e'*16,'device_id':'device_001','upload_id':'take_001','sha256':digest,'provisional':'false','preferred':'true'}
    first=client.post(f'/api/sync/projects/{pid}/takes',headers=h,data=params,files={'file':('take.wav',raw,'audio/wav')})
    assert first.status_code==200,first.text
    assert first.json()['already_received'] is False
    again=client.post(f'/api/sync/projects/{pid}/takes',headers=h,data=params,files={'file':('take.wav',raw,'audio/wav')})
    assert again.status_code==200 and again.json()['already_received']
    drafted=client.post(f'/api/sync/projects/{pid}/assemble',headers=h)
    assert drafted.status_code==200 and drafted.json()['inserted']==1
    from v2 import db,get
    with db() as c:
        clips=c.execute('SELECT COUNT(*) FROM clips WHERE project_id=?',(pid,)).fetchone()[0]
    assert clips==1
    # Editing text preserves the line ID, archives previous take and removes outdated clip.
    edited=client.post('/api/sync/projects/upsert',json=script(pid,revision=1,text='Ciao cambiato!'),headers=h)
    assert edited.status_code==200,edited.text
    with db() as c:
        rec=get(c,'SELECT id,status FROM lines WHERE id=?',('e'*16,))
        clips=c.execute('SELECT COUNT(*) FROM clips WHERE project_id=?',(pid,)).fetchone()[0]
    assert rec['status']=='rerecord' and clips==0
    state={'device_id':'device_001','upload_id':'take_001','preferred':False,'provisional':True}
    assert client.post(f'/api/sync/projects/{pid}/take-state',headers=h,json=state).status_code==200
    assert client.post(f'/api/sync/projects/{pid}/take-delete',headers=h,json={'device_id':'device_001','upload_id':'take_001'}).status_code==200
    with db() as c:
        assert c.execute('SELECT COUNT(*) FROM takes').fetchone()[0]==0
    # Auth applies even to write endpoints.
    assert client.post('/api/sync/projects/upsert',json=script('d'*16)).status_code==401


def test_parse_validation_and_global_cast(tmp_path,monkeypatch):
    client,key=setup_client(tmp_path,monkeypatch);h={'X-MAF-Key':key}
    payload=script('e'*16)
    payload['lines'][0]['text']='Non corrisponde'
    assert client.post('/api/sync/projects/upsert',json=payload,headers=h).status_code==422
    # No partial global cast changes are allowed on failure.
    s=client.get('/api/sync/state',headers=h).json()
    assert s['actors']==[] and s['characters']==[]
    payload=script('e'*16)
    assert client.post('/api/sync/projects/upsert',json=payload,headers=h).status_code==200
