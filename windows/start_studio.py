"""Avvio isolato con verifica versione server e cache busting."""
import json
import subprocess
import sys
import time
import urllib.request
import webbrowser

PORT = 18765
ROOT = f"http://127.0.0.1:{PORT}"
EXPECTED = "0.2.5"

def health():
    try:
        request = urllib.request.Request(ROOT + "/api/health", headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(request, timeout=0.6) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception:
        return None

def main():
    print("Maleduclasse Audio Flow v" + EXPECTED, flush=True)
    print("Verifica del server locale " + ROOT, flush=True)
    existing = health()
    if existing is not None:
        print("ATTENZIONE: porta già occupata da un altro server: " + repr(existing), flush=True)
        print("Chiudi tutte le finestre precedenti di Maleduclasse e riprova.", flush=True)
        return 2
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(PORT)])
    try:
        for _ in range(90):
            if proc.poll() is not None:
                print("ERRORE: server terminato prima dell'avvio.", flush=True)
                return proc.returncode or 1
            h = health()
            if h is not None:
                if h.get("version") != EXPECTED:
                    print("ERRORE: versione diversa da quella attesa: " + repr(h), flush=True)
                    proc.terminate()
                    return 2
                url = ROOT + "/?version=0.2.5&reload=1"
                print("VERSIONE VERIFICATA: " + str(h), flush=True)
                print("Apri questa pagina: " + url, flush=True)
                webbrowser.open(url)
                return proc.wait()
            time.sleep(0.3)
        print("ERRORE: il server non risponde.", flush=True)
        proc.terminate()
        return 1
    except KeyboardInterrupt:
        proc.terminate()
        return 0

if __name__ == "__main__":
    raise SystemExit(main())
