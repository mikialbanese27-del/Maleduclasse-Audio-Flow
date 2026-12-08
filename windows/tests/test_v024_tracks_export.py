import io, wave, math, struct
from fastapi.testclient import TestClient
from app import app
import v2

def wav_bytes():
    out=io.BytesIO()
    with wave.open(out,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000)
        w.writeframes(b''.join(struct.pack('<h',int(math.sin(i/12)*7000)) for i in range(8000)))
    return out.getvalue()

def test_track_states_export_and_delete():
    with TestClient(app) as client:
        pid=client.post('/api/v2/projects',json={'title':'v024 Track Test'}).json()['project_id']
        snap=client.get(f'/api/v2/projects/{pid}').json()
        first=snap['tracks'][0]['id']
        second=snap['tracks'][1]['id']
        actor=client.post('/api/v2/actors',json={'name':'Track Test Actor'}).json()['id']
        client.post('/api/v2/characters',json={'name':'Track Test Character','actor_id':actor})
        client.post(f'/api/v2/projects/{pid}/script/save',json={'text':'@Track Test Character\nTest uno','expected_revision':0})
        lid=client.get(f'/api/v2/projects/{pid}').json()['lines'][0]['id']
        assert client.post(f'/api/v2/lines/{lid}/takes',files={'file':('test.wav',wav_bytes(),'audio/wav')}).status_code==200
        assert client.post(f'/api/v2/projects/{pid}/assemble').status_code==200
        assert client.patch(f'/api/v2/tracks/{first}/state',json={'muted':True}).json()['muted']==1
        assert client.patch(f'/api/v2/tracks/{first}/state',json={'muted':False,'solo':True}).json()['solo']==1
        assert client.patch(f'/api/v2/tracks/{second}/state',json={'solo':True}).status_code==200
        assert client.get(f'/api/v2/projects/{pid}').json()['tracks'][0]['solo']==1
        for fmt in ('wav','mp3'):
            r=client.get(f'/api/v2/projects/{pid}/export/{fmt}')
            assert r.status_code==200, (fmt,r.text[:600] if r.status_code!=200 else '')
            assert len(r.content)>100
        assert client.delete(f'/api/v2/tracks/{first}').status_code==200
        snap=client.get(f'/api/v2/projects/{pid}').json()
        assert first not in {t['id'] for t in snap['tracks']}
        assert snap['clips']==[]
        assert client.delete(f'/api/v2/tracks/{first}').status_code==404
