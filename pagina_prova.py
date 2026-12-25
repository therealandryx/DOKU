"""Solo per sviluppo: l'interfaccia nel browser (http://127.0.0.1:8791), col motore vero ma senza toccare le luci."""
import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import finto_schermo
import motore

USB, ADB = finto_schermo.monta()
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
M.orgb["MSI GeForce RTX 5070 Gaming Trio"] = motore.Luce("MSI GeForce RTX 5070 Gaming Trio", "MSI GeForce RTX 5070 Gaming Trio", "PC", motore.np.array([0.5]), lambda rgb: None, 1, pezzo="gpu")
M.orgb["MSI GeForce RTX 5070 Gaming Trio"].modi = 3
M.orgb["Tastiera"].y, M.orgb["Tastiera"].alto = motore.np.tile(motore.np.linspace(0, 1, 6), 15), 0.3
doku.msi._cercata, doku.msi._scheda = True, doku.msi.Scheda(type("Finta", (), {"scrivi": lambda s, h, r, v: 0, "leggi": lambda s, h, r: (0, 0)})(), 0)
M.orgb["MSI GeForce RTX 5070 Gaming Trio"].scheda = doku.msi._scheda
doku.ram.pezzi = lambda: [{"pezzo": "madre", "nome": "MSI B850 di prova"}, {"pezzo": "gpu", "nome": "MSI RTX 5070"}, {"pezzo": "ram", "nome": "Corsair CMH32GX5M2B6000C30", "senza_luci": False}]
doku.ram.manca_pawnio = lambda: False


def finta_ricerca(permesso=False):                       # col permesso compaiono due RAM
    M.cercando = True
    if permesso:
        M.ram_auto = True
        for n in ("Corsair Vengeance RGB DDR5", "Corsair Vengeance RGB DDR5 (2)"):
            M.orgb[n] = motore.Luce(n, n, "PC", motore.np.linspace(0, 1, 10), lambda rgb: None, 15, ram=True, pezzo="ram")
    threading.Timer(1.5, lambda: setattr(M, "cercando", False)).start()


M.cerca = finta_ricerca
API._agg.cambi = lambda: [{"titolo": "Aggiornamento di prova", "voci": ["Una novità finta, per vedere il popup."]}]
M.prima_volta, API._agg.pronta = False, 9         # si vedono le novità e "Aggiornamento disponibile"
PONTE = """<script>window.pywebview={api:new Proxy({},{get:(_,k)=>k==="then"?undefined:(...a)=>fetch("/api/"+k,{method:"POST",body:JSON.stringify(a)}).then(r=>r.json())})};setInterval(async()=>{const c=await window.pywebview.api.disegno_chiesto();if(c)window.pywebview.api.disegno_fatto(disegnaCs2(c))},300)</script>"""


class Pennello:
    """Al posto di evaluate_js: il disegno lo chiede la pagina."""
    def __init__(self):
        self.cosa, self.fatto, self.ris = None, threading.Event(), ""

    def __call__(self, cosa):
        self.fatto.clear()
        self.cosa = cosa
        if not self.fatto.wait(8):
            raise OSError("pagina chiusa")
        return self.ris

    def chiesto(self):
        c, self.cosa = self.cosa, None
        return c

    def finito(self, ris):
        self.ris = ris
        self.fatto.set()


M.schermo.disegna = P = Pennello()
API.disegno_chiesto, API.disegno_fatto = P.chiesto, P.finito
API.posti_finti = lambda p: (setattr(ADB, "posti", p), M.schermo.imp.update(posti=None), setattr(M.schermo, "_prove", 0))[0]


class Pagina(BaseHTTPRequestHandler):
    def _manda(self, corpo, tipo):
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        if self.path in ("/creatore.webp", "/scimmia.webp"):
            f = motore.QUI / "ui" / self.path[1:]
            return self._manda(f.read_bytes() if f.is_file() else b"", "image/webp")
        html = (motore.QUI / "ui" / "index.html").read_text("utf-8").replace("<head>", "<head>" + PONTE, 1)
        self._manda(html.encode(), "text/html; charset=utf-8")

    def do_POST(self):
        nome, a = self.path.removeprefix("/api/"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ris = None if nome == "finestra" or nome.startswith("_") else getattr(API, nome)(*a)
        self._manda(json.dumps(ris).encode(), "application/json")

    def log_message(self, *_):
        pass


ThreadingHTTPServer(("127.0.0.1", 8791), Pagina).serve_forever()
