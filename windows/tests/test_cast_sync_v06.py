import importlib,sys
from fastapi.testclient import TestClient

def client(tmp_path, monkeypatch):
    monkeypatch.setenv('MAF_DATA_DIR',str(tmp_path/'maf'))
    monkeypatch.setenv('MAF_TESTING','1')
    for name in ('app','mobile_first_api','sync_api','v2'):
        sys.modules.pop(name,None)
    import app,sync_api
    return TestClient(app.app),{'X-MAF-Key':sync_api.pairing_key()}

def test_cast_bidirectional_and_safe_deletes(tmp_path,monkeypatch):
    api,h=client(tmp_path,monkeypatch)
    state=api.get('/api/sync/state',headers=h).json()
    original=state['cast_hash']
    assert len(original)==64
    actor='a'*16;character='b'*16
    payload={'base_hash':original,'actors':[{'id':actor,'name':'Luigi'}], 'characters':[{'id':character,'name':'Mario','actor_id':actor}]}
    r=api.put('/api/sync/cast',headers=h,json=payload)
    assert r.status_code==200,r.text
    current=api.get('/api/sync/state',headers=h).json()
    assert current['cast_hash']!=original
    assert current['actors'][0]['name']=='Luigi'
    assert current['characters'][0]['name']=='Mario'
    assert api.put('/api/sync/cast',headers=h,json=payload).status_code==409
    # PC -> phone: using the desktop normal API should change the cast hash.
    assert api.patch('/api/v2/characters/'+character,json={'name':'Mario Rossi'}).status_code==200
    remote=api.get('/api/sync/state',headers=h).json()
    assert remote['cast_hash']!=current['cast_hash']
    assert remote['characters'][0]['name']=='Mario Rossi'
    # Phone -> PC: remove unused character and then actor.
    clear={'base_hash':remote['cast_hash'],'actors':[],'characters':[]}
    assert api.put('/api/sync/cast',headers=h,json=clear).status_code==200
    assert api.get('/api/v2/cast').json()['characters']==[]
    assert api.get('/api/v2/cast').json()['actors']==[]

def test_cast_deletion_blocked_when_in_use(tmp_path,monkeypatch):
    api,h=client(tmp_path,monkeypatch)
    actor=api.post('/api/v2/actors',json={'name':'Luca'}).json()['id']
    ch=api.post('/api/v2/characters',json={'name':'Piero','actor_id':actor}).json()['id']
    assert api.delete('/api/v2/actors/'+actor).status_code==409
    project=api.post('/api/v2/projects',json={'title':'Episodio'}).json()['project_id']
    # A newly created script can refer to the character.
    pr=api.get(f'/api/v2/projects/{project}').json()['project']
    r=api.post(f'/api/v2/projects/{project}/script/save',json={'text':'@Piero\nCiao','expected_revision':pr['revision']})
    assert r.status_code==200,r.text
    assert api.delete('/api/v2/characters/'+ch).status_code==409
    before=api.get('/api/sync/state',headers=h).json()
    attempt=api.put('/api/sync/cast',headers=h,json={'base_hash':before['cast_hash'],'actors':[], 'characters':[]})
    assert attempt.status_code==409,attempt.text
    assert len(api.get('/api/v2/cast').json()['characters'])==1

def test_pc_phone_pc_bidirectional_project_and_cast(tmp_path,monkeypatch):
    api,h=client(tmp_path,monkeypatch)
    aid=api.post('/api/v2/actors',json={'name':'Andrea'}).json()['id']
    cid=api.post('/api/v2/characters',json={'name':'Docente','actor_id':aid}).json()['id']
    pid=api.post('/api/v2/projects',json={'title':'Test LAN'}).json()['project_id']
    # Windows writes: Android can fetch it including cast and script via authenticated LAN route.
    project=api.get(f'/api/sync/projects/{pid}/full',headers=h)
    assert project.status_code==200
    assert project.json()['title']=='Test LAN'
    assert any(row['name']=='Docente' for row in project.json()['characters'])
    script='/scena Scena 1\n@Docente\nBuongiorno da Android'
    phone={'project_id':pid,'title':'Test LAN','script':script,'base_revision':0,
           'base_updated':project.json()['updated'],
           'cast_hash':api.get('/api/sync/state',headers=h).json()['cast_hash'],
           'actors':[{'id':aid,'name':'Andrea'}],
           'characters':[{'id':cid,'name':'Docente','actor_id':aid}],
           'overrides':[],
           'lines':[{'id':'f'*16,'ordinal':0,'scene':'Scena 1','character_id':cid,'text':'Buongiorno da Android'}]}
    result=api.post('/api/sync/projects/upsert',headers=h,json=phone)
    assert result.status_code==200,result.text
    # Windows UI endpoint sees the mobile revision and dialogue, unchanged line ID.
    desktop=api.get(f'/api/v2/projects/{pid}').json()
    assert desktop['project']['script']==script
    assert desktop['lines'][0]['id']=='f'*16
    # After another Windows edit, old mobile snapshot cannot replace the new data.
    assert api.patch('/api/v2/projects/'+pid,json={'title':'Rinominato da PC'}).status_code==200
    stale=api.post('/api/sync/projects/upsert',headers=h,json={**phone,'base_revision':1})
    assert stale.status_code==409
    assert api.get(f'/api/sync/projects/{pid}/full',headers=h).json()['title']=='Rinominato da PC'
    assert api.get(f'/api/v2/projects/{pid}/sync-stamp').status_code==200
