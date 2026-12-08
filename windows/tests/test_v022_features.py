import io,math,struct,wave
from pathlib import Path
from fastapi.testclient import TestClient
from app import app
from v2 import ROOT

def wav(seconds=.4):
 b=io.BytesIO()
 with wave.open(b,'wb') as w:
  w.setframerate(16000);w.setnchannels(1);w.setsampwidth(2)
  w.writeframes(b''.join(struct.pack('<h',int(12000*math.sin(2*math.pi*300*t/16000))) for t in range(int(seconds*16000))))
 return b.getvalue()

def test_manage_project_archive_and_audio_peaks():
 with TestClient(app) as client:
  pid=client.post('/api/v2/projects',json={'title':'Progetto cancellabile'}).json()['project_id']
  assert client.patch(f'/api/v2/projects/{pid}',json={'title':'Titolo aggiornato'}).status_code==200
  assert client.get(f'/api/v2/projects/{pid}').json()['project']['title']=='Titolo aggiornato'
  aid=client.post('/api/v2/actors',json={'name':'Attore alfa'}).json()['id']
  client.post('/api/v2/characters',json={'name':'Persona alfa','actor_id':aid})
  script='@Persona alfa\nQuesta è una prova audio.'
  assert client.post(f'/api/v2/projects/{pid}/script/save',json={'text':script,'expected_revision':0}).status_code==200
  line=client.get(f'/api/v2/projects/{pid}').json()['lines'][0]['id']
  response=client.post(f'/api/v2/lines/{line}/takes',files={'file':('sample.wav',wav(),'audio/wav')})
  assert response.status_code==200,response.text
  take=response.json()['take_id']
  peak=client.get(f'/api/v2/takes/{take}/waveform')
  assert peak.status_code==200,peak.text
  points=peak.json()['peaks']
  assert points is not None and len(points)==180 and max(points)>.1
  archive=client.delete(f'/api/v2/projects/{pid}')
  assert archive.status_code==200,archive.text
  folder=Path(archive.json()['archived_at'])
  assert (folder/'backup.json').exists()
  assert any((folder/'media').rglob('*.wav'))
  assert client.get(f'/api/v2/projects/{pid}').status_code==404
