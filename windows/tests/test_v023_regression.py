import io, os, time, wave, struct
from pathlib import Path
from fastapi.testclient import TestClient
from app import app
import v2

def make_wav():
    b=io.BytesIO()
    with wave.open(b, 'wb') as wf:
        wf.setnchannels(1);wf.setsampwidth(2);wf.setframerate(8000);wf.writeframes(struct.pack('<h',1000)*800)
    return b.getvalue()

def test_permanent_delete_and_global_cast_preserved():
    with TestClient(app) as cl:
        pid=cl.post('/api/v2/projects',json={'title':'Distruggimi'}).json()['project_id']
        actor=cl.post('/api/v2/actors',json={'name':'Actor purge test'}).json()['id']
        assert cl.post('/api/v2/characters',json={'name':'Character purge test','actor_id':actor}).status_code==200
        assert cl.post(f'/api/v2/projects/{pid}/script/save',json={'text':'@Character purge test\nCiao', 'expected_revision':0}).status_code==200
        lid=cl.get(f'/api/v2/projects/{pid}').json()['lines'][0]['id']
        cl.post(f'/api/v2/lines/{lid}/takes',files={'file':('x.wav',make_wav(),'audio/wav')})
        assert cl.delete(f'/api/v2/projects/{pid}/permanent').status_code==200
        assert cl.get(f'/api/v2/projects/{pid}').status_code==404
        assert not (v2.ROOT/'projects'/pid).exists()
        assert cl.get('/api/v2/cast').status_code==200
        assert cl.delete('/api/v2/projects/not-a-uuid/permanent').status_code==400

def test_bulk_shift_and_duration_cache():
    with TestClient(app) as cl:
        pid=cl.post('/api/v2/projects',json={'title':'Velocita'}).json()['project_id']
        actor=cl.post('/api/v2/actors',json={'name':'Actor shift test'}).json()['id']
        cl.post('/api/v2/characters',json={'name':'Character shift test','actor_id':actor})
        cl.post(f'/api/v2/projects/{pid}/script/save',json={'text':'@Character shift test\nCiao', 'expected_revision':0})
        lid=cl.get(f'/api/v2/projects/{pid}').json()['lines'][0]['id']
        cl.post(f'/api/v2/lines/{lid}/takes',files={'file':('x.wav',make_wav(),'audio/wav')})
        assert cl.post(f'/api/v2/projects/{pid}/assemble').status_code==200
        clip=cl.get(f'/api/v2/projects/{pid}').json()['clips'][0]
        res=cl.post(f'/api/v2/projects/{pid}/clips/shift',json={'ids':[clip['id']],'delta':.04})
        assert res.status_code==200
        assert abs(cl.get(f'/api/v2/projects/{pid}').json()['clips'][0]['start']-.04)<1e-6
        # Snapshot must not probe full library, even with many entries.
        with v2.db() as c:
            for i in range(350):
                c.execute('INSERT INTO sounds(id,name,path,kind,tag,created) VALUES(?,?,?,?,?,?)',(v2.uid(),f'Generated {i}',str(v2.ROOT/f'not_real_{i}.wav'),'sfx',None,v2.now()))
        original=v2.soundduration
        v2.soundduration=lambda p: (_ for _ in ()).throw(AssertionError('Should not inspect sound duration on snapshot'))
        try:
            started=time.monotonic()
            r=cl.get(f'/api/v2/projects/{pid}')
            assert r.status_code==200
            assert len(r.json()['sounds'])>=350
            assert time.monotonic()-started<3
        finally:
            v2.soundduration=original
