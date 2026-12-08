"""Windows one-file executable entrypoint (build on Windows with CREA_EXE_WINDOWS.bat)."""
import os, sys, threading, time, webbrowser, urllib.request
from pathlib import Path

if getattr(sys,'frozen',False):
    base=Path(sys._MEIPASS)
    os.environ['PATH']=str(base)+os.pathsep+os.environ.get('PATH','')
config = Path(os.environ.get('APPDATA', str(Path.home()))) / 'MaleduclasseAudioFlow'
archive = config / 'data_path.txt'
legacy_archive = config / 'sync_test_v06_data_path.txt'
default_root = Path.home() / 'Documents' / 'Maleduclasse Audio Flow'
if legacy_archive.is_file():
    try:
        root = legacy_archive.read_text(encoding='utf-8-sig').strip()
    except UnicodeDecodeError:
        root = legacy_archive.read_text(encoding='mbcs').strip()
elif archive.is_file():
    root = archive.read_text(encoding='utf-8-sig').strip()
else:
    root = str(default_root)
if not root:
    raise SystemExit('Il percorso archivio nelle impostazioni è vuoto.')
os.environ['MAF_DATA_DIR']=root
Path(root).mkdir(parents=True,exist_ok=True)

from app import app
import uvicorn
from lan_discovery import serve

def open_page():
    for _ in range(80):
        try:
            with urllib.request.urlopen('http://127.0.0.1:18766/api/health',timeout=.5) as resp:
                if resp.status==200:
                    webbrowser.open('http://127.0.0.1:18766/')
                    return
        except Exception:time.sleep(.25)
if __name__=='__main__':
    threading.Thread(target=serve, daemon=True).start()
    if os.getenv('MAF_NO_BROWSER') != '1':
        threading.Thread(target=open_page, daemon=True).start()
    uvicorn.run(app,host='0.0.0.0',port=18766,log_level='warning')
