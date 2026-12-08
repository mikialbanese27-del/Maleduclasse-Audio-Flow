"""Maleduclasse Audio Flow v0.2 — local HTTP application.
Bind only on loopback: no login or remote access is implemented.
"""
from pathlib import Path
import os
import sys
import socket
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from v2 import router, db, get
from sync_api import router as sync_router, pairing_key
from mobile_first_api import router as mobile_first_router
from cast_backup import router as cast_backup_router
from project_backup import router as project_backup_router

BASE=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
app=FastAPI(title='Maleduclasse Audio Flow',version='0.7.3-desktop-ui')
app.mount('/static',StaticFiles(directory=BASE/'static'),name='static')
app.include_router(router)
app.include_router(sync_router)
app.include_router(mobile_first_router)
app.include_router(cast_backup_router)
app.include_router(project_backup_router)

# When listening on LAN, the editing APIs are never exposed to other devices.
from fastapi import Request
from fastapi.responses import JSONResponse
@app.middleware('http')
async def lan_guard(request: Request, call_next):
    client = request.client.host if request.client else ''
    if client not in ('127.0.0.1','::1') and not (os.getenv('MAF_TESTING')=='1' and client=='testclient') and not request.url.path.startswith('/api/sync/'):
        return JSONResponse({'error':'Solo sincronizzazione Android consentita via LAN'},status_code=403)
    return await call_next(request)
@app.get('/')
def index():return FileResponse(BASE/'static'/'index.html', headers={'Cache-Control':'no-store, max-age=0', 'X-MAF-Version':'0.7.3'})
@app.get('/api/health')
def health():return {'ok':True,'name':'Maleduclasse Audio Flow','version':'0.7.3-desktop-ui'}


@app.get('/api/pairing')
def pairing(request: Request):
    if request.client is None or request.client.host not in ('127.0.0.1', '::1'):
        return JSONResponse({'detail': 'Solo impostazioni locali'}, status_code=403)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(('192.0.2.1', 1))
            address = 'http://' + probe.getsockname()[0] + ':18766'
        except OSError:
            address = ''
    with db() as connection:
        last = get(connection, "SELECT value FROM settings WHERE key='last_android_sync'")
    response = JSONResponse({'url': address, 'key': pairing_key(), 'synced_at': last['value'] if last else None})
    response.headers['Cache-Control'] = 'no-store'
    return response
