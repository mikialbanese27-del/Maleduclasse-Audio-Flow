"""Portable episode, cast and recording archives."""
import io
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from cast_backup import export_cast, import_cast
from mobile_first_api import valid_id
from v2 import ROOT, allrows, db, get, now, soundduration, uid

router = APIRouter(prefix='/api/v2')
FORMAT = 'maleduclasse.backup'
AUDIO = {'.wav', '.mp3', '.m4a', '.ogg', '.flac', '.aac'}


@router.get('/backup/full')
def export_full():
    with tempfile.NamedTemporaryFile(dir=ROOT, suffix='.zip', delete=False) as file:
        path = Path(file.name)
    try:
        with db() as c, zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            c.execute('BEGIN')
            archive.writestr('cast.json', export_cast().body)
            projects = []
            for project in allrows(c, 'SELECT id AS project_id,title,script FROM projects'):
                pid = project['project_id']
                project['lines'] = allrows(c, 'SELECT id,ordinal,scene,character_id,text,status FROM lines WHERE project_id=? AND archived=0 ORDER BY ordinal', (pid,))
                project['overrides'] = allrows(c, 'SELECT character_id,actor_id FROM overrides WHERE project_id=?', (pid,))
                project['takes'] = []
                for line in project['lines']:
                    for record in allrows(c, 'SELECT id,name,path,provisional,preferred FROM takes WHERE line_id=?', (line['id'],)):
                        source = Path(record.pop('path'))
                        if not source.is_file():
                            raise HTTPException(409, f'Registrazione mancante: {source.name}')
                        # Older imports may retain nonstandard file extensions.
                        suffix = source.suffix.lower()
                        if suffix not in AUDIO:
                            raise HTTPException(409, f'Formato audio non supportato: {suffix}')
                        record['line_id'] = line['id']
                        record['entry'] = f"media/{pid}/{line['id']}/{record['id']}{suffix}"
                        archive.write(source, record['entry'])
                        project['takes'].append(record)
                project['windows'] = {
                    table: allrows(c, f'SELECT * FROM {table} WHERE project_id=?', (pid,))
                    for table in ('tracks', 'clips', 'markers', 'script_slots', 'generated_sounds')
                }
                projects.append(project)
            sounds = []
            for sound in allrows(c, 'SELECT * FROM sounds'):
                source = Path(sound.pop('path'))
                if not source.is_file():
                    raise HTTPException(409, f'File di libreria mancante: {source.name}')
                sound['entry'] = f"library/{sound['id']}{source.suffix.lower()}"
                archive.write(source, sound['entry'])
                sounds.append(sound)
            archive.writestr('manifest.json', json.dumps({
                'format': FORMAT, 'version': 1, 'projects': projects, 'windows_sounds': sounds
            }, ensure_ascii=False))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return FileResponse(path, filename='Maleduclasse_backup.zip', background=BackgroundTask(path.unlink, missing_ok=True))


def read_json(archive, name, maximum):
    with archive.open(name) as entry:
        raw = entry.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError(f'{name} troppo grande')
    return raw, json.loads(raw)


@router.post('/backup/full')
def import_full(file: UploadFile = File(...)):
    restored = []
    try:
        with zipfile.ZipFile(file.file) as archive, tempfile.TemporaryDirectory(dir=ROOT) as folder:
            stage = Path(folder)
            _, manifest = read_json(archive, 'manifest.json', 32 * 1024 * 1024)
            if manifest['format'] != FORMAT or manifest['version'] != 1:
                raise ValueError('Formato o versione del backup non supportati')
            cast_bytes, cast = read_json(archive, 'cast.json', 64 * 1024 * 1024)
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise ValueError('Il backup contiene file duplicati')
            character_ids = {row['id'] for row in cast['characters']}
            actor_ids = {row['id'] for row in cast['actors']}
            plans = []
            for project in manifest['projects']:
                pid = uid()
                title, script = project['title'], project['script']
                if not isinstance(title, str) or not title.strip() or not isinstance(script, str):
                    raise ValueError('Progetto non valido')
                source_id = project['project_id']
                valid_id(source_id)
                lines = {}
                for line in project['lines']:
                    lid = line['id']
                    valid_id(lid)
                    if lid in lines or line['character_id'] not in character_ids:
                        raise ValueError('Battuta o personaggio non valido')
                    if not isinstance(line['text'], str) or not isinstance(line['scene'], str):
                        raise ValueError('Battuta non valida')
                    lines[lid] = uid()
                for row in project['overrides']:
                    if row['character_id'] not in character_ids or row['actor_id'] not in actor_ids:
                        raise ValueError('Assegnazione non valida')
                takes = []
                for record in project['takes']:
                    lid = record['line_id']
                    valid_id(record['id'])
                    entry = record['entry']
                    suffix = Path(entry).suffix.lower()
                    if suffix not in AUDIO or entry != f"media/{source_id}/{lid}/{record['id']}{suffix}":
                        raise ValueError('Percorso della registrazione non valido')
                    if lid not in lines or archive.getinfo(entry).file_size > 200_000_000:
                        raise ValueError('Registrazione non valida')
                    take_id = uid()
                    target = stage / f'{take_id}{suffix}'
                    with archive.open(entry) as source, target.open('xb') as output:
                        shutil.copyfileobj(source, output)
                    takes.append((record, take_id, target, soundduration(target)))
                plans.append((project, pid, lines, takes))
            sound_plans = []
            for sound in manifest.get('windows_sounds', []):
                sid = sound['id']
                valid_id(sid)
                entry = sound['entry']
                suffix = Path(entry).suffix.lower()
                if not suffix or len(suffix) > 10 or entry != f'library/{sid}{suffix}':
                    raise ValueError('Percorso suono non valido')
                if archive.getinfo(entry).file_size > 200_000_000:
                    raise ValueError('Suono troppo grande')
                target = stage / f'{uid()}{suffix}'
                with archive.open(entry) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output)
                sound_plans.append((sound, target))
            import_cast(UploadFile(io.BytesIO(cast_bytes)))
            try:
                with db() as c:
                    c.execute('BEGIN IMMEDIATE')
                    sound_ids = restore_sounds(c, sound_plans, restored)
                    for project, pid, lines, takes in plans:
                        stamp = now()
                        c.execute('INSERT INTO projects(id,title,created,updated,script) VALUES(?,?,?,?,?)',
                                  (pid, project['title'], stamp, stamp, project['script']))
                        for index, (kind, name) in enumerate((('voice', 'VOCE 1'), ('temp', 'PROVVISORI 1'), ('sfx', 'SFX 1'), ('ambient', 'AMBIENTE 1'), ('music', 'MUSICA 1'))):
                            c.execute('INSERT INTO tracks(id,project_id,name,kind,ord) VALUES(?,?,?,?,?)',
                                      (uid(), pid, name, kind, index))
                        if project.get('windows'):
                            c.execute('DELETE FROM tracks WHERE project_id=?', (pid,))
                        project_folder = ROOT / 'projects' / pid
                        project_folder.mkdir(parents=True, exist_ok=False)
                        restored.append(project_folder)
                        for ordinal, line in enumerate(project['lines']):
                            c.execute('INSERT INTO lines(id,project_id,ordinal,scene,character_id,text,status) VALUES(?,?,?,?,?,?,?)',
                                      (lines[line['id']], pid, ordinal, line['scene'], line['character_id'], line['text'], line.get('status') or 'missing'))
                        for row in project['overrides']:
                            c.execute('INSERT OR REPLACE INTO overrides VALUES(?,?,?)', (pid, row['character_id'], row['actor_id']))
                        take_ids = {}
                        for record, tid, source, duration in takes:
                            take_ids[record['id']] = tid
                            lid = lines[record['line_id']]
                            dest = project_folder / 'takes' / lid / source.name
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            source.replace(dest)
                            c.execute('INSERT INTO takes VALUES(?,?,?,?,?,?,?,?,?)',
                                      (tid, lid, str(record['name']), str(dest), 'backup', int(bool(record['provisional'])),
                                       int(bool(record['preferred'])), stamp, duration))
                        if windows := project.get('windows'):
                            restore_timeline(c, windows, pid, lines, take_ids, sound_ids)
            except Exception:
                for path in restored:
                    shutil.rmtree(path)
                raise
            return {'ok': True, 'projects': len(plans)}
    except (ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        raise HTTPException(400, f'Backup non valido: {error}') from error

def restore_sounds(c, plans, created):
    mapping = {}
    if not plans:
        return mapping
    directory = ROOT / 'backup_sounds' / uid()
    directory.mkdir(parents=True, exist_ok=False)
    created.append(directory)
    for sound, source in plans:
        tag = sound.get('tag')
        previous = get(c, 'SELECT * FROM sounds WHERE id=? OR (tag IS NOT NULL AND tag=?)', (sound['id'], tag))
        if previous:
            from hashlib import file_digest
            old = Path(previous['path'])
            if old.is_file():
                with old.open('rb') as current, source.open('rb') as imported:
                    identical = file_digest(current, 'sha256').digest() == file_digest(imported, 'sha256').digest()
                if identical and tag == previous['tag'] and sound['kind'] == previous['kind']:
                    mapping[sound['id']] = previous['id']
                    continue
            raise HTTPException(409, f"Conflitto nella libreria audio: {sound['name']}")
        sid = uid()
        dest = directory / source.name
        source.replace(dest)
        c.execute('INSERT INTO sounds(id,name,path,kind,tag,created,duration) VALUES(?,?,?,?,?,?,?)',
                  (sid, sound['name'], str(dest), sound['kind'], tag, now(), sound.get('duration')))
        mapping[sound['id']] = sid
    return mapping


def restore_timeline(c, timeline, pid, lines, takes, sounds):
    tracks = {}
    clips = {}
    for row in timeline['tracks']:
        tid = uid()
        tracks[row['id']] = tid
        c.execute('INSERT INTO tracks(id,project_id,name,kind,ord,volume,muted,solo) VALUES(?,?,?,?,?,?,?,?)',
                  (tid, pid, row['name'], row['kind'], row['ord'], row['volume'], row.get('muted', 0), row.get('solo', 0)))
    for row in timeline['clips']:
        source_type = row['source_type']
        source = (takes if source_type == 'take' else sounds).get(row['source_id'])
        if not source:
            raise ValueError('Sorgente della clip mancante')
        cid = uid()
        clips[row['id']] = cid
        c.execute('INSERT INTO clips VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                  (cid, pid, source, source_type, tracks[row['track_id']], row['start'], row['offset'],
                   row['duration'], row['speed'], row['gain'], row['fade_in'], row['fade_out'], row['manual']))
    for row in timeline['markers']:
        ref = row['ref_id']
        c.execute('INSERT INTO markers VALUES(?,?,?,?,?,?)',
                  (uid(), pid, row['kind'], row['label'], lines.get(ref, clips.get(ref, ref)), row['position']))
    for row in timeline['script_slots']:
        if row['line_id'] in lines:
            c.execute('INSERT INTO script_slots VALUES(?,?,?,?)',
                      (pid, lines[row['line_id']], row['start'], row['duration']))
    for row in timeline['generated_sounds']:
        if row['clip_id'] in clips:
            c.execute('INSERT INTO generated_sounds VALUES(?,?,?)', (pid, row['block_key'], clips[row['clip_id']]))
