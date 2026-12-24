"""Solo per sviluppo: l'interfaccia nel browser (http://127.0.0.1:8791), col motore vero ma senza toccare le luci."""
import json
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import motore

motore.FILE = Path(tempfile.mkdtemp()) / "impostazioni.json"
motore.Motore.cerca = lambda self, permesso=False: None
motore.Motore._collega = lambda self: None
motore.Motore._cerca_govee = lambda self: None
motore.programmi.PROGRAMMI = {n: motore.programmi.PROGRAMMI[n] for n in ("Corsair iCUE", "NZXT CAM")}      # mai i programmi veri del PC
import doku  # noqa: E402

M = motore.Motore()
M.cs2.cartella = Path(tempfile.mkdtemp())                # non la cartella vera di CS2
motore.cs2.cartella_cfg = lambda: M.cs2.cartella
for nome, tipo, n in (("Scheda madre", "PC", 24), ("Tastiera", "PC", 90), ("Govee H618C", "Wi-Fi", 10)):
    M.orgb[nome] = motore.Luce(nome, nome, tipo, motore.np.linspace(0, 1, n), lambda rgb: None, prese=[{"i": 0, "nome": "ARGB 1", "led": 0, "max": 1024}] if nome == "Scheda madre" else ())
API = doku.Api(M)
M.prima_volta, API._agg.pronta = False, 9         # si vedono le novità e "Aggiornamento disponibile"
PONTE = """<script>window.pywebview={api:new Proxy({},{get:(_,k)=>k==="then"?undefined:(...a)=>fetch("/api/"+k,{method:"POST",body:JSON.stringify(a)}).then(r=>r.json())})}</script>"""


class Pagina(BaseHTTPRequestHandler):
    def _manda(self, corpo, tipo):
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        html = (motore.QUI / "ui" / "index.html").read_text("utf-8").replace("<head>", "<head>" + PONTE, 1)
        self._manda(html.encode(), "text/html; charset=utf-8")

    def do_POST(self):
        nome, a = self.path.removeprefix("/api/"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ris = None if nome == "finestra" or nome.startswith("_") else getattr(API, nome)(*a)
        self._manda(json.dumps(ris).encode(), "application/json")

    def log_message(self, *_):
        pass


ThreadingHTTPServer(("127.0.0.1", 8791), Pagina).serve_forever()
