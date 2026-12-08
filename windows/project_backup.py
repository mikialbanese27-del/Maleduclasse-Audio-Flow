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
                projects.append(project)
            archive.writestr('manifest.json', json.dumps({'format': FORMAT, 'version': 1, 'projects': projects}, ensure_ascii=False))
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
            import_cast(UploadFile(io.BytesIO(cast_bytes)))
            try:
                with db() as c:
                    c.execute('BEGIN IMMEDIATE')
                    for project, pid, lines, takes in plans:
                        stamp = now()
                        c.execute('INSERT INTO projects(id,title,created,updated,script) VALUES(?,?,?,?,?)',
                                  (pid, project['title'], stamp, stamp, project['script']))
                        for index, (kind, name) in enumerate((('voice', 'VOCE 1'), ('temp', 'PROVVISORI 1'), ('sfx', 'SFX 1'), ('ambient', 'AMBIENTE 1'), ('music', 'MUSICA 1'))):
                            c.execute('INSERT INTO tracks(id,project_id,name,kind,ord) VALUES(?,?,?,?,?)',
                                      (uid(), pid, name, kind, index))
                        project_folder = ROOT / 'projects' / pid
                        project_folder.mkdir(parents=True, exist_ok=False)
                        restored.append(project_folder)
                        for ordinal, line in enumerate(project['lines']):
                            c.execute('INSERT INTO lines(id,project_id,ordinal,scene,character_id,text,status) VALUES(?,?,?,?,?,?,?)',
                                      (lines[line['id']], pid, ordinal, line['scene'], line['character_id'], line['text'], line.get('status') or 'missing'))
                        for row in project['overrides']:
                            c.execute('INSERT OR REPLACE INTO overrides VALUES(?,?,?)', (pid, row['character_id'], row['actor_id']))
                        for record, tid, source, duration in takes:
                            lid = lines[record['line_id']]
                            dest = project_folder / 'takes' / lid / source.name
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            source.replace(dest)
                            c.execute('INSERT INTO takes VALUES(?,?,?,?,?,?,?,?,?)',
                                      (tid, lid, str(record['name']), str(dest), 'backup', int(bool(record['provisional'])),
                                       int(bool(record['preferred'])), stamp, duration))
            except Exception:
                for path in restored:
                    shutil.rmtree(path)
                raise
            return {'ok': True, 'projects': len(restored)}
    except (ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        raise HTTPException(400, f'Backup non valido: {error}') from error
