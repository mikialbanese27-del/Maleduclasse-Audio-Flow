"""Maleduclasse Audio Flow v0.2 – local-first project/editor API.
All clip edits are non-destructive; audio sources never overwritten.
"""
from __future__ import annotations
import os, re, io, json, uuid, sqlite3, shutil, subprocess, math, zipfile, tempfile, struct, array, functools, time
from pathlib import Path
from datetime import datetime, timezone
from difflib import SequenceMatcher
from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from docx import Document
from contextlib import contextmanager

router=APIRouter(prefix='/api/v2')
ROOT=Path(os.getenv('MAF_DATA_DIR',Path(__file__).resolve().parent/'dati_v2')).resolve()
ROOT.mkdir(parents=True,exist_ok=True)
DB=ROOT/'studio.db'

def uid():return uuid.uuid4().hex[:16]
def now():return datetime.now(timezone.utc).isoformat()
@contextmanager
def db():
    c=sqlite3.connect(DB);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA busy_timeout=5000')
    try:yield c;c.commit()
    except Exception:c.rollback();raise
    finally:c.close()
def allrows(c,sql,args=()):return [dict(r) for r in c.execute(sql,args)]
def get(c,sql,args=()):
    r=c.execute(sql,args).fetchone();return dict(r) if r else None

def init():
  with db() as c:
    c.executescript('''
    CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,title TEXT NOT NULL,created TEXT NOT NULL,updated TEXT NOT NULL,script TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS actors(id TEXT PRIMARY KEY,name TEXT NOT NULL UNIQUE);
    CREATE TABLE IF NOT EXISTS characters(id TEXT PRIMARY KEY,name TEXT NOT NULL UNIQUE,actor_id TEXT REFERENCES actors(id));
    CREATE TABLE IF NOT EXISTS overrides(project_id TEXT NOT NULL,character_id TEXT NOT NULL,actor_id TEXT NOT NULL,PRIMARY KEY(project_id,character_id));
    CREATE TABLE IF NOT EXISTS lines(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,ordinal INTEGER NOT NULL,scene TEXT NOT NULL,character_id TEXT,text TEXT NOT NULL,notes TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'missing',archived INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS takes(id TEXT PRIMARY KEY,line_id TEXT NOT NULL,name TEXT NOT NULL,path TEXT NOT NULL,origin TEXT NOT NULL,provisional INTEGER NOT NULL DEFAULT 0,preferred INTEGER NOT NULL DEFAULT 0,created TEXT NOT NULL,duration REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS tracks(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,name TEXT NOT NULL,kind TEXT NOT NULL,ord INTEGER NOT NULL,volume REAL NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS sounds(id TEXT PRIMARY KEY,name TEXT NOT NULL,path TEXT NOT NULL,kind TEXT NOT NULL,tag TEXT UNIQUE,created TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS clips(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,source_id TEXT NOT NULL,source_type TEXT NOT NULL,track_id TEXT NOT NULL,start REAL NOT NULL,offset REAL NOT NULL DEFAULT 0,duration REAL NOT NULL,speed REAL NOT NULL DEFAULT 1,gain REAL NOT NULL DEFAULT 0,fade_in REAL NOT NULL DEFAULT 0,fade_out REAL NOT NULL DEFAULT 0,manual INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS markers(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,kind TEXT NOT NULL,label TEXT NOT NULL,ref_id TEXT NOT NULL DEFAULT '',position REAL NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS generated_sounds(project_id TEXT NOT NULL,block_key TEXT NOT NULL,clip_id TEXT NOT NULL,PRIMARY KEY(project_id,block_key));
    CREATE TABLE IF NOT EXISTS script_slots(project_id TEXT NOT NULL,line_id TEXT NOT NULL,start REAL NOT NULL,duration REAL NOT NULL,PRIMARY KEY(project_id,line_id));
    ''')
    columns=[r['name'] for r in c.execute('PRAGMA table_info(tracks)')]
    if 'muted' not in columns:c.execute('ALTER TABLE tracks ADD COLUMN muted INTEGER NOT NULL DEFAULT 0')
    if 'solo' not in columns:c.execute('ALTER TABLE tracks ADD COLUMN solo INTEGER NOT NULL DEFAULT 0')
    if 'duration' not in [r['name'] for r in c.execute('PRAGMA table_info(sounds)')]:
      c.execute('ALTER TABLE sounds ADD COLUMN duration REAL')
init()

KINDS={'voice':'VOCE','temp':'PROVVISORI','sfx':'SFX','music':'MUSICA','ambient':'AMBIENTE'}
COMMANDS={'sfx':'sfx','musica':'music','ambiente':'ambient'}


def character_avatar_url(cid):
    folder=ROOT/'character_avatars'
    for ext in ('.png','.jpg','.webp'):
        path=folder/(cid+ext)
        if path.is_file():return '/api/v2/characters/'+cid+'/avatar?v='+str(path.stat().st_mtime_ns)
    return None

def castinfo(c):
    characters=allrows(c,"SELECT ch.*,a.name actor_name FROM characters ch LEFT JOIN actors a ON a.id=ch.actor_id ORDER BY ch.name COLLATE NOCASE")
    for ch in characters:ch['avatar_url']=character_avatar_url(ch['id'])
    return {'actors':allrows(c,'SELECT * FROM actors ORDER BY name COLLATE NOCASE'), 'characters':characters}

def parse_script(script,c):
    """Explicit @character and /commands. Free prose becomes action; never guessed as a speaker."""
    chars=allrows(c,'SELECT * FROM characters')
    lookup={r['name'].casefold():r for r in chars}
    aliases={}
    for r in chars:
        for word in r['name'].casefold().split():aliases.setdefault(word,[]).append(r)
    lines=[];blocks=[];errors=[];sc='Scena 1';character=None;buf=[];begin=0
    def flush():
        nonlocal buf,begin
        if not buf:return
        text='\n'.join(buf).strip();buf=[]
        if not text:return
        if character:
            entry={'kind':'line','scene':sc,'character_id':character['id'],'text':text,'row':begin}
            lines.append(entry);blocks.append(entry)
        else:
            blocks.append({'kind':'action','scene':sc,'text':text,'row':begin})
            # informative only: free prose might be an action
    for row, raw in enumerate(script.splitlines(),1):
        t=raw.strip()
        if not t:
            flush();continue
        if t.startswith('@'):
            flush();name=t[1:].strip().rstrip(':')
            character=lookup.get(name.casefold()) or (aliases[name.casefold()][0] if len(aliases.get(name.casefold(),[]))==1 else None)
            if not character:errors.append({'level':'error','code':'unknown_character','row':row,'message':f'Personaggio non riconosciuto: {name or "(vuoto)"}'})
            blocks.append({'kind':'character','row':row,'text':name,'character_id':character['id'] if character else None})
            continue
        if t.startswith('/'):
            flush();character=None
            m=re.match(r'^/(\S+)(?:\s+(.*))?$',t)
            command=m.group(1).lower() if m else '';arg=(m.group(2) or '').strip() if m else ''
            if command=='scena':
                if not arg:errors.append({'level':'error','row':row,'message':'Scena senza titolo'})
                sc=arg or sc;blocks.append({'kind':'scene','text':sc,'row':row});continue
            if command=='azione':blocks.append({'kind':'action','scene':sc,'text':arg,'row':row});continue
            if command=='pausa':
                try:
                    match=re.fullmatch(r'(\d+(?:[\.,]\d+)?)\s*(?:s|sec|secondi|secondo)?',arg.lower())
                    if not match:raise ValueError()
                    sec=float(match.group(1).replace(',','.'))
                    if not (0<=sec<=120):raise ValueError()
                    blocks.append({'kind':'pause','duration':sec,'row':row,'scene':sc})
                except:errors.append({'level':'error','row':row,'message':'Durata pausa non valida (es. /pausa 1.5)'})
                continue
            if command in COMMANDS:
                if not arg:errors.append({'level':'error','row':row,'message':f'/{command}: manca nome/tag'})
                sound=get(c,'SELECT * FROM sounds WHERE tag=? AND kind=?',(arg,COMMANDS[command]))
                blocks.append({'kind':COMMANDS[command],'scene':sc,'tag':arg,'sound_id':sound['id'] if sound else None,'row':row,'text':arg})
                if not sound:errors.append({'level':'warning','row':row,'message':f'Audio /{command} {arg} non collegato: sarà solo un marker'})
                continue
            blocks.append({'kind':'action','scene':sc,'text':t[1:].strip(),'row':row});continue
        if not buf:begin=row
        buf.append(raw.rstrip())
    flush()
    return blocks,lines,errors

def source_for(c,clip):
    if clip['source_type']=='take':
        rec=get(c,'SELECT path,duration FROM takes WHERE id=?',(clip['source_id'],))
    else:rec=get(c,'SELECT path FROM sounds WHERE id=?',(clip['source_id'],))
    return rec

@functools.lru_cache(maxsize=2048)
def _cached_duration(path, mtime_ns, size):
    return _probe_duration(path)

def soundduration(path):
    p=Path(path)
    try:
        st=p.stat()
        return _cached_duration(str(p),st.st_mtime_ns,st.st_size)
    except OSError:
        return 0.0

def _probe_duration(path):
    # Fast local metadata readers first; ffprobe only for formats they cannot parse.
    try:
        import soundfile as sf
        info=sf.info(str(path))
        if info.duration>0:return info.duration
    except Exception:pass
    try:
        from mutagen import File as AudioFile
        audio=AudioFile(str(path))
        if audio and audio.info and audio.info.length>0:return float(audio.info.length)
    except Exception:pass
    if shutil.which('ffprobe'):
        try:
            r=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(path)],capture_output=True,text=True,timeout=6,check=True)
            return max(.05,float(r.stdout))
        except Exception:pass
    return 2.5

def ensured_sound_duration(c,sid):
    sound=get(c,'SELECT path,duration FROM sounds WHERE id=?',(sid,))
    if not sound:raise HTTPException(404,'Suono non trovato')
    if sound.get('duration') and sound['duration']>0:return sound['duration']
    dur=soundduration(sound['path'])
    c.execute('UPDATE sounds SET duration=? WHERE id=?',(dur,sid))
    return dur

def project_snapshot(c,pid):
    p=get(c,'SELECT * FROM projects WHERE id=?',(pid,))
    if not p:raise HTTPException(404,'Progetto non trovato')
    lines=allrows(c,'''SELECT li.*,ch.name character,ch.actor_id global_actor,co.actor_id override_actor FROM lines li LEFT JOIN characters ch ON ch.id=li.character_id LEFT JOIN overrides co ON co.character_id=li.character_id AND co.project_id=li.project_id WHERE li.project_id=? AND li.archived=0 ORDER BY li.ordinal''',(pid,))
    for l in lines:l['takes']=allrows(c,'SELECT id,name,origin,provisional,preferred,created,duration FROM takes WHERE line_id=? ORDER BY created,id',(l['id'],))
    tracks=allrows(c,"SELECT * FROM tracks WHERE project_id=? ORDER BY CASE kind WHEN 'voice' THEN 0 WHEN 'temp' THEN 1 WHEN 'sfx' THEN 2 WHEN 'ambient' THEN 3 WHEN 'music' THEN 4 ELSE 5 END, ord",(pid,))
    clips=allrows(c,'SELECT * FROM clips WHERE project_id=? ORDER BY start',(pid,))
    sounds=allrows(c,'SELECT * FROM sounds ORDER BY name')
    # Durations are cached in SQLite: NEVER probe every library file during project fetch.
    for sound in sounds:sound['duration']=sound.get('duration') or 0.0
    return {'project':p,'lines':lines,'tracks':tracks,'clips':clips,'markers':allrows(c,'SELECT * FROM markers WHERE project_id=?',(pid,)),'cast':castinfo(c),'overrides':allrows(c,'SELECT * FROM overrides WHERE project_id=?',(pid,)),'sounds':sounds}

@router.get('/projects')
def projects():
    with db() as c:return allrows(c,'SELECT id,title,created,updated,revision FROM projects ORDER BY updated DESC')
class ProjectNew(BaseModel):title:str
@router.post('/projects')
def create_project(p:ProjectNew):
    title=p.title.strip()
    if not title:raise HTTPException(400,'Titolo richiesto')
    pid=uid()
    with db() as c:
        c.execute('INSERT INTO projects(id,title,created,updated) VALUES(?,?,?,?)',(pid,title,now(),now()))
        for i,(kind,label) in enumerate([('voice','VOCE 1'),('temp','PROVVISORI 1'),('sfx','SFX 1'),('ambient','AMBIENTE 1'),('music','MUSICA 1')]):c.execute('INSERT INTO tracks(id,project_id,name,kind,ord) VALUES(?,?,?,?,?)',(uid(),pid,label,kind,i))
    return {'project_id':pid}
class ProjectRename(BaseModel):title:str
@router.patch('/projects/{pid}')
def rename_project(pid:str,p:ProjectRename):
    title=p.title.strip()
    if not title:raise HTTPException(400,'Nome progetto vuoto')
    with db() as c:
        if not get(c,'SELECT id FROM projects WHERE id=?',(pid,)):raise HTTPException(404,'Progetto non trovato')
        c.execute('UPDATE projects SET title=?, updated=? WHERE id=?',(title,now(),pid))
    return {'ok':True,'title':title}

@router.delete('/projects/{pid}')
def archive_project(pid:str):
    # A project is archived in a separate directory BEFORE removing its rows.
    # Keep media and restore-ready database backup; never permanently delete sources.
    archive=ROOT/'archivio_progetti';archive.mkdir(exist_ok=True)
    with db() as c:
        row=get(c,'SELECT * FROM projects WHERE id=?',(pid,))
        if not row:raise HTTPException(404,'Progetto non trovato')
        dump={table:allrows(c,f'SELECT * FROM {table} WHERE project_id=?',(pid,)) for table in
              ('lines','tracks','clips','markers','overrides','script_slots','generated_sounds')}
        takes=allrows(c,'SELECT * FROM takes WHERE line_id IN (SELECT id FROM lines WHERE project_id=?)',(pid,))
        dump['takes']=takes;dump['project']=row
        target=archive/f'{pid}_{int(time.time())}'
        target.mkdir(parents=True,exist_ok=False)
        (target/'backup.json').write_text(json.dumps(dump,ensure_ascii=False,indent=2),encoding='utf-8')
        directory=ROOT/'projects'/pid
        if directory.exists():shutil.move(str(directory),str(target/'media'))
        c.execute('DELETE FROM takes WHERE line_id IN (SELECT id FROM lines WHERE project_id=?)',(pid,))
        for table in ('clips','markers','overrides','script_slots','generated_sounds','tracks','lines'):
            c.execute(f'DELETE FROM {table} WHERE project_id=?',(pid,))
        c.execute('DELETE FROM projects WHERE id=?',(pid,))
    return {'ok':True,'archived_at':str(target)}


@router.delete('/projects/{pid}/permanent')
def permanently_delete_project(pid:str):
    # Explicit destructive action. Global cast and sound library are never deleted.
    directory=ROOT/'projects'/pid
    if not re.fullmatch(r'[0-9a-f]{16}',pid):raise HTTPException(400,'ID progetto non valido')
    with db() as c:
        if not get(c,'SELECT id FROM projects WHERE id=?',(pid,)):raise HTTPException(404,'Progetto non trovato')
        c.execute('DELETE FROM takes WHERE line_id IN (SELECT id FROM lines WHERE project_id=?)',(pid,))
        for table in ('clips','markers','overrides','script_slots','generated_sounds','tracks','lines'):
            c.execute(f'DELETE FROM {table} WHERE project_id=?',(pid,))
        c.execute('DELETE FROM projects WHERE id=?',(pid,))
    if directory.is_dir():shutil.rmtree(directory)
    return {'ok':True,'permanently_deleted':True}

@router.get('/projects/{pid}')
def project(pid:str):
    with db() as c:return project_snapshot(c,pid)
@router.get('/cast')
def cast():
    with db() as c:return castinfo(c)
class Name(BaseModel):name:str
@router.post('/actors')
def add_actor(p:Name):
    name=p.name.strip()
    if not name:raise HTTPException(400,'Nome richiesto')
    aid=uid()
    try:
        with db() as c:c.execute('INSERT INTO actors VALUES(?,?)',(aid,name))
    except sqlite3.IntegrityError:raise HTTPException(409,'Doppiatore già presente')
    return {'id':aid}
@router.patch('/actors/{aid}')
def rename_actor(aid:str,p:Name):
    if not re.fullmatch(r'[0-9a-f]{16}',aid):raise HTTPException(400,'ID doppiatore non valido')
    name=p.name.strip()
    if not name:raise HTTPException(400,'Nome doppiatore richiesto')
    try:
        with db() as c:
            if not get(c,'SELECT id FROM actors WHERE id=?',(aid,)):raise HTTPException(404,'Doppiatore non trovato')
            c.execute('UPDATE actors SET name=? WHERE id=?',(name,aid))
    except sqlite3.IntegrityError:raise HTTPException(409,'Esiste già un doppiatore con questo nome')
    return {'id':aid,'name':name}

@router.delete('/actors/{aid}')
def delete_actor(aid:str):
    if not re.fullmatch(r'[0-9a-f]{16}',aid):raise HTTPException(400,'ID doppiatore non valido')
    with db() as c:
        if not get(c,'SELECT id FROM actors WHERE id=?',(aid,)):raise HTTPException(404,'Doppiatore non trovato')
        if get(c,'SELECT id FROM characters WHERE actor_id=? LIMIT 1',(aid,)) or get(c,'SELECT project_id FROM overrides WHERE actor_id=? LIMIT 1',(aid,)):
            raise HTTPException(409,'Doppiatore ancora assegnato: rimuovi prima le assegnazioni ai personaggi e agli episodi')
        c.execute('DELETE FROM actors WHERE id=?',(aid,))
    return {'ok':True}

@router.delete('/characters/{cid}')
def delete_character(cid:str):
    if not re.fullmatch(r'[0-9a-f]{16}',cid):raise HTTPException(400,'ID personaggio non valido')
    with db() as c:
        row=get(c,'SELECT id,name FROM characters WHERE id=?',(cid,))
        if not row:raise HTTPException(404,'Personaggio non trovato')
        if get(c,'SELECT id FROM lines WHERE character_id=? LIMIT 1',(cid,)) or get(c,'SELECT project_id FROM overrides WHERE character_id=? LIMIT 1',(cid,)):
            raise HTTPException(409,'Personaggio utilizzato in copioni o assegnazioni: non può essere eliminato')
        # A draft/script not yet parsed could still contain a @name reference.
        for project in allrows(c,'SELECT script FROM projects'):
            if re.search(r'(?im)^\s*@'+re.escape(row['name'])+r'(?:\s*$|\s*:)',project['script']):
                raise HTTPException(409,'Personaggio presente in una sceneggiatura: correggi prima il copione')
        c.execute('DELETE FROM characters WHERE id=?',(cid,))
    return {'ok':True}

# Local character icon assets; separate from the LAN synchronization data schema.
@router.post('/characters/{cid}/avatar')
async def upload_character_avatar(cid:str,file:UploadFile=File(...)):
    if not re.fullmatch(r'[0-9a-f]{16}',cid):raise HTTPException(400,'ID personaggio non valido')
    with db() as c:
        if not get(c,'SELECT id FROM characters WHERE id=?',(cid,)):raise HTTPException(404,'Personaggio non trovato')
    blob=await file.read(1_500_001)
    if not blob or len(blob)>1_500_000:raise HTTPException(413,'Immagine non valida o troppo grande (max 1,5 MB)')
    if blob.startswith(b'\x89PNG\r\n\x1a\n'):ext='.png'
    elif blob.startswith(b'\xff\xd8\xff'):ext='.jpg'
    elif blob.startswith(b'RIFF') and blob[8:12]==b'WEBP':ext='.webp'
    else:raise HTTPException(415,'Formato immagine non supportato: PNG, JPEG, WebP')
    folder=ROOT/'character_avatars';folder.mkdir(parents=True,exist_ok=True)
    target=folder/(cid+ext);temp=folder/(cid+'.upload')
    try:
        temp.write_bytes(blob)
        temp.replace(target)
        for other in ('.png','.jpg','.webp'):
            if other!=ext:(folder/(cid+other)).unlink(missing_ok=True)
    finally:temp.unlink(missing_ok=True)
    return {'avatar_url':character_avatar_url(cid)}

@router.get('/characters/{cid}/avatar')
def get_character_avatar(cid:str):
    if not re.fullmatch(r'[0-9a-f]{16}',cid):raise HTTPException(400,'ID personaggio non valido')
    folder=ROOT/'character_avatars'
    for ext in ('.png','.jpg','.webp'):
        path=folder/(cid+ext)
        if path.is_file():return FileResponse(path,media_type={'.png':'image/png','.jpg':'image/jpeg','.webp':'image/webp'}[ext])
    raise HTTPException(404,'Immagine non presente')

class CharacterNew(BaseModel):name:str;actor_id:str|None=None
@router.post('/characters')
def add_character(p:CharacterNew):
    name=p.name.strip()
    if not name:raise HTTPException(400,'Nome richiesto')
    cid=uid()
    try:
        with db() as c:
            if p.actor_id and not get(c,'SELECT id FROM actors WHERE id=?',(p.actor_id,)):raise HTTPException(400,'Doppiatore sconosciuto')
            c.execute('INSERT INTO characters VALUES(?,?,?)',(cid,name,p.actor_id))
    except sqlite3.IntegrityError:raise HTTPException(409,'Personaggio già presente')
    return {'id':cid}
class CharacterPatch(BaseModel):name:str|None=None;actor_id:str|None=None
@router.patch('/characters/{cid}')
def patch_character(cid:str,p:CharacterPatch):
    with db() as c:
        if not get(c,'SELECT id FROM characters WHERE id=?',(cid,)):raise HTTPException(404,'Personaggio non trovato')
        if p.name is not None:
            if not p.name.strip():raise HTTPException(400,'Nome vuoto')
            c.execute('UPDATE characters SET name=? WHERE id=?',(p.name.strip(),cid))
        if 'actor_id' in p.model_fields_set:
            if p.actor_id and not get(c,'SELECT id FROM actors WHERE id=?',(p.actor_id,)):raise HTTPException(400,'Doppiatore sconosciuto')
            c.execute('UPDATE characters SET actor_id=? WHERE id=?',(p.actor_id,cid))
    return {'ok':True}
class Override(BaseModel):character_id:str;actor_id:str|None
@router.post('/projects/{pid}/cast-override')
def override(pid:str,p:Override):
    with db() as c:
        if not get(c,'SELECT id FROM projects WHERE id=?',(pid,)):raise HTTPException(404,'Progetto non trovato')
        if p.actor_id:
            c.execute('INSERT INTO overrides(project_id,character_id,actor_id) VALUES(?,?,?) ON CONFLICT(project_id,character_id) DO UPDATE SET actor_id=excluded.actor_id',(pid,p.character_id,p.actor_id))
        else:c.execute('DELETE FROM overrides WHERE project_id=? AND character_id=?',(pid,p.character_id))
        c.execute('UPDATE projects SET updated=? WHERE id=?',(now(),pid))
    return {'ok':True}

@router.get('/projects/{pid}/script/check')
def check_script(pid:str):
    with db() as c:
        p=get(c,'SELECT script FROM projects WHERE id=?',(pid,))
        if not p:raise HTTPException(404,'Progetto non trovato')
        blocks,lines,issues=parse_script(p['script'],c)
        return {'blocks':blocks,'issues':issues,'lines':len(lines)}
class ScriptData(BaseModel):text:str;expected_revision:int|None=None

def reconcile(old,new):
    """Conservative ordered greedy matching: stable IDs for minor edits; explicit inspection in UI."""
    matched=set();plan=[]
    for ordinal,n in enumerate(new):
        candidates=[]
        for o in old:
            if o['id'] in matched:continue
            sim=SequenceMatcher(None,o['text'].casefold(),n['text'].casefold()).ratio()
            same=o['character_id']==n['character_id']
            close=max(0,1-abs(o['ordinal']-ordinal)/max(1,len(old),len(new)))
            score=.72*sim+.18*close+.10*(1 if same else 0)
            candidates.append((score,o))
        best=max(candidates,key=lambda z:z[0]) if candidates else None
        if best and best[0]>=.65:
            prev=best[1];matched.add(prev['id'])
            change=prev['text']!=n['text'] or prev['character_id']!=n['character_id']
            plan.append({'kind':'modified' if change else 'unchanged','old_id':prev['id'],'old_text':prev['text'],'new':n,'ordinal':ordinal,'score':round(best[0],2)})
        else:plan.append({'kind':'added','new':n,'ordinal':ordinal})
    for o in old:
        if o['id'] not in matched:plan.append({'kind':'removed','old_id':o['id'],'old_text':o['text']})
    return plan

@router.post('/projects/{pid}/script/preview')
def script_preview(pid:str,p:ScriptData):
    with db() as c:
        project=get(c,'SELECT * FROM projects WHERE id=?',(pid,))
        if not project:raise HTTPException(404,'Progetto non trovato')
        blocks,lines,issues=parse_script(p.text,c)
        old=allrows(c,'SELECT * FROM lines WHERE project_id=? AND archived=0 ORDER BY ordinal',(pid,))
        return {'plan':reconcile(old,lines),'issues':issues,'blocks':len(blocks),'revision':project['revision']}

@router.post('/projects/{pid}/script/save')
def script_save(pid:str,p:ScriptData):
    if len(p.text)>2_000_000:raise HTTPException(413,'Testo troppo lungo')
    with db() as c:
        project=get(c,'SELECT * FROM projects WHERE id=?',(pid,))
        if not project:raise HTTPException(404,'Progetto non trovato')
        if p.expected_revision is not None and project['revision']!=p.expected_revision:raise HTTPException(409,'Il copione è cambiato. Ricaricalo e confronta le modifiche.')
        blocks,lines,issues=parse_script(p.text,c)
        # Save the document and import only valid dialogue blocks; invalid elements stay reported.
        old=allrows(c,'SELECT * FROM lines WHERE project_id=? AND archived=0 ORDER BY ordinal',(pid,))
        plan=reconcile(old,lines)
        # Create a backup of script before changing the DB.
        backup=ROOT/'projects'/pid/'history';backup.mkdir(parents=True,exist_ok=True)
        if project['script']:(backup/f'rev_{project["revision"]:05d}.txt').write_text(project['script'],encoding='utf-8')
        for change in plan:
            if change['kind']=='removed':
                c.execute('UPDATE lines SET archived=1 WHERE id=?',(change['old_id'],))
                c.execute('DELETE FROM clips WHERE project_id=? AND source_type="take" AND source_id IN (SELECT id FROM takes WHERE line_id=?)',(pid,change['old_id']))
            elif change['kind']=='added':
                n=change['new'];c.execute('INSERT INTO lines(id,project_id,ordinal,scene,character_id,text) VALUES(?,?,?,?,?,?)',(uid(),pid,change['ordinal'],n['scene'],n['character_id'],n['text']))
            else:
                n=change['new'];lid=change['old_id']
                c.execute('UPDATE lines SET ordinal=?,scene=?,character_id=?,text=?,status=? WHERE id=?',(change['ordinal'],n['scene'],n['character_id'],n['text'],'rerecord' if change['kind']=='modified' else next((o['status'] for o in old if o['id']==lid),'missing'),lid))
                if change['kind']=='modified':c.execute('DELETE FROM clips WHERE project_id=? AND source_type="take" AND source_id IN (SELECT id FROM takes WHERE line_id=?)',(pid,lid))
        c.execute('UPDATE projects SET script=?,revision=revision+1,updated=? WHERE id=?',(p.text,now(),pid))
        result={'revision':project['revision']+1,'changes':{k:sum(1 for q in plan if q['kind']==k) for k in ['added','modified','removed']},'issues':issues}
    result['timeline']=assemble(pid,reflow=True)
    return result

@router.post('/projects/{pid}/word')
async def import_word(pid:str,file:UploadFile=File(...)):
    if not (file.filename or '').lower().endswith('.docx'):raise HTTPException(400,'Formato .docx richiesto')
    data=await file.read()
    if len(data)>15_000_000:raise HTTPException(413,'Documento troppo grande')
    try:
        doc=Document(io.BytesIO(data));paragraphs=[p.text.strip() for p in doc.paragraphs if p.text.strip()]
    except Exception:raise HTTPException(400,'Word non leggibile')
    # Safer import: unrecognized content is action text, never invents speakers.
    translated=[]
    with db() as c:
        castnames={r['name'].upper():r['name'] for r in allrows(c,'SELECT name FROM characters')}
    for txt in paragraphs:
        match=re.match(r'^([^:]{2,60}):\s*(.*)$',txt)
        if match and match.group(1).strip().upper() in castnames:
            translated.extend(['@'+castnames[match.group(1).strip().upper()],match.group(2),''])
        elif txt.upper().startswith(('SCENA:','SCENA ','#SCENA')):translated.extend(['/scena '+txt,''])
        else:translated.extend(['/azione '+txt,''])
    return {'text':'\n'.join(translated).strip(),'paragraphs':len(paragraphs),'note':'Verifica il testo nell’editor e premi Salva. Nulla è stato modificato automaticamente.'}

@router.get('/projects/{pid}/stats')
def stats(pid:str):
    with db() as c:
        lines=allrows(c,'''SELECT li.text,ch.name character,COALESCE(ov.actor_id,ch.actor_id) actor_id FROM lines li JOIN characters ch ON ch.id=li.character_id LEFT JOIN overrides ov ON ov.project_id=li.project_id AND ov.character_id=li.character_id WHERE li.project_id=? AND li.archived=0''',(pid,))
        actors={a['id']:a['name'] for a in allrows(c,'SELECT * FROM actors')}
        bychar={};byactor={}
        for l in lines:
            w=len(l['text'].split());e=bychar.setdefault(l['character'],{'lines':0,'words':0});e['lines']+=1;e['words']+=w
            an=actors.get(l['actor_id'],'Non assegnato');e=byactor.setdefault(an,{'lines':0,'words':0});e['lines']+=1;e['words']+=w
        return {'by_character':bychar,'by_actor':byactor,'total_lines':len(lines),'total_words':sum(len(x['text'].split()) for x in lines)}
@router.post('/lines/{lid}/takes')
async def add_take(lid:str,file:UploadFile=File(...),origin:str=Form('imported'),provisional:bool=Form(False),duration_hint:float|None=Form(None)):
    if origin not in ('imported','recorded','AI'):raise HTTPException(400,'Origine non valida')
    ext=Path(file.filename or 'take.wav').suffix.lower()
    if ext not in ('.wav','.mp3','.m4a','.ogg','.webm','.flac','.aac'):raise HTTPException(400,'Audio non supportato')
    with db() as c:
        line=get(c,'SELECT * FROM lines WHERE id=? AND archived=0',(lid,))
        if not line:raise HTTPException(404,'Battuta non trovata')
        n=c.execute('SELECT COUNT(*) FROM takes WHERE line_id=?',(lid,)).fetchone()[0]+1
        tid=uid();dest=ROOT/'projects'/line['project_id']/'takes'/lid/f'T{n:02d}_{tid}{ext}';dest.parent.mkdir(parents=True,exist_ok=True)
        count=0
        with dest.open('wb') as f:
            while chunk:=await file.read(1024*1024):
                count+=len(chunk)
                if count>200_000_000:dest.unlink(missing_ok=True);raise HTTPException(413,'File maggiore di 200 MB')
                f.write(chunk)
        if count==0:dest.unlink(missing_ok=True);raise HTTPException(400,'File vuoto')
        duration=float(duration_hint) if duration_hint is not None and .05<=duration_hint<=86400 else soundduration(dest)
        c.execute('INSERT INTO takes VALUES(?,?,?,?,?,?,?,?,?)',(tid,lid,f'Take {n:02d}',str(dest),origin,int(provisional),0,now(),duration))
        c.execute('UPDATE lines SET status=? WHERE id=?',('provisional' if provisional else 'ready',lid))
        project_id=line['project_id']
    # Commit before recalculating; no deferred timeline refresh from the UI.
    result=assemble(project_id)
    return {'take_id':tid,'duration':duration,'timeline':result}
@router.post('/clips/{cid}/rerecord')
async def rerecord_clip(cid:str,file:UploadFile=File(...),duration_hint:float|None=Form(None)):
    """Add a new take to this clip's line and replace ONLY this clip's source.

    Its track, start, gain, speed, fades and any manual placement survive.
    The old take stays in the library. Upload happens only after user preview.
    """
    ext=Path(file.filename or 'rerecord.webm').suffix.lower()
    if ext not in ('.wav','.mp3','.m4a','.ogg','.webm','.flac','.aac'):
        raise HTTPException(400,'Formato audio non supportato')
    if duration_hint is not None and not (.05<=duration_hint<=86400):
        raise HTTPException(400,'Durata audio non valida')
    with db() as c:
        clip=get(c,'SELECT * FROM clips WHERE id=?',(cid,))
        if not clip or clip['source_type']!='take':
            raise HTTPException(404,'Clip vocale non trovata')
        original=get(c,'SELECT * FROM takes WHERE id=?',(clip['source_id'],))
        if not original:raise HTTPException(404,'Take originale non trovata')
        line=get(c,'SELECT * FROM lines WHERE id=? AND archived=0',(original['line_id'],))
        if not line:raise HTTPException(404,'Battuta non trovata')
        # Retain a durable original; no automated assembler is invoked here.
        takeid=uid()
        n=c.execute('SELECT COUNT(*) FROM takes WHERE line_id=?',(line['id'],)).fetchone()[0]+1
        folder=ROOT/'projects'/line['project_id']/'takes'/line['id']
        folder.mkdir(parents=True,exist_ok=True)
        dest=folder/f'T{n:02d}_{takeid}{ext}'
        size=0
        try:
            with dest.open('xb') as output:
                while chunk:=await file.read(1024*1024):
                    size+=len(chunk)
                    if size>200_000_000:raise HTTPException(413,'Audio maggiore di 200 MB')
                    output.write(chunk)
            if size<256:raise HTTPException(400,'Registrazione troppo breve o vuota')
            duration=float(duration_hint) if duration_hint is not None else soundduration(dest)
            if duration<=0:raise HTTPException(400,'Durata audio non valida')
            speed=max(.01,float(clip['speed']))
            new_clip_duration=max(.05,duration/speed)
            c.execute('INSERT INTO takes(id,line_id,name,path,origin,provisional,preferred,created,duration) '
                      'VALUES(?,?,?,?,?,?,?,?,?)',
                      (takeid,line['id'],f'Take {n:02d}',str(dest),'recorded',0,0,now(),duration))
            c.execute('UPDATE clips SET source_id=?,offset=0,duration=?,fade_in=MIN(fade_in,?),'
                      'fade_out=MIN(fade_out,?),manual=1 WHERE id=?',
                      (takeid,new_clip_duration,new_clip_duration,new_clip_duration,cid))
            c.execute('UPDATE lines SET status=? WHERE id=?',('ready',line['id']))
        except Exception:
            dest.unlink(missing_ok=True)
            raise
    return {'ok':True,'take_id':takeid,'clip_id':cid,'duration':new_clip_duration,
            'old_take_retained':True,'start':clip['start'],'track_id':clip['track_id']}

@router.get('/takes/{tid}/audio')
def takeaudio(tid:str):
    with db() as c:
        rec=get(c,'SELECT path FROM takes WHERE id=?',(tid,))
        if not rec:raise HTTPException(404,'Take sconosciuta')
        f=Path(rec['path'])
        if not f.is_file():raise HTTPException(404,'Audio sorgente non trovato')
        return FileResponse(f,content_disposition_type='inline')
class TakePreferred(BaseModel):preferred:bool=True
@router.patch('/takes/{tid}/preferred')
def favorite_take(tid:str,p:TakePreferred):
    with db() as c:
        take=get(c,'SELECT * FROM takes WHERE id=?',(tid,))
        if not take:raise HTTPException(404,'Take inesistente')
        c.execute('UPDATE takes SET preferred=0 WHERE line_id=?',(take['line_id'],))
        if p.preferred:
            c.execute('UPDATE takes SET preferred=1 WHERE id=?',(tid,))
            project_id=get(c,'SELECT project_id FROM lines WHERE id=?',(take['line_id'],))['project_id']
    return {'ok':True,'timeline':assemble(project_id,reflow=True)}

class NewTrack(BaseModel):kind:str
@router.post('/projects/{pid}/tracks')
def add_track(pid:str,p:NewTrack):
    if p.kind not in KINDS:raise HTTPException(400,'Tipo di traccia non valido')
    with db() as c:
        if not get(c,'SELECT id FROM projects WHERE id=?',(pid,)):raise HTTPException(404,'Progetto non trovato')
        n=c.execute('SELECT COUNT(*) FROM tracks WHERE project_id=? AND kind=?',(pid,p.kind)).fetchone()[0]+1
        order=c.execute('SELECT COALESCE(MAX(ord),-1)+1 FROM tracks WHERE project_id=?',(pid,)).fetchone()[0]
        tid=uid();c.execute('INSERT INTO tracks(id,project_id,name,kind,ord) VALUES(?,?,?,?,?)',(tid,pid,f'{KINDS[p.kind]} {n}',p.kind,order))
        return {'track_id':tid}

class TrackState(BaseModel):
    muted:bool|None=None
    solo:bool|None=None

@router.patch('/tracks/{tid}/state')
def update_track_state(tid:str,p:TrackState):
    with db() as c:
        track=get(c,'SELECT * FROM tracks WHERE id=?',(tid,))
        if not track:raise HTTPException(404,'Traccia non trovata')
        changes={}
        if p.muted is not None:changes['muted']=int(p.muted)
        if p.solo is not None:changes['solo']=int(p.solo)
        for key,value in changes.items():c.execute(f'UPDATE tracks SET {key}=? WHERE id=?',(value,tid))
        return get(c,'SELECT * FROM tracks WHERE id=?',(tid,))

@router.delete('/tracks/{tid}')
def delete_track(tid:str):
    # Non elimina mai file audio, take o suoni della libreria.
    with db() as c:
        tr=get(c,'SELECT * FROM tracks WHERE id=?',(tid,))
        if not tr:raise HTTPException(404,'Traccia non trovata')
        n=c.execute('SELECT COUNT(*) FROM clips WHERE track_id=?',(tid,)).fetchone()[0]
        c.execute('DELETE FROM clips WHERE track_id=?',(tid,))
        c.execute('DELETE FROM tracks WHERE id=?',(tid,))
        c.execute('DELETE FROM generated_sounds WHERE clip_id NOT IN (SELECT id FROM clips)')
        return {'ok':True,'removed_clips':n}

class NewClip(BaseModel):source_id:str;source_type:str;track_id:str;start:float
@router.post('/projects/{pid}/clips')
def add_clip(pid:str,p:NewClip):
    if p.start<0:raise HTTPException(400,'Inizio negativo')
    if p.source_type not in ('take','sound'):raise HTTPException(400,'Sorgente sconosciuta')
    with db() as c:
        track=get(c,'SELECT * FROM tracks WHERE project_id=? AND id=?',(pid,p.track_id))
        if not track:raise HTTPException(400,'Traccia non valida')
        src=get(c,'SELECT * FROM '+('takes' if p.source_type=='take' else 'sounds')+' WHERE id=?',(p.source_id,))
        if not src:raise HTTPException(404,'Sorgente non trovata')
        if p.source_type=='take':
            l=get(c,'SELECT project_id FROM lines WHERE id=?',(src['line_id'],))
            if not l or l['project_id']!=pid:raise HTTPException(400,'Take di altro progetto')
        dur=src['duration'] if p.source_type=='take' else ensured_sound_duration(c,p.source_id)
        cid=uid();c.execute('INSERT INTO clips(id,project_id,source_id,source_type,track_id,start,duration,manual) VALUES(?,?,?,?,?,?,?,1)',(cid,pid,p.source_id,p.source_type,p.track_id,p.start,dur))
        return {'clip_id':cid}

# File Explorer -> timeline: import once and place atomically, preserving the user-chosen track.
@router.post('/projects/{pid}/clips/import')
async def import_external_clip(pid:str,file:UploadFile=File(...),track_id:str=Form(...),start:float=Form(...)):
    if not math.isfinite(start) or start<0:raise HTTPException(400,'Posizione non valida')
    ext=Path(file.filename or '').suffix.lower()
    if ext not in ('.wav','.mp3','.m4a','.ogg','.flac','.aac'):
        raise HTTPException(400,'Formato audio non supportato')
    with db() as c:
        if not get(c,'SELECT id FROM projects WHERE id=?',(pid,)):
            raise HTTPException(404,'Progetto non trovato')
        tr=get(c,'SELECT id,kind FROM tracks WHERE id=? AND project_id=?',(track_id,pid))
        if not tr:raise HTTPException(400,'Traccia non valida per questo progetto')
    source_id=uid();clip_id=uid()
    folder=ROOT/'library';folder.mkdir(parents=True,exist_ok=True)
    dest=folder/(source_id+ext);size=0
    try:
        with dest.open('xb') as stream:
            while chunk:=await file.read(1024*1024):
                size+=len(chunk)
                if size>200_000_000:raise HTTPException(413,'File troppo grande (massimo 200 MB)')
                stream.write(chunk)
        if not size:raise HTTPException(400,'File audio vuoto')
        duration=soundduration(dest)
        if not math.isfinite(duration) or duration<=0:
            raise HTTPException(400,'Non è stato possibile leggere la durata del file')
        # Voice and temporary tracks can host external audio too. No category restriction
        # is applied when placing the clip; only the library needs a valid kind.
        library_kind=tr['kind'] if tr['kind'] in ('sfx','music','ambient') else 'sfx'
        name=Path(file.filename or 'Audio esterno').stem[:250]
        with db() as c:
            if not get(c,'SELECT id FROM projects WHERE id=?',(pid,)) or not get(c,'SELECT id FROM tracks WHERE id=? AND project_id=?',(track_id,pid)):
                raise HTTPException(409,'Il progetto o la traccia non esiste più')
            c.execute('INSERT INTO sounds(id,name,path,kind,tag,created,duration) VALUES(?,?,?,?,?,?,?)',
                      (source_id,name,str(dest),library_kind,None,now(),duration))
            c.execute('INSERT INTO clips(id,project_id,source_id,source_type,track_id,start,duration,manual) VALUES(?,?,?,?,?,?,?,1)',
                      (clip_id,pid,source_id,'sound',track_id,start,duration))
        return {'clip_id':clip_id,'source_id':source_id,'name':name,'duration':duration,'start':start,'track_id':track_id}
    except Exception:
        dest.unlink(missing_ok=True)
        raise

class ClipEdit(BaseModel):
    track_id:str|None=None;start:float|None=None;offset:float|None=None;duration:float|None=None
    speed:float|None=None;gain:float|None=None;fade_in:float|None=None;fade_out:float|None=None
@router.patch('/clips/{cid}')
def clip_edit(cid:str,p:ClipEdit):
    values=p.model_dump(exclude_unset=True)
    with db() as c:
        clip=get(c,'SELECT * FROM clips WHERE id=?',(cid,))
        if not clip:raise HTTPException(404,'Clip non trovata')
        updated={**clip,**values}
        if updated['start']<0 or updated['offset']<0 or updated['duration']<=0:raise HTTPException(400,'Intervalli non validi')
        if updated['speed']<.5 or updated['speed']>2:raise HTTPException(400,'Velocità consentita: 50%–200%')
        if updated['gain']< -60 or updated['gain']>18:raise HTTPException(400,'Gain fuori intervallo')
        if min(updated['fade_in'],updated['fade_out'])<0 or max(updated['fade_in'],updated['fade_out'])>updated['duration']:raise HTTPException(400,'Fade maggiore della clip')
        if not get(c,'SELECT id FROM tracks WHERE id=? AND project_id=?',(updated['track_id'],clip['project_id'])):raise HTTPException(400,'Traccia non valida')
        src=source_for(c,updated)
        if not src:raise HTTPException(404,'File sorgente inesistente')
        available=src.get('duration') or soundduration(src['path'])
        if updated['offset']+updated['duration']*updated['speed']>available+.015:raise HTTPException(400,'Oltre i limiti del file sorgente')
        if values:
            fields=','.join(k+'=?' for k in values)
            c.execute('UPDATE clips SET '+fields+',manual=1 WHERE id=?',(*values.values(),cid))
    return {'ok':True}
@router.delete('/clips/{cid}')
def remove_clip(cid:str):
    with db() as c:c.execute('DELETE FROM clips WHERE id=?',(cid,))
    return {'ok':True}
class SplitData(BaseModel):position:float
@router.post('/clips/{cid}/split')
def split_clip(cid:str,p:SplitData):
    with db() as c:
        cl=get(c,'SELECT * FROM clips WHERE id=?',(cid,))
        if not cl:raise HTTPException(404,'Clip inesistente')
        left=p.position-cl['start'];right=cl['duration']-left
        if left<.03 or right<.03:raise HTTPException(400,'La testina deve trovarsi dentro la clip')
        # keep original source offset and trims; preserve meaningful fade endpoints
        c.execute('UPDATE clips SET duration=?,fade_out=0,manual=1 WHERE id=?',(left,cid))
        newid=uid()
        c.execute('''INSERT INTO clips(id,project_id,source_id,source_type,track_id,start,offset,duration,speed,gain,fade_in,fade_out,manual) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1)''',
                 (newid,cl['project_id'],cl['source_id'],cl['source_type'],cl['track_id'],p.position,cl['offset']+left*cl['speed'],right,cl['speed'],cl['gain'],0,cl['fade_out']))
        return {'clip_id':newid}

class BulkShift(BaseModel):
    ids:list[str]
    delta:float

@router.post('/projects/{pid}/clips/shift')
def shift_clips(pid:str,p:BulkShift):
    if len(p.ids)>5000:raise HTTPException(400,'Troppe clip')
    if not math.isfinite(p.delta) or abs(p.delta)>36000:raise HTTPException(400,'Spostamento non valido')
    with db() as c:
        for cid in set(p.ids):
            row=get(c,'SELECT start FROM clips WHERE id=? AND project_id=?',(cid,pid))
            if row:c.execute('UPDATE clips SET start=? WHERE id=?',(max(0,row['start']+p.delta),cid))
    return {'ok':True,'count':len(set(p.ids))}

@router.post('/projects/{pid}/assemble')
def assemble(pid:str,reflow:bool=False):
    """Reflow script-owned clips in screenplay order; preserve manually edited clips.

    Every /pausa is a silent gap; every sound occupies its media duration.
    The `manual` flag protects user-positioned clips. Sources never change.
    """
    with db() as c:
        snap=project_snapshot(c,pid)
        blocks,_,issues=parse_script(snap['project']['script'],c)
        lines=snap['lines']
        bykey={}
        for line in lines:bykey.setdefault((line['character_id'],line['scene'],line['text']),[]).append(line)
        tracks=snap['tracks'];clips=snap['clips'];cursor=0.;count=0
        slots={row['line_id']:row for row in allrows(c,'SELECT * FROM script_slots WHERE project_id=?',(pid,))}
        generated={row['block_key']:row['clip_id'] for row in allrows(c,'SELECT block_key,clip_id FROM generated_sounds WHERE project_id=?',(pid,))}
        used_generated=set();audio_number=0
        for block in blocks:
            if block['kind']=='pause':
                cursor+=block['duration'];continue
            if block['kind']=='line':
                bucket=bykey.get((block['character_id'],block['scene'],block['text'])) or []
                if not bucket:continue
                line=bucket.pop(0);takes=line['takes']
                top=next((take for take in takes if take['preferred']),takes[0] if takes else None)
                old_slot=slots.get(line['id'])
                # Keep previous slots when adding late recordings; reflow only
                # when the screenplay itself changes, not when a take arrives.
                duration=top['duration'] if top else (old_slot['duration'] if old_slot else max(1.2,min(5,len(line['text'])/15)))
                if old_slot and not reflow:
                    start=old_slot['start'];duration=old_slot['duration']
                else:start=cursor
                cursor=max(cursor,start+max(.05,duration)+.25)
                c.execute('INSERT OR REPLACE INTO script_slots(project_id,line_id,start,duration) VALUES(?,?,?,?)',(pid,line['id'],start,duration))
                related_ids={take['id'] for take in takes}
                existing=next((clip for clip in clips if clip['source_type']=='take' and clip['source_id'] in related_ids),None)
                if existing:
                    if reflow and not existing.get('manual'):
                        if top and line['status']!='rerecord':
                            kind='temp' if top['provisional'] else 'voice'
                            track=next((item for item in tracks if item['kind']==kind),None)
                            c.execute('UPDATE clips SET start=?,source_id=?,duration=?,track_id=COALESCE(?,track_id) WHERE id=?',
                                (start,top['id'],max(.05,top['duration']),track['id'] if track else None,existing['id']))
                            existing.update(start=start,source_id=top['id'],duration=top['duration'])
                        else:
                            c.execute('UPDATE clips SET start=? WHERE id=?',(start,existing['id']))
                            existing['start']=start
                    continue
                if not top or line['status']=='rerecord':continue
                kind='temp' if top['provisional'] else 'voice'
                track=next((item for item in tracks if item['kind']==kind),None)
                if not track:continue
                cid=uid()
                c.execute('INSERT INTO clips(id,project_id,source_id,source_type,track_id,start,duration) VALUES(?,?,?,?,?,?,?)',
                    (cid,pid,top['id'],'take',track['id'],start,max(.05,top['duration'])))
                clips.append({'id':cid,'track_id':track['id'],'start':start,'duration':duration,'source_type':'take','source_id':top['id'],'manual':0})
                count+=1
            elif block['kind'] in ('sfx','music','ambient'):
                audio_number+=1
                key=f'{block["kind"]}:{block["tag"]}:{audio_number}'
                used_generated.add(key)
                soundid=block.get('sound_id')
                if not soundid:
                    continue
                duration=max(.05,ensured_sound_duration(c,soundid))
                start=cursor
                cursor+=duration  # SFX is sequential: it must finish before a subsequent pause/voice.
                previous_id=generated.get(key)
                previous=next((q for q in clips if q['id']==previous_id),None)
                if previous:
                    if not previous.get('manual'):
                        c.execute('UPDATE clips SET start=? WHERE id=?',(start,previous_id))
                        previous['start']=start
                    continue
                # Old mapping may point to an archived clip. Recreate without touching manual edits.
                trackset=[t for t in tracks if t['kind']==block['kind']]
                chosen=next((t for t in trackset if not any(q['track_id']==t['id'] and q['start']<start+duration and q['start']+q['duration']>start for q in clips)),None)
                if chosen is None:
                    tid=uid();order=max((t['ord'] for t in tracks),default=0)+1
                    chosen={'id':tid,'kind':block['kind'],'name':f'{KINDS[block["kind"]]} {len(trackset)+1}','ord':order}
                    c.execute('INSERT INTO tracks(id,project_id,name,kind,ord) VALUES(?,?,?,?,?)',(tid,pid,chosen['name'],block['kind'],order))
                    tracks.append(chosen)
                cid=uid()
                c.execute('INSERT INTO clips(id,project_id,source_id,source_type,track_id,start,duration) VALUES(?,?,?,?,?,?,?)',
                    (cid,pid,soundid,'sound',chosen['id'],start,duration))
                c.execute('INSERT OR REPLACE INTO generated_sounds(project_id,block_key,clip_id) VALUES(?,?,?)',(pid,key,cid))
                generated[key]=cid
                clips.append({'id':cid,'track_id':chosen['id'],'start':start,'duration':duration,'source_type':'sound','source_id':soundid,'manual':0})
                count+=1
        # Remove stale automatically-generated SFX from script edits, but NEVER
        # delete manually moved/edit clips. Keep original source audio intact.
        for key,cid in generated.items():
            if key in used_generated:continue
            found=next((q for q in clips if q['id']==cid),None)
            if found and not found.get('manual'):
                c.execute('DELETE FROM clips WHERE id=?',(cid,))
            c.execute('DELETE FROM generated_sounds WHERE project_id=? AND block_key=?',(pid,key))
        return {'inserted':count,'issues':issues}


class SoundCreate(BaseModel):name:str;path:str;kind:str;tag:str|None=None
@router.post('/sounds')
def add_sound(p:SoundCreate):
    if p.kind not in ('sfx','music','ambient'):raise HTTPException(400,'Categoria non valida')
    f=Path(p.path).expanduser()
    if not f.is_file() or f.suffix.lower() not in ('.wav','.mp3','.m4a','.ogg','.flac','.aac'):raise HTTPException(400,'File audio non trovato o formato non valido')
    tag=(p.tag or '').strip() or None
    try:
        with db() as c:
            sid=uid();c.execute('INSERT INTO sounds(id,name,path,kind,tag,created) VALUES(?,?,?,?,?,?)',(sid,p.name.strip() or f.stem,str(f.resolve()),p.kind,tag,now()))
    except sqlite3.IntegrityError:raise HTTPException(409,'Tag già utilizzato')
    return {'sound_id':sid}
@router.get('/sounds')
def sounds():
    with db() as c:return allrows(c,'SELECT * FROM sounds ORDER BY name COLLATE NOCASE')
def _waveform(path, bins=180):
    p=Path(path)
    if not p.is_file():raise HTTPException(404,'File audio non trovato')
    stat=p.stat();cache=ROOT/'wave_cache';cache.mkdir(exist_ok=True)
    import hashlib
    key=hashlib.sha256(f'{p}:{stat.st_size}:{stat.st_mtime_ns}:{bins}'.encode()).hexdigest()
    file=cache/(key+'.json')
    if file.exists():return json.loads(file.read_text())
    if shutil.which('ffmpeg'):
        try:
            output=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-i',str(p),'-ac','1','-ar','3000','-f','f32le','-t','180','pipe:1'],capture_output=True,timeout=18,check=True).stdout
            values=array.array('f');values.frombytes(output[:len(output)//4*4])
            size=len(values);points=[]
            for i in range(bins):
                lo=i*size//bins;hi=(i+1)*size//bins
                step=max(1,(hi-lo)//48)
                points.append(round(min(1,max((abs(values[j]) for j in range(lo,hi,step)),default=0)),4))
            file.write_text(json.dumps(points));return points
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):pass
    try:
        import soundfile as sf
        with sf.SoundFile(str(p)) as audio:
            frames=audio.frames;points=[]
            for i in range(bins):
                audio.seek(int(i*frames/bins));block=audio.read(max(1,int(frames/bins)),dtype='float32',always_2d=True)
                points.append(round(float(max((abs(float(x)) for row in block[::max(1,len(block)//48)] for x in row),default=0)),4))
        file.write_text(json.dumps(points));return points
    except Exception:return None

@router.get('/takes/{tid}/waveform')
def take_waveform(tid:str):
    with db() as c:
        row=get(c,'SELECT path FROM takes WHERE id=?',(tid,))
        if not row:raise HTTPException(404,'Take non trovata')
    return {'peaks':_waveform(row['path'])}

@router.get('/sounds/{sid}/waveform')
def sound_waveform(sid:str):
    with db() as c:
        row=get(c,'SELECT path FROM sounds WHERE id=?',(sid,))
        if not row:raise HTTPException(404,'Suono non trovato')
    return {'peaks':_waveform(row['path'])}

@router.get('/sounds/{sid}/audio')
def soundaudio(sid:str):
    with db() as c:
        sound=get(c,'SELECT * FROM sounds WHERE id=?',(sid,))
        if not sound:raise HTTPException(404,'Suono inesistente')
        path=Path(sound['path'])
        if not path.is_file():raise HTTPException(404,'File sorgente mancante')
        return FileResponse(path,content_disposition_type='inline')
class SoundPatch(BaseModel):name:str|None=None;tag:str|None=None;path:str|None=None
@router.patch('/sounds/{sid}')
def patch_sound(sid:str,p:SoundPatch):
    vals=p.model_dump(exclude_unset=True)
    with db() as c:
        if not get(c,'SELECT id FROM sounds WHERE id=?',(sid,)):raise HTTPException(404,'Suono inesistente')
        if 'path' in vals and not Path(vals['path']).is_file():raise HTTPException(400,'File inesistente')
        if vals:
            try:c.execute('UPDATE sounds SET '+','.join(f'{k}=?' for k in vals)+' WHERE id=?',(*vals.values(),sid))
            except sqlite3.IntegrityError:raise HTTPException(409,'Tag già utilizzato')
    return {'ok':True}

@router.get('/projects/{pid}/export/manifest')
def manifest(pid:str):
    with db() as c:
        p=project_snapshot(c,pid)
        for cl in p['clips']:
            rec=source_for(c,cl);cl['source_path']=rec['path'] if rec else None
        raw=json.dumps(p,ensure_ascii=False,indent=2)
        return Response(raw,media_type='application/json',headers={'Content-Disposition':f'attachment; filename="{pid}_manifest.json"'})

@router.get('/projects/{pid}/export/aaf')
def export_aaf(pid:str):
    """AAF audio-only multitrack embedding. Resolve import still needs a desktop smoke test."""
    from aaf_export import export_embedded_aaf
    with db() as c:
        snap=project_snapshot(c,pid)
        sources={}
        for clip in snap['clips']:
            rec=source_for(c,clip)
            if not rec:raise HTTPException(404,'Audio non trovato per una clip della timeline')
            sources[clip['id']]=rec['path']
    out=ROOT/'projects'/pid/'export'/f'Maleduclasse_{pid}.aaf'
    try:
        export_embedded_aaf(out,snap['project']['title'],snap['tracks'],snap['clips'],sources)
    except (RuntimeError,ValueError,FileNotFoundError,TimeoutError) as exc:
        out.unlink(missing_ok=True)
        raise HTTPException(422,'AAF: '+str(exc)[:400])
    except Exception as exc:
        out.unlink(missing_ok=True)
        raise HTTPException(500,'AAF non generato: '+str(exc)[:240])
    return FileResponse(out,media_type='application/octet-stream',filename=out.name)

@router.get('/projects/{pid}/export/{format}')
def export_audio(pid:str,format:str):
    if format not in ('wav','mp3'):raise HTTPException(400,'Formato non supportato')
    ffmpeg_bin=shutil.which('ffmpeg')
    if not ffmpeg_bin:
        try:
            import imageio_ffmpeg
            ffmpeg_bin=imageio_ffmpeg.get_ffmpeg_exe()
        except Exception as exc:
            raise HTTPException(501,'Motore export FFmpeg non disponibile: installa le dipendenze della nuova versione o FFmpeg. '+str(exc)[:100])
    with db() as c:
        cl=allrows(c,'SELECT cl.*,tr.volume track_gain,tr.muted track_muted,tr.solo track_solo FROM clips cl JOIN tracks tr ON tr.id=cl.track_id WHERE cl.project_id=? ORDER BY cl.start',(pid,))
        any_solo=any(q['track_solo'] for q in cl)
        active=[]
        for q in cl:
            if q['track_muted'] or (any_solo and not q['track_solo']):continue
            rec=source_for(c,q)
            if rec and Path(rec['path']).is_file():active.append((q,rec['path']))
    if not active:raise HTTPException(400,'Nessun audio disponibile')
    if len(active)>120:raise HTTPException(400,'Questo exporter supporta massimo 120 clip: suddividi l’episodio oppure esporta una selezione')
    cmd=[ffmpeg_bin,'-hide_banner','-loglevel','error','-y']
    for q,path in active:cmd+=['-i',path]
    chains=[];ins=[]
    for i,(q,path) in enumerate(active):
        speed=q['speed'];dur=q['duration'];gain=q['gain']+q['track_gain']
        # input durations and offsets are in source time; audio speed changes duration.
        steps=f'[{i}:a]atrim=start={q["offset"]:.5f}:duration={dur*speed:.5f},asetpts=PTS-STARTPTS'
        if abs(speed-1)>.0001:steps+=f',atempo={speed:.5f}'
        steps+=f',aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume={gain:.3f}dB'
        if q['fade_in']>0:steps+=f',afade=t=in:st=0:d={q["fade_in"]:.5f}'
        if q['fade_out']>0:steps+=f',afade=t=out:st={max(0,dur-q["fade_out"]):.5f}:d={q["fade_out"]:.5f}'
        delay=round(q['start']*1000);steps+=f',adelay={delay}|{delay}[a{i}]';chains.append(steps);ins.append(f'[a{i}]')
    chains.append(''.join(ins)+f'amix=inputs={len(ins)}:duration=longest:normalize=0,alimiter=limit=0.95[out]')
    out=ROOT/'projects'/pid/'export';out.mkdir(parents=True,exist_ok=True)
    dest=out/f'preview.{format}'
    cmd+=['-filter_complex',';'.join(chains),'-map','[out]','-c:a','pcm_s16le' if format=='wav' else 'libmp3lame',str(dest)]
    try:subprocess.run(cmd,check=True,capture_output=True,timeout=180)
    except subprocess.CalledProcessError as e:raise HTTPException(500,'FFmpeg: '+e.stderr.decode(errors='replace')[-350:])
    except Exception as e:raise HTTPException(500,'Export non riuscito: '+str(e)[:200])
    return FileResponse(dest,filename=f'Maleduclasse_{pid}.{format}')

@router.get('/projects/{pid}/package')
def package(pid:str):
    with db() as c:
        snap=project_snapshot(c,pid)
        files=[]
        for q in snap['clips']:
            rec=source_for(c,q)
            if rec and Path(rec['path']).is_file():files.append(Path(rec['path']))
        for l in snap['lines']:
            for t in l['takes']:
                rec=get(c,'SELECT path FROM takes WHERE id=?',(t['id'],))
                if rec and Path(rec['path']).is_file():files.append(Path(rec['path']))
    folder=ROOT/'projects'/pid/'export';folder.mkdir(parents=True,exist_ok=True)
    out=folder/f'Maleduclasse_{pid}_backup.zip'
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('project_manifest.json',json.dumps(snap,ensure_ascii=False,indent=2))
        for i,f in enumerate(dict.fromkeys(files)):z.write(f,f'media/{i:04d}_{f.name}')
    return FileResponse(out,filename=out.name)
@router.post('/sounds/upload')
async def soundupload(file:UploadFile=File(...),kind:str=Form('sfx'),tag:str=Form('')):
    if kind not in ('sfx','music','ambient'):raise HTTPException(400,'Categoria non valida')
    ext=Path(file.filename or '').suffix.lower()
    if ext not in ('.wav','.mp3','.m4a','.ogg','.flac','.aac'):raise HTTPException(400,'Formato non valido')
    name=Path(file.filename).stem
    tid=uid();folder=ROOT/'library';folder.mkdir(parents=True,exist_ok=True)
    dest=folder/f'{tid}{ext}';size=0
    with dest.open('wb') as f:
        while chunk:=await file.read(1024*1024):
            size+=len(chunk)
            if size>200_000_000:dest.unlink(missing_ok=True);raise HTTPException(413,'File troppo grande')
            f.write(chunk)
    try:
        with db() as c:c.execute('INSERT INTO sounds(id,name,path,kind,tag,created) VALUES(?,?,?,?,?,?)',(tid,name,str(dest),kind,tag.strip() or None,now()))
    except sqlite3.IntegrityError:
        dest.unlink(missing_ok=True);raise HTTPException(409,'Tag già utilizzato')
    return {'id':tid}
@router.get('/preferences')
def preferences():
    with db() as c:
        folder=get(c,"SELECT value FROM settings WHERE key='sound_folder'")
    return {'sound_folder':folder['value'] if folder else ''}

class SoundScan(BaseModel):path:str;kind:str='sfx'
@router.post('/sounds/scan')
def scan_sounds(p:SoundScan):
    if p.kind not in ('sfx','music','ambient'):raise HTTPException(400,'Tipo non valido')
    folder=Path(p.path).expanduser()
    if not folder.is_dir():raise HTTPException(400,'Cartella locale non trovata')
    allowed={'.wav','.mp3','.m4a','.ogg','.flac','.aac'};added=0
    # No unbounded recursive drive scans; bounded to 3000 entries.
    candidates=[]
    for f in folder.rglob('*'):
        if len(candidates)>=3000:break
        if f.is_file() and f.suffix.lower() in allowed:candidates.append(f)
    with db() as c:
        current={r['path'] for r in allrows(c,'SELECT path FROM sounds')}
        for f in candidates:
            full=str(f.resolve())
            if full in current:continue
            c.execute('INSERT INTO sounds(id,name,path,kind,tag,created) VALUES(?,?,?,?,?,?)',(uid(),f.stem,full,p.kind,None,now()));added+=1
    with db() as c:c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('sound_folder',?)",(str(folder.resolve()),))
    return {'indexed':added,'scanned':len(candidates)}
class ClipSource(BaseModel):source_id:str;duration:float;offset:float
@router.patch('/clips/{cid}/source')
def clip_source(cid:str,p:ClipSource):
    with db() as c:
        clip=get(c,'SELECT * FROM clips WHERE id=?',(cid,))
        if not clip or clip['source_type']!='take':raise HTTPException(400,'Clip non modificabile')
        old=get(c,'SELECT line_id FROM takes WHERE id=?',(clip['source_id'],))
        new=get(c,'SELECT line_id,duration FROM takes WHERE id=?',(p.source_id,))
        if not old or not new or old['line_id']!=new['line_id']:raise HTTPException(400,'La take deve appartenere alla stessa battuta')
        if p.duration<=0 or p.offset<0 or p.offset+p.duration*clip['speed']>new['duration']+.01:raise HTTPException(400,'Durata take non valida')
        c.execute('UPDATE clips SET source_id=?,duration=?,offset=?,manual=1 WHERE id=?',(p.source_id,p.duration,p.offset,cid))
    return {'ok':True}
class TrackGain(BaseModel):volume:float
@router.patch('/tracks/{tid}')
def track_gain(tid:str,p:TrackGain):
    if not (-60<=p.volume<=18):raise HTTPException(400,'Volume fuori intervallo')
    with db() as c:c.execute('UPDATE tracks SET volume=? WHERE id=?',(p.volume,tid))
    return {'ok':True}


# 0.2.1: non-destructive take management and timeline history snapshots.
class TakeUpdate(BaseModel):
    provisional:bool|None=None

@router.patch('/takes/{tid}')
def update_take(tid:str,p:TakeUpdate):
    with db() as c:
        take=get(c,'SELECT * FROM takes WHERE id=?',(tid,))
        if not take:raise HTTPException(404,'Take inesistente')
        if p.provisional is not None:
            c.execute('UPDATE takes SET provisional=? WHERE id=?',(int(p.provisional),tid))
            others=allrows(c,'SELECT provisional FROM takes WHERE line_id=?',(take['line_id'],))
            c.execute('UPDATE lines SET status=? WHERE id=?',('provisional' if all(q['provisional'] for q in others) else 'ready',take['line_id']))
        project_id=get(c,'SELECT project_id FROM lines WHERE id=?',(take['line_id'],))['project_id']
    return {'ok':True,'timeline':assemble(project_id,reflow=True)}

@router.delete('/takes/{tid}')
def delete_take(tid:str):
    with db() as c:
        take=get(c,'SELECT * FROM takes WHERE id=?',(tid,))
        if not take:raise HTTPException(404,'Take inesistente')
        # Preserve original bytes in an archival trash directory, not permanent deletion.
        path=Path(take['path'])
        if path.is_file():
            trash=ROOT/'deleted_takes';trash.mkdir(parents=True,exist_ok=True)
            shutil.move(str(path),str(trash/(tid+path.suffix)))
        c.execute('DELETE FROM clips WHERE source_type="take" AND source_id=?',(tid,))
        c.execute('DELETE FROM takes WHERE id=?',(tid,))
        left=allrows(c,'SELECT provisional FROM takes WHERE line_id=?',(take['line_id'],))
        status='missing' if not left else 'provisional' if all(q['provisional'] for q in left) else 'ready'
        c.execute('UPDATE lines SET status=? WHERE id=?',(status,take['line_id']))
        project_id=get(c,'SELECT project_id FROM lines WHERE id=?',(take['line_id'],))['project_id']
    return {'ok':True,'archived':True,'timeline':assemble(project_id,reflow=True)}

class TimelineRestore(BaseModel):
    clips:list[dict]

@router.put('/projects/{pid}/timeline-state')
def restore_timeline(pid:str,p:TimelineRestore):
    if len(p.clips)>10000:raise HTTPException(400,'Troppe clip')
    with db() as c:
        if not get(c,'SELECT id FROM projects WHERE id=?',(pid,)):raise HTTPException(404,'Progetto inesistente')
        tracks={q['id'] for q in allrows(c,'SELECT id FROM tracks WHERE project_id=?',(pid,))}
        checked=[]
        for cl in p.clips:
            if cl.get('track_id') not in tracks or cl.get('source_type') not in ('take','sound'):
                raise HTTPException(400,'Clip/traccia non valida')
            if cl['source_type']=='take':
                src=get(c,'SELECT t.path,t.duration,l.project_id FROM takes t JOIN lines l ON l.id=t.line_id WHERE t.id=?',(cl['source_id'],))
                if not src or src['project_id']!=pid:raise HTTPException(400,'Take estranea al progetto')
            else:src=get(c,'SELECT path FROM sounds WHERE id=?',(cl['source_id'],))
            if not src:raise HTTPException(400,'Sorgente inesistente')
            duration=float(cl['duration']);speed=float(cl.get('speed',1));offset=float(cl.get('offset',0))
            if float(cl['start'])<0 or duration<=0 or speed<.5 or speed>2 or offset<0 or offset+duration*speed>float(src.get('duration') or soundduration(src['path']))+.02:
                raise HTTPException(400,'Durata fuori dai limiti del sorgente')
            checked.append((cl['id'],pid,cl['source_id'],cl['source_type'],cl['track_id'],float(cl['start']),offset,duration,speed,float(cl.get('gain',0)),float(cl.get('fade_in',0)),float(cl.get('fade_out',0)),int(cl.get('manual',1))))
        c.execute('DELETE FROM clips WHERE project_id=?',(pid,))
        c.executemany('INSERT INTO clips(id,project_id,source_id,source_type,track_id,start,offset,duration,speed,gain,fade_in,fade_out,manual) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',checked)
    return {'ok':True,'count':len(checked)}

@router.get('/projects/{pid}/sync-stamp')
def sync_stamp(pid: str):
    """Small read-only fingerprint for the desktop UI; avoids costly full-project polling."""
    if not re.fullmatch(r'[a-f0-9]{16}',pid):
        raise HTTPException(400,'ID progetto non valido')
    import hashlib
    with db() as c:
        p=get(c,'SELECT revision,updated FROM projects WHERE id=?',(pid,))
        if not p:raise HTTPException(404,'Progetto non trovato')
        actor_rows=allrows(c,'SELECT id,name FROM actors ORDER BY id')
        character_rows=allrows(c,'SELECT id,name,actor_id FROM characters ORDER BY id')
        take_rows=allrows(c,'''SELECT t.id,t.provisional,t.preferred,t.path FROM takes t
          JOIN lines l ON l.id=t.line_id WHERE l.project_id=? AND l.archived=0 ORDER BY t.id''',(pid,))
    signature=json.dumps([actor_rows,character_rows,take_rows],ensure_ascii=False,sort_keys=True)
    return {'revision':p['revision'],'updated':p['updated'],
            'linked_data_sha':hashlib.sha256(signature.encode('utf-8')).hexdigest()[:20]}
