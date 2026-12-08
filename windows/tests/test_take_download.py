import os, sys, tempfile, unittest, hashlib, wave, io, shutil
from pathlib import Path
from fastapi.testclient import TestClient
TEMP=tempfile.mkdtemp(prefix='maf-pull-')
os.environ['MAF_DATA_DIR']=TEMP
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import app
from v2 import db,uid,now,ROOT,init
from sync_api import pairing_key
class DownlinkTest(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  ROOT.mkdir(parents=True,exist_ok=True);init()
  cls.client=TestClient(app,client=('127.0.0.1',40001));cls.pid=uid();cls.lid=uid();cls.tid=uid()
  with db() as c:
   c.execute('INSERT INTO projects(id,title,created,updated) VALUES(?,?,?,?)',(cls.pid,'Demo',now(),now()))
   c.execute('INSERT INTO lines(id,project_id,ordinal,scene,text) VALUES(?,?,?,?,?)',(cls.lid,cls.pid,0,'Scena','Battuta'))
   cls.file=ROOT/'projects'/cls.pid/'takes'/cls.lid/f'T01_{cls.tid}.wav';cls.file.parent.mkdir(parents=True,exist_ok=True)
   with wave.open(str(cls.file),'wb') as out:out.setnchannels(1);out.setsampwidth(2);out.setframerate(16000);out.writeframes(b'\0\0'*1600)
   c.execute('INSERT INTO takes VALUES(?,?,?,?,?,?,?,?,?)',(cls.tid,cls.lid,'Take 1',str(cls.file),'recorded',0,1,now(),.1))
  cls.headers={'X-MAF-Key':pairing_key()}
 @classmethod
 def tearDownClass(cls):shutil.rmtree(TEMP,ignore_errors=True)
 def test_take_list_and_integrity(self):
  unauth=self.client.get(f'/api/sync/projects/{self.pid}/take-list')
  self.assertEqual(unauth.status_code,401)
  listing=self.client.get(f'/api/sync/projects/{self.pid}/take-list',headers=self.headers)
  self.assertEqual(listing.status_code,200,listing.text)
  self.assertEqual(listing.json()['takes'][0]['id'],self.tid)
  audio=self.client.get(f'/api/sync/projects/{self.pid}/take-file/{self.tid}',headers=self.headers)
  self.assertEqual(audio.status_code,200,audio.text)
  self.assertEqual(hashlib.sha256(audio.content).hexdigest(),audio.headers['x-maf-sha256'])
 def test_cannot_access_other_project(self):
  response=self.client.get(f'/api/sync/projects/{uid()}/take-file/{self.tid}',headers=self.headers)
  self.assertEqual(response.status_code,404)
