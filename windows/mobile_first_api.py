"""Mobile-first, conflict-safe LAN synchronization.
Android creates projects/cast/scripts offline and pushes the source snapshots before audio.
Only available via existing /api/sync authenticated LAN router.
Never exposes desktop editing API or sound library to LAN.
"""
from __future__ import annotations
import re
import json
import hashlib
import sqlite3
from pathlib import Path
from fastapi import APIRouter, Header, HTTPException, UploadFile, File
from pydantic import BaseModel, Field
from typing import Optional
from v2 import ROOT, db, get, allrows, uid, now, parse_script, assemble, character_avatar_url, get_character_avatar, upload_character_avatar, soundaudio
from sync_api import auth, ensure_schema

router = APIRouter(prefix='/api/sync', tags=['Mobile-first Android'])
IDENT = re.compile(r'^[a-f0-9]{16}$')

def valid_id(value, label='ID'):
    if not IDENT.fullmatch(value):
        raise HTTPException(400, f'{label} non valido')

def clean_name(name):
    value = name.strip()
    if not value or len(value) > 150: raise HTTPException(400, 'Nome vuoto o troppo lungo')
    return value

class ActorData(BaseModel):
    id: str
    name: str

class CharacterData(BaseModel):
    id: str
    name: str
    actor_id: Optional[str] = None

class OverrideData(BaseModel):
    character_id: str
    actor_id: Optional[str] = None

class DialogueData(BaseModel):
    id: str
    ordinal: int
    scene: str
    character_id: str
    text: str

class MobileProject(BaseModel):
    project_id: str
    title: str
    script: str = Field(max_length=1_000_000)
    base_revision: Optional[int] = None
    base_updated: Optional[str] = None
    cast_hash: Optional[str] = None
    actors: list[ActorData] = Field(default_factory=list, max_length=300)
    characters: list[CharacterData] = Field(default_factory=list, max_length=700)
    overrides: list[OverrideData] = Field(default_factory=list, max_length=700)
    lines: list[DialogueData] = Field(default_factory=list, max_length=2000)

def cast_fingerprint(actors, characters):
    minimal = {
        'actors': sorted([{'id':a['id'],'name':a['name']} for a in actors], key=lambda a:a['id']),
        'characters': sorted([{'id':ch['id'],'name':ch['name'],'actor_id':ch.get('actor_id')} for ch in characters],key=lambda ch:ch['id'])
    }
    return hashlib.sha256(json.dumps(minimal,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()

def current_cast(c):
    actors=allrows(c,'SELECT id,name FROM actors ORDER BY id')
    chars=allrows(c,'SELECT id,name,actor_id FROM characters ORDER BY id')
    return actors,chars,cast_fingerprint(actors,chars)

class CastPatch(BaseModel):
    base_hash: str
    actors: list[ActorData] = Field(max_length=300)
    characters: list[CharacterData] = Field(max_length=700)

@router.put('/cast')
def sync_cast(p:CastPatch, x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key)
    if not re.fullmatch(r'[0-9a-f]{64}',p.base_hash):raise HTTPException(400,'Hash cast non valido')
    with db() as c:
        original_actors,original_characters,current_hash=current_cast(c)
        if p.base_hash!=current_hash:raise HTTPException(409,'Cast modificato sull’altro dispositivo: nessun dato sovrascritto')
        a_ids=set();a_names=set();ch_ids=set();ch_names=set()
        for a in p.actors:
            valid_id(a.id,'ID doppiatore');name=clean_name(a.name).casefold()
            if a.id in a_ids or name in a_names:raise HTTPException(400,'Doppiatore duplicato')
            a_ids.add(a.id);a_names.add(name)
        for ch in p.characters:
            valid_id(ch.id,'ID personaggio');name=clean_name(ch.name).casefold()
            if ch.id in ch_ids or name in ch_names:raise HTTPException(400,'Personaggio duplicato')
            if ch.actor_id and ch.actor_id not in a_ids:raise HTTPException(409,'Doppiatore assegnato non esiste più')
            ch_ids.add(ch.id);ch_names.add(name)
        for old in original_characters:
            if old['id'] in ch_ids:continue
            if get(c,'SELECT id FROM lines WHERE character_id=? LIMIT 1',(old['id'],)) or get(c,'SELECT project_id FROM overrides WHERE character_id=? LIMIT 1',(old['id'],)):
                raise HTTPException(409,f'Personaggio {old["name"]} utilizzato nei copioni: eliminazione bloccata')
        for old in original_actors:
            if old['id'] in a_ids:continue
            if any(ch.actor_id==old['id'] for ch in p.characters) or get(c,'SELECT project_id FROM overrides WHERE actor_id=? LIMIT 1',(old['id'],)):
                raise HTTPException(409,f'Doppiatore {old["name"]} utilizzato: eliminazione bloccata')
        # Unique names in SQLite cannot be overwritten safely by arbitrary renames/swaps.
        # A two-phase update protects against temporary UNIQUE collisions.
        for old in original_characters:
            if old['id'] not in ch_ids:c.execute('DELETE FROM characters WHERE id=?',(old['id'],))
        for old in original_actors:
            if old['id'] not in a_ids:c.execute('DELETE FROM actors WHERE id=?',(old['id'],))
        for a in p.actors:
            c.execute('INSERT INTO actors(id,name) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name',(a.id,a.name.strip()))
        for ch in p.characters:
            c.execute('INSERT INTO characters(id,name,actor_id) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,actor_id=excluded.actor_id',
                      (ch.id,ch.name.strip(),ch.actor_id))
        _,_,updated_hash=current_cast(c)
    return {'ok':True,'cast_hash':updated_hash}

@router.post('/completed')
def completed(x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key)
    stamp = now()
    with db() as c:
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('last_android_sync',?)", (stamp,))
    return {'synced_at': stamp}


@router.get('/state')
def state(x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key)
    with db() as c:
        return {
            'version': 2,
            'projects': allrows(c, 'SELECT id,title,revision,updated FROM projects ORDER BY updated DESC'),
            'actors': allrows(c, 'SELECT id,name FROM actors ORDER BY name COLLATE NOCASE'),
            'characters': allrows(c,'SELECT id,name,actor_id FROM characters ORDER BY name COLLATE NOCASE'),
            'avatar_urls': {row['id']: character_avatar_url(row['id']) for row in allrows(c, 'SELECT id FROM characters')},
            'cast_hash': current_cast(c)[2]
        }

@router.get('/characters/{cid}/avatar')
def download_avatar(cid: str, x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key)
    return get_character_avatar(cid)


@router.post('/characters/{cid}/avatar')
async def upload_avatar(cid: str, file: UploadFile = File(...), x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key)
    return await upload_character_avatar(cid, file)


@router.get('/sfx')
def sfx_library(x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key)
    with db() as c:
        return {'sounds': allrows(c, "SELECT id,name,tag FROM sounds WHERE kind='sfx' ORDER BY name COLLATE NOCASE")}


@router.get('/sfx/{sid}/audio')
def sfx_audio(sid: str, x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key)
    valid_id(sid)
    with db() as c:
        if not get(c, "SELECT id FROM sounds WHERE id=? AND kind='sfx'", (sid,)):
            raise HTTPException(404, 'Effetto sonoro non trovato')
    return soundaudio(sid)


class SfxTag(BaseModel):
    tag: str
    previous_tag: Optional[str] = None


@router.post('/sfx/{sid}/tag')
def sfx_tag(sid: str, payload: SfxTag, x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key)
    valid_id(sid)
    tag = clean_name(payload.tag)
    if any(char in tag for char in '\r\n'):
        raise HTTPException(400, 'Il tag deve stare su una riga')
    try:
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            row = get(c, "SELECT tag FROM sounds WHERE id=? AND kind='sfx'", (sid,))
            if not row:
                raise HTTPException(404, 'Effetto sonoro non trovato')
            if row['tag'] != payload.previous_tag:
                raise HTTPException(409, 'Tag modificato sul PC. Riapri la libreria.')
            c.execute('UPDATE sounds SET tag=? WHERE id=?', (tag, sid))
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, 'Tag già utilizzato') from error
    return {'tag': tag}


@router.get('/projects/{pid}/full')
def full_project(pid: str, x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key);valid_id(pid)
    with db() as c:
        p=get(c,'SELECT id,title,script,revision,updated FROM projects WHERE id=?',(pid,))
        if not p:raise HTTPException(404,'Progetto non trovato')
        return {
            'project_id': p['id'], 'title':p['title'], 'script':p['script'],
            'revision':p['revision'], 'updated':p['updated'],
            'lines':allrows(c,'''SELECT id,ordinal,scene,character_id,text,status FROM lines
                         WHERE project_id=? AND archived=0 ORDER BY ordinal''',(pid,)),
            'overrides':allrows(c,'SELECT character_id,actor_id FROM overrides WHERE project_id=?',(pid,)),
            'actors':allrows(c,'SELECT id,name FROM actors ORDER BY name COLLATE NOCASE'),
            'characters':allrows(c,'SELECT id,name,actor_id FROM characters ORDER BY name COLLATE NOCASE')
        }

@router.post('/projects/upsert')
def save_mobile_project(payload: MobileProject, x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key)
    pid=payload.project_id;valid_id(pid,'ID progetto')
    title=clean_name(payload.title)
    if len(payload.script)>1_000_000:raise HTTPException(413,'Copione troppo grande')
    actor_ids=set();character_ids=set();line_ids=set()
    for a in payload.actors:
        valid_id(a.id,'ID doppiatore');clean_name(a.name)
        if a.id in actor_ids:raise HTTPException(400,'Doppiatore duplicato')
        actor_ids.add(a.id)
    for ch in payload.characters:
        valid_id(ch.id,'ID personaggio');clean_name(ch.name)
        if ch.actor_id:valid_id(ch.actor_id,'ID doppiatore assegnato')
        if ch.id in character_ids:raise HTTPException(400,'Personaggio duplicato')
        character_ids.add(ch.id)
    for l in payload.lines:
        valid_id(l.id,'ID battuta');valid_id(l.character_id,'ID personaggio della battuta')
        if l.id in line_ids:raise HTTPException(400,'Battuta duplicata')
        if len(l.text)>25000 or len(l.scene)>300:raise HTTPException(400,'Battuta troppo lunga')
        line_ids.add(l.id)
    if [l.ordinal for l in payload.lines] != list(range(len(payload.lines))):
        raise HTTPException(400,'Ordine battute non valido')

    with db() as c:
        if payload.cast_hash is not None and payload.cast_hash!=current_cast(c)[2]:
            raise HTTPException(409,'Cast aggiornato sul PC: sincronizza prima il cast')
        existing=get(c,'SELECT * FROM projects WHERE id=?',(pid,))
        if existing:
            if payload.base_revision is None:
                raise HTTPException(409,'Progetto già presente: importa la versione PC e risolvi eventuali conflitti')
            if existing['revision'] != payload.base_revision:
                raise HTTPException(409,'CONFLITTO: il progetto PC ha una revisione più recente. Nessun dato è stato sovrascritto.')
            if payload.base_updated and existing['updated'] != payload.base_updated:
                raise HTTPException(409,'CONFLITTO: progetto PC modificato dopo il tuo ultimo download. Nessun dato sovrascritto.')
        elif payload.base_revision not in (None,0):
            raise HTTPException(409,'Progetto assente sul PC ma revisione remota non iniziale')

        # Actors/characters are shared globally across episodes. Resolve by ID, never remap silently.
        for a in payload.actors:
            other=get(c,'SELECT id FROM actors WHERE name=? AND id!=?',(a.name.strip(),a.id))
            if other:raise HTTPException(409,f'Doppiatore "{a.name}" già presente sul PC con un altro ID')
            prev=get(c,'SELECT id FROM actors WHERE id=?',(a.id,))
            if prev:c.execute('UPDATE actors SET name=? WHERE id=?',(a.name.strip(),a.id))
            else:c.execute('INSERT INTO actors(id,name) VALUES(?,?)',(a.id,a.name.strip()))
        for ch in payload.characters:
            other=get(c,'SELECT id FROM characters WHERE name=? AND id!=?',(ch.name.strip(),ch.id))
            if other:raise HTTPException(409,f'Personaggio "{ch.name}" già presente con un altro ID')
            if ch.actor_id and not get(c,'SELECT id FROM actors WHERE id=?',(ch.actor_id,)):
                raise HTTPException(409,'Doppiatore del personaggio non trovato')
            prev=get(c,'SELECT id FROM characters WHERE id=?',(ch.id,))
            if prev:c.execute('UPDATE characters SET name=?,actor_id=? WHERE id=?',(ch.name.strip(),ch.actor_id,ch.id))
            else:c.execute('INSERT INTO characters(id,name,actor_id) VALUES(?,?,?)',(ch.id,ch.name.strip(),ch.actor_id))

        # Verify that exact mobile line IDs map to the same structure as the desktop parser.
        _,parsed,issues=parse_script(payload.script,c)
        errors=[e for e in issues if e['level']=='error']
        if errors:raise HTTPException(422,{'message':'Errori nel copione','issues':errors[:20]})
        if len(parsed)!=len(payload.lines):raise HTTPException(422,'Il testo e le battute non corrispondono')
        for actual,sent in zip(parsed,payload.lines):
            if (actual['text']!=sent.text or actual['scene']!=sent.scene or actual['character_id']!=sent.character_id):
                raise HTTPException(422,'Incoerenza nel testo delle battute: aggiorna il copione sul telefono')

        if existing:
            previous=allrows(c,'SELECT * FROM lines WHERE project_id=? AND archived=0',(pid,))
            old_by_id={l['id']:l for l in previous}
            # A stable ID cannot belong to a different project, even if it was archived.
            for l in payload.lines:
                prior=get(c,'SELECT project_id FROM lines WHERE id=?',(l.id,))
                if prior and prior['project_id']!=pid:raise HTTPException(409,'ID battuta già usato da altro progetto')
            history=ROOT/'projects'/pid/'history';history.mkdir(parents=True,exist_ok=True)
            if existing['script']!=payload.script:
                (history/f'mobile_before_rev_{existing["revision"]:05d}.txt').write_text(existing['script'],encoding='utf-8')
            for old in previous:
                if old['id'] not in line_ids:
                    c.execute('UPDATE lines SET archived=1 WHERE id=?',(old['id'],))
                    c.execute('DELETE FROM clips WHERE project_id=? AND source_type="take" AND source_id IN (SELECT id FROM takes WHERE line_id=?)',(pid,old['id']))
        else:
            c.execute('INSERT INTO projects(id,title,created,updated,script,revision) VALUES(?,?,?,?,?,0)',(pid,title,now(),now(),''))
            for i,(kind,name) in enumerate([('voice','VOCE 1'),('temp','PROVVISORI 1'),('sfx','SFX 1'),('ambient','AMBIENTE 1'),('music','MUSICA 1')]):
                c.execute('INSERT INTO tracks(id,project_id,name,kind,ord) VALUES(?,?,?,?,?)',(uid(),pid,name,kind,i))
            old_by_id={}

        for l in payload.lines:
            old=old_by_id.get(l.id)
            if old:
                changed=(old['text']!=l.text or old['character_id']!=l.character_id)
                status='rerecord' if changed else old['status']
                c.execute('UPDATE lines SET archived=0,ordinal=?,scene=?,character_id=?,text=?,status=? WHERE id=?',
                          (l.ordinal,l.scene,l.character_id,l.text,status,l.id))
                if changed:
                    c.execute('DELETE FROM clips WHERE project_id=? AND source_type="take" AND source_id IN (SELECT id FROM takes WHERE line_id=?)',(pid,l.id))
            else:
                c.execute('INSERT INTO lines(id,project_id,ordinal,scene,character_id,text) VALUES(?,?,?,?,?,?)',
                          (l.id,pid,l.ordinal,l.scene,l.character_id,l.text))
        c.execute('DELETE FROM overrides WHERE project_id=?',(pid,))
        for override in payload.overrides:
            valid_id(override.character_id,'ID personaggio override')
            if not get(c,'SELECT id FROM characters WHERE id=?',(override.character_id,)):
                raise HTTPException(422,'Personaggio override non trovato')
            if override.actor_id:
                valid_id(override.actor_id,'ID doppiatore override')
                if not get(c,'SELECT id FROM actors WHERE id=?',(override.actor_id,)):
                    raise HTTPException(422,'Doppiatore override non trovato')
                c.execute('INSERT INTO overrides(project_id,character_id,actor_id) VALUES(?,?,?)',(pid,override.character_id,override.actor_id))
        revision=(existing['revision']+1 if existing else 1)
        updated=now()
        c.execute('UPDATE projects SET title=?,script=?,revision=?,updated=? WHERE id=?',(title,payload.script,revision,updated,pid))
        return {'ok':True,'project_id':pid,'revision':revision,'updated':updated,'lines':len(payload.lines),'issues':issues}

@router.post('/projects/{pid}/assemble')
def assemble_from_mobile(pid: str, x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key);valid_id(pid)
    with db() as c:
        if not get(c,'SELECT id FROM projects WHERE id=?',(pid,)):
            raise HTTPException(404,'Progetto non trovato')
    result=assemble(pid)
    return {'ok':True,**result}

class MobileTakeState(BaseModel):
    device_id: str
    upload_id: str
    preferred: bool = False
    provisional: bool = False

@router.post('/projects/{pid}/take-state')
def update_mobile_take_state(pid: str, payload: MobileTakeState, x_maf_key: Optional[str] = Header(None)):
    auth(x_maf_key);valid_id(pid)
    with db() as c:
        ensure_schema(c)
        rec=get(c,'SELECT line_id,take_id FROM mobile_uploads WHERE project_id=? AND device_id=? AND upload_id=?',
                (pid,payload.device_id,payload.upload_id))
        if not rec:raise HTTPException(404,'Take non sincronizzata')
        if payload.preferred:
            c.execute('UPDATE takes SET preferred=0 WHERE line_id=?',(rec['line_id'],))
        c.execute('UPDATE takes SET preferred=?,provisional=? WHERE id=?',
                  (int(payload.preferred),int(payload.provisional),rec['take_id']))
        if payload.preferred:
            c.execute('UPDATE lines SET status=? WHERE id=?',('provisional' if payload.provisional else 'ready',rec['line_id']))
        return {'ok':True}

class MobileTakeDelete(BaseModel):
    device_id: str
    upload_id: str

@router.post('/projects/{pid}/take-delete')
def delete_mobile_take(pid:str, payload:MobileTakeDelete, x_maf_key:Optional[str]=Header(None)):
    auth(x_maf_key);valid_id(pid)
    with db() as c:
        ensure_schema(c)
        rec=get(c,'SELECT line_id,take_id FROM mobile_uploads WHERE project_id=? AND device_id=? AND upload_id=?',
                (pid,payload.device_id,payload.upload_id))
        if not rec:return {'ok':True,'already_deleted':True}
        take=get(c,'SELECT path FROM takes WHERE id=?',(rec['take_id'],))
        c.execute('DELETE FROM clips WHERE project_id=? AND source_type="take" AND source_id=?',(pid,rec['take_id']))
        c.execute('DELETE FROM takes WHERE id=?',(rec['take_id'],))
        c.execute('DELETE FROM mobile_uploads WHERE project_id=? AND device_id=? AND upload_id=?',
                  (pid,payload.device_id,payload.upload_id))
        existing=get(c,'SELECT id FROM takes WHERE line_id=?',(rec['line_id'],))
        c.execute('UPDATE lines SET status=? WHERE id=?',('ready' if existing else 'missing',rec['line_id']))
        if take:
            # Source file is recoverable from local project backup rather than immediately unlinked.
            source=Path(take['path']);archive=ROOT/'projects'/pid/'deleted_takes'
            if source.is_file():
                archive.mkdir(parents=True,exist_ok=True)
                source.rename(archive/source.name)
        return {'ok':True}
