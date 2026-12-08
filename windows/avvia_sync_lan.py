"""Opt-in LAN mode. Only /api/sync endpoints are available remotely."""
import socket
import threading
import urllib.request
import webbrowser
import time
import sqlite3
from datetime import datetime
import uvicorn
from sync_api import pairing_key

def ip():
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    try:
        s.connect(('192.0.2.1',1))
        return s.getsockname()[0]
    finally:s.close()

if __name__=='__main__':
    # Non-destructive snapshot: a safeguard before any Android project changes arrive.
    from v2 import DB, ROOT
    if DB.is_file():
        backup_dir = ROOT/'backup_pre_sync_lan'
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir/('studio_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.db')
        try:
            with sqlite3.connect(DB) as original, sqlite3.connect(backup) as target:
                original.backup(target)
            print('Backup database prima della sincronizzazione: '+str(backup))
        except Exception as ex:
            print('ERRORE: backup database non riuscito: '+str(ex))
            raise SystemExit(2)
    print('\nMALEDUCLASSE AUDIO FLOW v0.7.3 - AVVIO VERIFICATO')
    print('COLLEGA TELEFONO E COMPUTER ALLA STESSA RETE WI-FI PRIVATA')
    print('Indirizzo da inserire nell\'app: http://%s:18766'%ip())
    print('Codice di abbinamento (NON condividere): '+pairing_key())
    print('ATTENZIONE: HTTP LAN non cifrato. Non usare reti Wi-Fi pubbliche.')
    print('Il firewall Windows potrebbe chiederti di autorizzare la rete privata.')
    # Abort rather than opening a stale server which happens to be running on the same port.
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(('0.0.0.0',18766))
        probe.close()
    except OSError:
        print('\nERRORE: PORTA 18766 GIA OCCUPATA.')
        print('E ancora aperta un altra versione di Maleduclasse sul PC.')
        print('Chiudi TUTTE le finestre nere di Maleduclasse prima di avviare questa versione.')
        print('Se necessario, riavvia Windows per liberare la porta, poi riapri SOLO questa cartella.')
        raise SystemExit(3)

    print('Editor Windows: http://127.0.0.1:18766')
    def open_editor():
        for _ in range(60):
            try:
                with urllib.request.urlopen('http://127.0.0.1:18766/api/health',timeout=1) as resp:
                    import json
                    version=json.load(resp).get('version','')
                    if version!='0.7.3-desktop-ui':
                        print('VERSIONE SBAGLIATA sulla porta 18766:', version)
                        return
                    webbrowser.open('http://127.0.0.1:18766/?maf=073-portfix')
                    return
            except Exception:time.sleep(.3)
    threading.Thread(target=open_editor,daemon=True).start()
    uvicorn.run('app:app',host='0.0.0.0',port=18766)
