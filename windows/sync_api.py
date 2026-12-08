"""LAN synchronization for Android recording clients.
Only endpoints under /api/sync are intended for LAN use. Other APIs remain loopback only.
Pairing is a shared secret; for trusted private Wi-Fi only (HTTP is not encrypted).
"""
import hashlib
import os
import re
import secrets
from pathlib import Path
from fastapi import APIRouter, Header, HTTPException, UploadFile, File, Form
from pydantic import BaseModel
from v2 import ROOT, db, get, allrows, uid, now, soundduration

router = APIRouter(prefix='/api/sync', tags=['Android synchronization'])
KEY_FILE = ROOT / '.android_pairing_key'

def pairing_key():
    if not KEY_FILE.is_file():
        KEY_FILE.write_text(secrets.token_urlsafe(32), encoding='utf-8')
        try: os.chmod(KEY_FILE, 0o600)
        except OSError: pass
    return KEY_FILE.read_text(encoding='utf-8').strip()

def auth(x_maf_key: str | None):
    if not x_maf_key or not secrets.compare_digest(x_maf_key, pairing_key()):
        raise HTTPException(401, 'Codice di abbinamento non valido')

def ensure_schema(c):
    c.execute('''CREATE TABLE IF NOT EXISTS mobile_uploads(
        device_id TEXT NOT NULL, upload_id TEXT NOT NULL, project_id TEXT NOT NULL,
        line_id TEXT NOT NULL, take_id TEXT NOT NULL, sha256 TEXT NOT NULL,
        PRIMARY KEY(device_id,upload_id))''')

@router.get('/projects')
def projects(x_maf_key: str | None = Header(default=None)):
    auth(x_maf_key)
    with db() as c:
        return {'projects':allrows(c,'SELECT id,title,revision,updated FROM projects ORDER BY updated DESC')}

@router.get('/projects/{pid}')
def episode(pid: str, x_maf_key: str | None = Header(default=None)):
    auth(x_maf_key)
    with db() as c:
        p = get(c,'SELECT id,title,revision FROM projects WHERE id=?',(pid,))
        if not p: raise HTTPException(404, 'Episodio non trovato')
        rows=allrows(c,'''SELECT l.id,l.text,l.scene,l.ordinal,l.character_id,
                    ch.name AS character,COALESCE(ao.name,a.name,'Non assegnato') AS actor
                    FROM lines l LEFT JOIN characters ch ON ch.id=l.character_id
                    LEFT JOIN actors a ON a.id=ch.actor_id
                    LEFT JOIN overrides ov ON ov.project_id=l.project_id AND ov.character_id=l.character_id
                    LEFT JOIN actors ao ON ao.id=ov.actor_id
                    WHERE l.project_id=? AND l.archived=0 ORDER BY l.ordinal''',(pid,))
        return {'format':'maf-mobile-sync-v1','project_id':pid,'title':p['title'],
                'revision':p['revision'],'lines':rows}

@router.get('/projects/{pid}/uploads')
def uploads(pid: str, device_id: str, x_maf_key: str | None = Header(default=None)):
    auth(x_maf_key)
    with db() as c:
        ensure_schema(c)
        return {'upload_ids':[r['upload_id'] for r in allrows(c,
                 'SELECT upload_id FROM mobile_uploads WHERE project_id=? AND device_id=?',(pid,device_id))]}

@router.post('/projects/{pid}/takes')
async def upload_take(pid: str, file: UploadFile = File(...),
                      line_id: str = Form(...), device_id: str = Form(...),
                      upload_id: str = Form(...), sha256: str = Form(...),
                      provisional: bool = Form(False), preferred: bool = Form(False),
                      x_maf_key: str | None = Header(default=None)):
    auth(x_maf_key)
    if not re.fullmatch(r'[A-Za-z0-9_.-]{4,128}',device_id) or not re.fullmatch(r'[A-Za-z0-9_.-]{4,128}',upload_id):
        raise HTTPException(400,'Identificativo dispositivo/take non valido')
    if not re.fullmatch(r'[a-f0-9]{64}',sha256): raise HTTPException(400,'SHA256 non valido')
    ext=Path(file.filename or '').suffix.lower()
    if ext not in ('.wav','.mp3','.m4a','.aac','.ogg','.flac'):
        raise HTTPException(400,'Formato audio non valido')
    with db() as c:
        ensure_schema(c)
        old=get(c,'SELECT take_id,sha256 FROM mobile_uploads WHERE device_id=? AND upload_id=?',(device_id,upload_id))
        if old:
            if old['sha256']!=sha256: raise HTTPException(409,'Take con stesso ID ma contenuto differente')
            return {'ok':True,'already_received':True,'take_id':old['take_id']}
        line=get(c,'SELECT id,project_id FROM lines WHERE id=? AND project_id=? AND archived=0',(line_id,pid))
        if not line: raise HTTPException(409,'Battuta non più disponibile: sincronizza il copione')
        directory=ROOT/'projects'/pid/'takes'/line_id
        directory.mkdir(parents=True,exist_ok=True)
        tid=uid()
        tmp=directory/f'.upload_{tid}.part'
        digest=hashlib.sha256();length=0
        try:
            with tmp.open('wb') as target:
                while data:=await file.read(1024*1024):
                    length+=len(data)
                    if length>200_000_000: raise HTTPException(413,'Take maggiore di 200 MB')
                    digest.update(data);target.write(data)
            if not length or digest.hexdigest()!=sha256:raise HTTPException(422,'Verifica integrità fallita')
            n=c.execute('SELECT COUNT(*) FROM takes WHERE line_id=?',(line_id,)).fetchone()[0]+1
            dest=directory/f'T{n:02d}_{tid}{ext}'
            os.replace(tmp,dest)
            duration=soundduration(dest)
            c.execute('INSERT INTO takes VALUES(?,?,?,?,?,?,?,?,?)',
                      (tid,line_id,f'Take {n:02d}',str(dest),'recorded',int(provisional),int(preferred),now(),duration))
            if preferred:c.execute('UPDATE takes SET preferred=0 WHERE line_id=? AND id!=?',(line_id,tid))
            c.execute('UPDATE lines SET status=? WHERE id=?',('provisional' if provisional else 'ready',line_id))
            c.execute('INSERT INTO mobile_uploads VALUES(?,?,?,?,?,?)',
                      (device_id,upload_id,pid,line_id,tid,sha256))
            return {'ok':True,'already_received':False,'take_id':tid}
        finally:
            tmp.unlink(missing_ok=True)

class MobilePreferred(BaseModel):
    device_id: str
    upload_id: str

@router.post('/projects/{pid}/preferred')
def set_preferred(pid: str, selection: MobilePreferred,
                  x_maf_key: str | None = Header(default=None)):
    auth(x_maf_key)
    with db() as c:
        ensure_schema(c)
        rec=get(c,'SELECT line_id,take_id FROM mobile_uploads WHERE project_id=? AND device_id=? AND upload_id=?',
                (pid,selection.device_id,selection.upload_id))
        if not rec:raise HTTPException(404,'Take non ancora sincronizzata')
        c.execute('UPDATE takes SET preferred=0 WHERE line_id=?',(rec['line_id'],))
        c.execute('UPDATE takes SET preferred=1 WHERE id=?',(rec['take_id'],))
        return {'ok':True,'take_id':rec['take_id']}

# Read-only audio download for paired Android clients. No LAN access to the editor APIs.
@router.get('/projects/{pid}/take-list')
def take_list(pid: str, x_maf_key: str | None = Header(default=None)):
    auth(x_maf_key)
    if not re.fullmatch(r'[a-f0-9]{16}',pid): raise HTTPException(400,'ID progetto non valido')
    with db() as c:
        items=allrows(c,'''SELECT t.id,t.line_id,t.path,t.provisional,t.preferred,
                          m.device_id,m.upload_id FROM takes t
                          JOIN lines l ON l.id=t.line_id
                          LEFT JOIN mobile_uploads m ON m.take_id=t.id
                          WHERE l.project_id=? AND l.archived=0
                          ORDER BY t.created''',(pid,)) if _has_upload_table(c) else allrows(c,'''SELECT t.id,t.line_id,t.path,t.provisional,t.preferred
                          FROM takes t JOIN lines l ON l.id=t.line_id
                          WHERE l.project_id=? AND l.archived=0 ORDER BY t.created''',(pid,))
    return {'takes':[{'id':t['id'],'line_id':t['line_id'],
                      'extension':Path(t['path']).suffix.lower(),
                      'preferred':bool(t['preferred']),'provisional':bool(t['provisional']),
                      'device_id':t.get('device_id',''), 'upload_id':t.get('upload_id','')}
                      for t in items]}

def _has_upload_table(c):
    return bool(c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='mobile_uploads'").fetchone())

@router.get('/projects/{pid}/take-file/{tid}')
def take_file(pid: str, tid: str, x_maf_key: str | None = Header(default=None)):
    auth(x_maf_key)
    if not re.fullmatch(r'[a-f0-9]{16}',pid) or not re.fullmatch(r'[a-f0-9]{16}',tid):
        raise HTTPException(400,'ID file non valido')
    with db() as c:
        take=get(c,'''SELECT t.path FROM takes t JOIN lines l ON l.id=t.line_id
                       WHERE t.id=? AND l.project_id=? AND l.archived=0''',(tid,pid))
    if not take:raise HTTPException(404,'Take non trovata')
    path=Path(take['path']).resolve()
    root=ROOT.resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404,'File audio non disponibile nella cartella progetto')
    if path.stat().st_size>200_000_000:raise HTTPException(413,'Audio troppo grande')
    from fastapi.responses import FileResponse
    checksum=_file_sha(path)
    return FileResponse(path, media_type='application/octet-stream', headers={'X-MAF-SHA256':checksum,'Cache-Control':'no-store'})

def _file_sha(path):
    sha=hashlib.sha256()
    with path.open('rb') as source:
        while chunk:=source.read(65536):sha.update(chunk)
    return sha.hexdigest()
