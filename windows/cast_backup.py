"""Portable, versioned cast backups with embedded character pictures."""
import base64
import binascii
import json
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from mobile_first_api import ActorData, CharacterData, current_cast, valid_id, clean_name
from v2 import ROOT, db

router = APIRouter(prefix='/api/v2')
FORMAT = 'maleduclasse.cast'
MAX_BACKUP = 64 * 1024 * 1024
AVATARS = ROOT / 'character_avatars'
EXTENSIONS = ('.png', '.jpg', '.webp')


def avatar(cid):
    for extension in EXTENSIONS:
        path = AVATARS / (cid + extension)
        if path.is_file():
            return path
    return None


def image_extension(data):
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return '.png'
    if data.startswith(b'\xff\xd8\xff'):
        return '.jpg'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return '.webp'
    raise ValueError('Formato immagine non supportato')


@router.get('/backup/cast')
def export_cast():
    with db() as connection:
        actors, characters, _ = current_cast(connection)
        pictures = {}
        for character in characters:
            cid = character['id']
            if path := avatar(cid):
                pictures[cid] = base64.b64encode(path.read_bytes()).decode('ascii')
    return JSONResponse(
        {'format': FORMAT, 'version': 1, 'actors': actors, 'characters': characters, 'avatars': pictures},
        headers={'Content-Disposition': 'attachment; filename="Maleduclasse_cast.json"'},
    )


@router.post('/backup/cast')
def import_cast(file: UploadFile = File(...)):
    try:
        raw = file.file.read(MAX_BACKUP + 1)
        if len(raw) > MAX_BACKUP:
            raise ValueError('Il backup supera 64 MB')
        document = json.loads(raw)
        if not isinstance(document, dict) or document.get('format') != FORMAT or document.get('version') != 1:
            raise ValueError('Formato o versione del backup non supportati')
        actors = [ActorData.model_validate(row).model_dump() for row in document['actors']]
        characters = [CharacterData.model_validate(row).model_dump() for row in document['characters']]
        character_ids = {row['id'] for row in characters}
        pictures = {}
        for cid, value in document.get('avatars', {}).items():
            if cid not in character_ids:
                raise ValueError('Immagine senza personaggio')
            valid_id(cid)
            data = base64.b64decode(value, validate=True)
            if len(data) > 1_500_000:
                raise ValueError('Immagine oltre il limite di 1,5 MB')
            pictures[cid] = (image_extension(data), data)
    except (ValueError, KeyError, TypeError, AttributeError, binascii.Error) as error:
        raise HTTPException(400, str(error)) from error

    new_files = []
    try:
        with db() as connection:
            connection.execute('BEGIN IMMEDIATE')
            local_actors, local_characters, _ = current_cast(connection)
            groups = [('actors', actors, local_actors), ('characters', characters, local_characters)]
            actor_ids = {row['id'] for row in local_actors + actors}
            for table, imported, existing in groups:
                ids = {row['id']: row for row in existing}
                names = {row['name'].casefold(): row['id'] for row in existing}
                for row in imported:
                    cid = row['id']
                    valid_id(cid)
                    name = clean_name(row['name'].strip())
                    row['name'] = name
                    if cid in ids and ids[cid] != row or names.get(name.casefold(), cid) != cid:
                        raise HTTPException(409, f'Conflitto nel cast: {name}')
                    if row.get('actor_id') and row['actor_id'] not in actor_ids:
                        raise HTTPException(400, f'Doppiatore mancante per {name}')
                    if cid not in ids:
                        columns = ('id', 'name') if table == 'actors' else ('id', 'name', 'actor_id')
                        sql = f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})"
                        connection.execute(sql, tuple(row[col] for col in columns))
                    ids[cid] = row
                    names[name.casefold()] = cid
            for cid, (extension, data) in pictures.items():
                existing = avatar(cid)
                if existing:
                    if existing.read_bytes() != data:
                        raise HTTPException(409, f'Immagine diversa per {cid}')
                    continue
                AVATARS.mkdir(exist_ok=True)
                target = AVATARS / (cid + extension)
                with target.open('xb') as output:
                    new_files.append(target)
                    output.write(data)
    except Exception:
        for path in new_files:
            path.unlink(missing_ok=True)
        raise
    return {'ok': True}
