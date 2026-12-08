import os
import io
import hashlib
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from fastapi.testclient import TestClient

# Isolation: import reads MAF_DATA_DIR before database initialization.
TEMP = tempfile.mkdtemp(prefix='maf-sync-test-')
os.environ['MAF_DATA_DIR'] = TEMP
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import app
from v2 import db, uid, now, ROOT
from sync_api import pairing_key

class SyncTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=TestClient(app,client=('127.0.0.1',57111))
        with db() as d:
            cls.pid=uid();cls.lid=uid()
            d.execute('INSERT INTO projects(id,title,created,updated) VALUES(?,?,?,?)',(cls.pid,'Prova Android',now(),now()))
            d.execute("INSERT INTO lines(id,project_id,ordinal,scene,text) VALUES(?,?,?,?,?)",(cls.lid,cls.pid,0,'Aula','Buongiorno'))
        cls.headers={'X-MAF-Key':pairing_key()}
    @classmethod
    def tearDownClass(cls):shutil.rmtree(TEMP,ignore_errors=True)
    def test_lan_permissions(self):
        remote=TestClient(app,client=('192.168.1.20',54321))
        self.assertEqual(remote.get('/api/v2/projects').status_code,403)
        self.assertEqual(remote.get('/api/sync/projects').status_code,401)
        self.assertEqual(remote.get('/api/sync/projects',headers=self.headers).status_code,200)

    def test_auth(self):
        self.assertEqual(self.c.get('/api/sync/projects').status_code,401)
        self.assertEqual(self.c.get('/api/sync/projects',headers=self.headers).status_code,200)
    def test_episode(self):
        r=self.c.get('/api/sync/projects/'+self.pid,headers=self.headers)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['lines'][0]['id'],self.lid)
    def test_upload_and_idempotency(self):
        raw=io.BytesIO()
        with wave.open(raw,'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\0\0'*16000)
        data=raw.getvalue()
        values={'line_id':self.lid,'device_id':'android-test-001','upload_id':'recording-001',
                'sha256':hashlib.sha256(data).hexdigest(),'provisional':'true','preferred':'true'}
        kw=dict(headers=self.headers,data=values,files={'file':('take.wav',data,'audio/wav')})
        first=self.c.post(f'/api/sync/projects/{self.pid}/takes',**kw)
        self.assertEqual(first.status_code,200,first.text)
        second=self.c.post(f'/api/sync/projects/{self.pid}/takes',**kw)
        self.assertEqual(second.status_code,200,second.text)
        self.assertTrue(second.json()['already_received'])
        with db() as d:
            self.assertEqual(d.execute('SELECT COUNT(*) FROM mobile_uploads WHERE device_id=? AND upload_id=?',('android-test-001','recording-001')).fetchone()[0],1)
            r=d.execute('SELECT provisional,preferred,path FROM takes WHERE id=?',(first.json()['take_id'],)).fetchone()
            self.assertEqual((r['provisional'],r['preferred']),(1,1))
            self.assertTrue(Path(r['path']).exists())
        listed=self.c.get(f'/api/sync/projects/{self.pid}/uploads?device_id=android-test-001',headers=self.headers)
        self.assertEqual(listed.json()['upload_ids'],['recording-001'])
    def test_preferred_after_upload(self):
        raw=io.BytesIO()
        with wave.open(raw,'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\0\0'*1600)
        audio=raw.getvalue()
        values={'line_id':self.lid,'device_id':'android-test-002','upload_id':'fav-001',
                'sha256':hashlib.sha256(audio).hexdigest()}
        created=self.c.post(f'/api/sync/projects/{self.pid}/takes',headers=self.headers,
            data=values,files={'file':('favorite.wav',audio,'audio/wav')})
        self.assertEqual(created.status_code,200,created.text)
        r=self.c.post(f'/api/sync/projects/{self.pid}/preferred',headers=self.headers,
            json={'device_id':'android-test-002','upload_id':'fav-001'})
        self.assertEqual(r.status_code,200,r.text)

    def test_reject_bad_hash(self):
        bad=self.c.post(f'/api/sync/projects/{self.pid}/takes',headers=self.headers,
              data={'line_id':self.lid,'device_id':'android-test-001','upload_id':'recording-002','sha256':'0'*64},
              files={'file':('x.wav',b'not a wave','audio/wav')})
        self.assertEqual(bad.status_code,422,bad.text)

if __name__=='__main__':unittest.main()
