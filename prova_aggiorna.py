"""Prova la logica degli aggiornamenti con un finto GitHub sul PC: python prova_aggiorna.py"""
import hashlib
import json
import subprocess
import tempfile
import threading
import types
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import aggiorna as A

base, risposte = Path(tempfile.mkdtemp()), {}


class Finto(BaseHTTPRequestHandler):
    def do_GET(self):
        b = risposte.get(self.path)
        self.send_response(200 if b else 404)
        self.end_headers()
        self.wfile.write(b or b"")

    def log_message(self, *_):
        pass


srv = HTTPServer(("127.0.0.1", 0), Finto)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_port}"
A.ULTIMA = url + "/ultima"


def cartella(dove, v, extra=""):
    for f, t in {"versione.txt": str(v), "DOKU.exe": f"exe{v}", "_internal/a.dll": f"a{v}{extra}", "OpenRGB/o.exe": "uguale"}.items():
        (dove / f).parent.mkdir(parents=True, exist_ok=True)
        (dove / f).write_text(t)
    return dove


def pubblica(v, rovina=False):
    c, z = cartella(base / f"p{v}" / "DOKU", v), base / f"{v}.zip"
    with zipfile.ZipFile(z, "w") as f:
        for p in c.rglob("*"):
            f.write(p, p.relative_to(c.parent))
    b = z.read_bytes()
    risposte["/zip"] = b[:-3] if rovina else b
    risposte["/ultima"] = json.dumps({"tag_name": f"v{v}", "assets": [
        {"name": "DOKU.zip", "browser_download_url": url + "/zip", "digest": "sha256:" + hashlib.sha256(b).hexdigest()}]}).encode()


def fallisce(f):
    try:
        f()
    except Exception:
        return True
    return False


esito, vero = [0], subprocess.run
A.subprocess = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(returncode=esito[0]), Popen=None)
app = cartella(base / "app", 3)
(app / "roba mia.txt").write_text("mia")
g = A.Aggiorna(app, base / "dati", lambda: True)
pubblica(3); g.controlla(); assert g.pronta == 0, "stessa versione"
pubblica(4, rovina=True); assert fallisce(g.controlla) and g.pronta == 0, "zip rovinato"
pubblica(4); esito[0] = 1; assert fallisce(g.controlla) and g.pronta == 0, "versione che non parte"
esito[0] = 0; g.controlla(); assert g.pronta == 4, "versione buona"
risposte.pop("/zip"); g2 = A.Aggiorna(app, base / "dati", lambda: True); g2.controlla(); assert g2.pronta == 4, "già scaricata"

nuova = g.posto / "DOKU"
with (app / "_internal" / "a.dll").open():               # file in uso: deve tornare tutto com'era
    A.time = types.SimpleNamespace(sleep=lambda s: None)
    assert not A.sostituisci(nuova, app)
assert (app / "DOKU.exe").read_text() == "exe3" and (app / "_internal/a.dll").read_text() == "a3", "ritorno alla vecchia"
with (app / "OpenRGB" / "o.exe").open():                 # OpenRGB in uso ma uguale: non va toccato
    assert A.sostituisci(nuova, app)
assert {p.name for p in app.iterdir()} == {"versione.txt", "DOKU.exe", "_internal", "OpenRGB", "roba mia.txt"}
assert (app / "DOKU.exe").read_text() == "exe4" and (app / "_internal/a.dll").read_text() == "a4"
g3 = A.Aggiorna(app, base / "dati", lambda: True); g3.controlla(); assert g3.pronta == 0 and not g3.posto.exists(), "pulizia"
# il tasto "Cerca aggiornamenti": con quelli automatici spenti funziona lo stesso, e gli errori sono da leggere
g4 = A.Aggiorna(app, base / "dati4", lambda: False)
assert g4.cerca() is None and g4.pronta == 0, "tasto: già l'ultima"
pubblica(5, rovina=True); assert "prepararlo" in g4.cerca() and not g4.pronta and not g4.scarica, "tasto: zip rovinato"
pubblica(5); assert g4.cerca() is None and g4.pronta == 5 and not g4.scarica, "tasto: scaricata"
risposte.pop("/ultima"); assert "non risponde" in g4.cerca() and g4.pronta == 5, "tasto: sito giù"
A.ULTIMA = "http://127.0.0.1:9/x"; assert "internet" in g4.cerca() and g4.pronta == 5, "tasto: senza rete"
print("aggiornamenti: tutto a posto")
