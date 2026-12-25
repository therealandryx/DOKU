"""GTA VI: il gioco non manda i suoi dati, quindi DOKU guarda lo schermo e riconosce l'HUD: stelle, vita, focus, croci, morte, cambio personaggio.
Portato da Andryx Live Studio di Andrea: misure e soglie (tarate su immagini vere, 16:9) sono le sue, non cambiarle a occhio.

Si legge solo se l'utente lo accende, con le funzioni di Windows: niente memoria del gioco, niente file toccati, le immagini non si salvano e non escono dal PC.
Il disegno segue cs2.py: Gta6.situazione() riassume, fotogramma() colora."""
import base64
import ctypes
import ctypes.wintypes as W
import math
import os
import threading
import time
from collections import deque

import numpy as np

# ---------- disegno ----------
ROSSO, BLU, GIALLO, BIANCO, ROSA = [255, 0, 0], [0, 40, 255], [255, 190, 0], [255, 255, 255], [255, 40, 150]
TINTE = {"": [[0, 205, 255], [70, 110, 255], [140, 55, 250], [215, 45, 215], [255, 50, 160]],
         "jason": [[20, 70, 255], [0, 160, 255], [0, 215, 210], [255, 150, 50]],
         "lucia": [[255, 40, 140], [255, 100, 185], [190, 50, 240], [255, 150, 90]]}
NOMI = {"": "GTA VI", "jason": "Jason", "lucia": "Lucia"}
LIVELLI = (3, 5, 8, 12)                                  # uccisioni della serie: brace, fuoco, inferno, RAGE VI
SERIE = 12.0                                             # secondi tra un'uccisione e l'altra prima che la serie finisca
SIRENE = (2.4, 1.7, 1.8, 1.65, 1.5, 1.35)                # secondi per giro, da 1 a 6 stelle. Da 3 in su ogni giro ha 4 lampi: mai sotto 1,34 (3 al secondo)
PESI = ("contorno", "sirene", "nascosto", "focus", "vita")
FERMO = {"chi": "jason", "tinte": None, "base": 1.0, "w": {}, "stelle": 0, "salute": 1.0, "focus": 1.0, "giallo": 0.0, "serie": 0.0, "livello": 0, "uccisi": 0, "ev": []}


def tinte(chi):
    """I colori di un personaggio, sempre cinque: così si può sfumare da uno all'altro."""
    c = np.array(TINTE.get(chi, TINTE[""]), float)
    u = np.linspace(0, len(c) - 1, 5)
    return np.stack([np.interp(u, np.arange(len(c)), c[:, i]) for i in range(3)], 1)


def fotogramma(pos, t, s, morbido=False):
    """Colori 0..255 per ogni LED. s: vedi FERMO; ev = [(secondi passati, tipo, numero)]. Nessun effetto lampeggia più di 3 volte al secondo."""
    n, due = len(pos), 2 * math.pi
    lampo = 0.45 if morbido else 1.0
    d = np.abs(pos - 0.5) * 2
    c = tinte(s["chi"]) if s["tinte"] is None else s["tinte"]
    c = np.concatenate([c, c[-2:0:-1]])                  # avanti e indietro: niente salto tra l'ultimo e il primo
    u = ((pos - t / 3.5) % 1.0) * len(c)
    i = np.floor(u).astype(int) % len(c)
    f = u - np.floor(u)
    f = (f * f * (3 - 2 * f))[:, None]
    col = (c[i] * (1 - f) + c[(i + 1) % len(c)] * f) * 0.62 * s["base"]

    def sopra(q, quanto):
        nonlocal col
        k = np.clip(np.broadcast_to(quanto, (n,)), 0, 1)[:, None]
        col = col * (1 - k) + np.asarray(q, float) * k

    w = {k: (lambda x: x * x * (3 - 2 * x))(s["w"].get(k, 0.0)) for k in PESI}
    if w["contorno"]:                                    # crimine non denunciato: respiro freddo
        sopra(np.array([190, 215, 255]) * (0.12 + 0.63 * (0.5 - 0.5 * math.cos(due * t / 2.6))), w["contorno"])
    if w["sirene"]:
        k = min(6, max(1, s["stelle"]))
        giro = SIRENE[k - 1]
        if k <= 2:                                       # rosso a sinistra e blu a destra che si passano la luce
            r, sx = 0.5 + 0.5 * math.cos(due * t / giro), 1 / (1 + np.exp((pos - 0.5) / 0.08))
            q = np.array(ROSSO, float) * (sx * (0.06 + 0.94 * r))[:, None] + np.array(BLU, float) * ((1 - sx) * (0.06 + 0.94 * (1 - r)))[:, None]
        else:                                            # lampi doppi, un lato per volta
            ph = t % giro / giro
            p, lato = ph % 0.5 / 0.5, ph >= 0.5
            acceso = 1.0 if p < 0.22 or 0.32 <= p < 0.54 else 0.08
            if morbido:                                  # un respiro per lato, senza doppi lampi
                acceso = 0.08 + 0.72 * math.sin(math.pi * p) ** 2
            q = np.where(((pos >= 0.5) == lato)[:, None], np.array(BLU if lato else ROSSO, float) * acceso, 0.0)
        sopra(q, w["sirene"])
    if w["nascosto"]:                                    # ti cercano ma non ti vedono: rosso lento e un faro blu che passa
        faro = np.exp(-((pos - (t / 3.4 % 1.6 - 0.3)) / 0.09) ** 2)[:, None]
        sopra(np.array(ROSSO, float) * (0.25 + 0.75 * (0.5 - 0.5 * math.cos(due * t / 2.6))) * (1 - faro) + np.array([30, 70, 255.]) * faro, w["nascosto"])
    if w["focus"]:
        sopra(np.array([110, 60, 255]) * (0.45 + 0.55 * (0.5 - 0.5 * math.cos(due * t / 0.9))), w["focus"])
    if w["vita"]:                                        # battito doppio, più svelto se la vita scende
        giro = 0.82 + 0.38 * min(1.0, s["salute"] / 0.25)
        ph = t % giro / giro
        sopra(ROSA, w["vita"] * min(1.0, math.exp(-((ph - 0.08) / 0.07) ** 2) + 0.75 * math.exp(-((ph - 0.36) / 0.08) ** 2)))
    vi = s["livello"] >= 4
    if s["serie"] > 0.01:                                # KILL COMBO: la luce parte dal centro e si allarga
        x = np.array([[150, 40, 255], [110, 20, 255], [200, 90, 255]] if vi else [[176, 75, 255], [255, 45, 122], [255, 166, 61]], float)
        q = np.stack([np.interp(d * 2, (0, 1, 2), x[:, j]) for j in range(3)], 1) * (0.86 + 0.09 * np.sin(t * 9 + pos * 17) + 0.05 * np.sin(t * 7.3 - pos * 29))[:, None]
        sopra(q, np.clip((min(1.25, 0.25 + 1.3 * s["serie"]) - d) / 0.25, 0, 1) * min(1.0, s["serie"] * 2.5) * 0.85)
    if s["giallo"] > 0.01:
        sopra(GIALLO, s["giallo"])

    for e, tipo, k in s["ev"]:
        if tipo == "incapacitato" and e < 1.2:
            sopra(GIALLO, min(1.0, e / 0.04) * math.exp(-e / 0.35))
        elif tipo == "ucciso" and e < 1.0:
            sopra([255, 40, 40] if k > 1 else ROSSO, lampo * min(1.0, e / 0.04) * math.exp(-e / 0.26))
        elif tipo == "livello" and e < 0.7:              # la serie sale di livello: onda chiara dal centro
            sopra([200, 120, 255] if vi else [255, 225, 205], np.exp(-((d - e / 0.55) / 0.12) ** 2) * (1 - e / 0.7))
        elif tipo == "combo" and e < 1.55:               # tre in quattro secondi: due onde color tramonto
            passa = 0.38
            fronte = min(e, 2 * passa - 1e-6) % passa / passa * 1.5 - 0.25
            dietro, banda = np.clip(fronte - pos, 0, None), np.exp(-((pos - fronte) / 0.07) ** 2)
            m = np.clip(dietro / 0.5, 0, 1)[:, None]
            q = (np.array(ROSA, float) * (1 - m) + np.array([255, 130, 0.]) * m) * (1 - banda[:, None]) + np.array([255, 235, 215.]) * banda[:, None]
            sopra(q, np.maximum(np.maximum(banda, np.exp(-dietro / 0.35) * (pos <= fronte)), 0.55) * min(1.0, e / 0.05) * min(1.0, max(0.0, (1.55 - e) / 0.79)))
        elif tipo == "cambio" and e < 3.6:               # due lampi dal centro, tra i due la vista fredda dall'alto, poi i colori nuovi
            nuovi = tinte(k)
            pal = np.stack([np.interp(pos * 4, np.arange(5), nuovi[:, j]) for j in range(3)], 1)
            dopo = min(1.0, max(0.0, (e - 2.4) / 0.25))
            q = np.array([40, 60, 110.]) * (1 - dopo) + pal * dopo
            bordo = np.where((pos < 0.5)[:, None], np.array([120, 255, 255.]), np.array([255, 90, 230.]))
            for via in (0.0, 2.4):
                a = e - via
                if a >= 0:
                    fl = (lampo * math.exp(-a / 0.22) * np.clip(1 - (d - a * 2.4) / 0.25, 0, 1))[:, None]
                    ai = np.clip(d / max(a * 2.4, 1e-3), 0, 1)[:, None] ** 2 * 0.6
                    q = q * (1 - fl) + (np.array(BIANCO, float) * (1 - ai) + bordo * ai) * fl
            sopra(q, min(1.0, (3.6 - e) / 0.6))
        elif tipo == "morte" and e < 6:                  # un colpo rosso, poi si spegne in grigio come un vecchio televisore
            h = max(0.0, 1 - e / 0.35)
            sopra((np.array([150, 150, 160]) * (1 - h) + np.array([255, 20, 20]) * h) * (0.15 + 0.85 * max(0.0, 1 - e / 2.5)), min(1.0, (6 - e) / 1.2))
        elif tipo == "arresto" and e < 6:                # le sirene si chiudono dai bordi, tre volte
            q = np.tile(np.array([150, 150, 160]) * 0.25, (n, 1))
            if e < 2.4:
                banda = np.exp(-((np.abs(pos - 0.5) - 0.5 * (1 - (e % 0.8 / 0.8) ** 1.6)) / 0.07) ** 2)[:, None]
                q = q * (1 - banda) + np.where((pos < 0.5)[:, None], np.array([255, 20, 20.]), np.array([20, 60, 255.])) * banda
            sopra(q, min(1.0, (6 - e) / 1.2))
    return np.clip(col, 0, 255)


def _stato(**k):
    return lambda e: {**FERMO, **k}


def _peso(nome, **k):
    return lambda e: {**FERMO, "base": 0.0, "w": {nome: 1.0}, **k}


def _ev(tipo, k=0, **altro):
    return lambda e: {**FERMO, "ev": [(e, tipo, k)], **altro}


def _serie(e):
    """Dodici uccisioni di fila: brace, fuoco, inferno, RAGE VI."""
    quando = [0.2 + 0.75 * i for i in range(12)]         # come in _evento: niente colpo rosso subito dopo un'onda
    n = sum(e >= q for q in quando)
    liv = sum(n >= x for x in LIVELLI)
    ev = [(e - q, "ucciso", 1) for i, q in enumerate(quando) if 0 <= e - q < 1 and not {i + 1, i, i - 1} & set(LIVELLI[1:])]
    ev += [(e - quando[x - 1], "livello", 0) for x in LIVELLI[1:] if 0 <= e - quando[x - 1] < 0.7]
    return {**FERMO, "base": 0.3, "uccisi": n, "livello": liv, "serie": 0.0 if not liv else 0.25 + 0.75 * min(1.0, (n - 3) / 9), "ev": ev}


# id: (nome, spiegazione, secondi, situazione dopo e secondi). Servono per le anteprime e per Prova effetti.
EFFETTI = {
    "jason": ("Jason", "Onda blu, azzurra e arancio", 3.5, _stato(chi="jason")),
    "lucia": ("Lucia", "Onda rosa, viola e pesca", 3.5, _stato(chi="lucia")),
    "cambio": ("Cambio personaggio", "Due lampi, poi i colori nuovi", 3.8, _ev("cambio", "lucia", chi="lucia")),
    "contorno": ("Crimine non denunciato", "Respiro bianco freddo", 2.6, _peso("contorno", stelle=2)),
    "due": ("Ricercato, 2 stelle", "Rosso e blu si passano la luce", 3.4, _peso("sirene", stelle=2)),
    "cinque": ("Ricercato, 5 stelle", "Sirene a lampi", 3.0, _peso("sirene", stelle=5)),
    "nascosto": ("Nascosto", "Rosso lento e un faro blu", 5.2, _peso("nascosto", stelle=4)),
    "focus": ("Focus", "Respiro viola veloce", 2.7, lambda e: _peso("focus", focus=max(0.0, 1 - e / 3))(e)),
    "vita": ("Poca vita", "Battito rosa del cuore", 3.6, _peso("vita", salute=0.12)),
    "incapacitato": ("Nemico a terra", "Bagliore giallo", 1.6, _ev("incapacitato")),
    "ucciso": ("Uccisione", "Colpo rosso", 1.4, _ev("ucciso", 1, uccisi=1)),
    "combo": ("Tre di fila", "Due onde color tramonto", 2.0, _ev("combo", uccisi=3)),
    "serie": ("Serie fino a RAGE VI", "La luce si allarga dal centro", 10.2, _serie),
    "morte": ("Morte", "Rosso, poi tutto grigio", 6.0, _ev("morte", salute=0.0)),
    "arresto": ("Arresto", "Le sirene si chiudono su di te", 6.0, _ev("arresto")),
}


def anteprime(led=32, fps=15):
    pos, out = np.linspace(0, 1, led), []
    for id, (nome, testo, secondi, f) in EFFETTI.items():
        q = b"".join(fotogramma(pos, i / fps, f(i / fps)).astype(np.uint8).tobytes() for i in range(int(secondi * fps)))
        out.append({"id": id, "nome": nome, "testo": testo, "led": led, "fps": fps, "dati": base64.b64encode(q).decode()})
    return out


# ---------- cattura dello schermo ----------
LARGO, ALTO = 1280, 720                                  # i riconoscimenti lavorano a questa grandezza
_u, _g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
_u.GetDC.restype = _g.CreateCompatibleDC.restype = _g.CreateDIBSection.restype = _g.SelectObject.restype = _u.GetForegroundWindow.restype = ctypes.c_void_p
_u.GetDC.argtypes, _u.ReleaseDC.argtypes = [ctypes.c_void_p], [ctypes.c_void_p, ctypes.c_void_p]
_g.CreateCompatibleDC.argtypes = _g.DeleteDC.argtypes = _g.DeleteObject.argtypes = [ctypes.c_void_p]
_g.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.c_void_p, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.DWORD]
_g.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_g.SetStretchBltMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
_g.StretchBlt.argtypes = [ctypes.c_void_p, *[ctypes.c_int] * 4, ctypes.c_void_p, *[ctypes.c_int] * 4, W.DWORD]
for _f in (_u.IsWindowVisible, _u.IsIconic):
    _f.argtypes = [ctypes.c_void_p]
_u.GetClientRect.argtypes = _u.ClientToScreen.argtypes = _u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]


def schermi():
    """I monitor: [(x, y, largo, alto)], il principale per primo."""
    v = []

    def uno(_m, _dc, r, _p):
        r = r.contents
        v.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return True
    _u.EnumDisplayMonitors(None, None, ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(W.RECT), ctypes.c_void_p)(uno), None)
    return sorted(v, key=lambda r: (r[:2] != (0, 0), r))


def sedici_noni(x, y, w, h):
    """Il 16:9 più grande al centro: su uno schermo più largo è dove sta l'immagine di una console."""
    a, b = (w, round(w * 9 / 16)) if w * 9 <= h * 16 else (round(h * 16 / 9), h)
    return x + (w - a) // 2, y + (h - b) // 2, a, b


class Occhio:
    """Legge un pezzo di schermo già rimpicciolito. Va usato sempre dallo stesso filo."""

    def __init__(self):
        try:
            _u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))      # coordinate vere anche con lo schermo ingrandito
        except AttributeError:
            pass
        self.tele, self.dove = {}, ""

    def _prendi(self, x, y, w, h, a, b):
        if (a, b) not in self.tele:
            if len(self.tele) > 3:
                self.chiudi()
            dc = _g.CreateCompatibleDC(None)
            info = (ctypes.c_int32 * 11)(40, a, -b, 1 | 32 << 16)
            punta = ctypes.c_void_p()
            bmp = _g.CreateDIBSection(dc, info, 0, ctypes.byref(punta), None, 0)
            if not bmp:
                _g.DeleteDC(dc)
                raise OSError("Windows non mi dà l'immagine dello schermo")
            _g.SelectObject(dc, bmp)
            _g.SetStretchBltMode(dc, 3)
            self.tele[a, b] = dc, bmp, np.ctypeslib.as_array((ctypes.c_uint8 * (a * b * 4)).from_address(punta.value)).reshape(b, a, 4)
        dc, _, px = self.tele[a, b]
        s = _u.GetDC(None)
        ok = _g.StretchBlt(dc, 0, 0, a, b, s, x, y, w, h, 0x00CC0020)
        _u.ReleaseDC(None, s)
        if not ok:
            raise OSError("Windows non mi dà l'immagine dello schermo")
        _g.GdiFlush()
        return px[:, :, 2::-1].copy()

    def rettangolo(self, dove):
        """dove: -1 = la finestra in primo piano, altrimenti il numero del monitor."""
        m = schermi()
        if 0 <= dove < len(m):
            return sedici_noni(*m[dove])
        h, p, r, q = _u.GetForegroundWindow(), W.DWORD(), W.RECT(), W.POINT(0, 0)
        if not h or not _u.IsWindowVisible(h) or _u.IsIconic(h):
            return None
        _u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == os.getpid() or not _u.GetClientRect(h, ctypes.byref(r)) or r.right < 960 or r.bottom < 540:
            return None
        _u.ClientToScreen(h, ctypes.byref(q))
        return sedici_noni(q.x, q.y, r.right, r.bottom)

    def guarda(self, dove):
        """(fotogramma 1280x720, centro a grandezza piena, larghezza vera) oppure None."""
        r = self.rettangolo(dove)
        if not r:
            return None
        x, y, w, h = r
        m = max(12, int(w * 0.015))
        return self._prendi(x, y, w, h, LARGO, ALTO), self._prendi(x + w // 2 - m, y + round((h - 1) * 0.4996) - m, 2 * m, 2 * m, 2 * m, 2 * m), w

    def chiudi(self):
        for dc, bmp, _ in self.tele.values():
            _g.DeleteDC(dc)
            _g.DeleteObject(bmp)
        self.tele = {}


# ---------- riconoscimento dell'HUD ----------
STELLE_X, STELLE_Y, STELLA = (0.881, 0.9, 0.919, 0.938, 0.957, 0.976), 0.0409, (0.006, 0.0098)
CUORE, VITA, FOCUS, LUCIA = (0.0225, 0.0329), (0.033, 0.1285, 0.0329), (0.033, 0.109, 0.0604), 0.572
# una stella vera, 25 x 23 punti
FORMA = np.unpackbits(np.frombuffer(base64.b64decode("AAwAAAYAAAeAAAPAAAHgAAH4AAD8Af///3///4///wP//wD//gAf/gAH/gAH/4AD/8AB/+AB+fgA+HwAcA4AcAOAIABAAAAA"), np.uint8))[:25 * 23].reshape(23, 25)
ACCESE = ("bianche", "rosse", "contorno")


def _pesi(da, a):
    """Rimpicciolire o ingrandire in una direzione, come fa Pillow (bilineare con la media dei punti coperti): (indici, pesi)."""
    k = da / a
    largo = max(1.0, k)
    c = (np.arange(a) + 0.5) * k
    i0 = np.floor(c - largo).astype(int)
    idx = i0[:, None] + np.arange(int(math.ceil(2 * largo)) + 2)
    p = np.clip(1 - np.abs(idx + 0.5 - c[:, None]) / largo, 0, None) * ((idx >= 0) & (idx < da))
    return np.clip(idx, 0, da - 1), (p / p.sum(1, keepdims=True)).astype(np.float32)


def ridimensiona(m, h, w):
    (ix, px), (iy, py) = _pesi(m.shape[1], w), _pesi(m.shape[0], h)
    x = sum(m[:, ix[:, j]] * px[:, j] for j in range(ix.shape[1]))
    return sum(x[iy[:, j]] * py[:, j][:, None] for j in range(iy.shape[1]))


def _cresci(m, op):
    p, out = np.pad(m, 1), m.copy()
    for y in range(3):
        for x in range(3):
            out = op(out, p[y:y + m.shape[0], x:x + m.shape[1]])
    return out


def _rosa(p):
    r, g, b = p[..., 0], p[..., 1], p[..., 2]
    return (r > 185) & (r - g > 35) & (b > 140) & (b < 235) & (b - g > 5)


def _tondo(x, y):
    return int(round(x * (LARGO - 1))), int(round(y * (ALTO - 1)))


class Lettore:
    """Un fotogramma -> quello che c'è scritto nell'HUD."""

    def __init__(self):
        self.maschere, self.barra, self.n = {}, None, 0
        (self.ix, self.px), (self.iy, self.py) = _pesi(LARGO, 480), _pesi(ALTO, 270)
        self.lampi, self.nel_lampo, self.prima, self.cambiato = deque(maxlen=6), False, None, -1e9
        self.media, self.grigio, self.caduto, self.hud, self.ultime, self.ultima_vita = None, None, -1e9, -1e9, (0, -1e9), (1.0, -1e9)

    # stelle: si accendono da destra, tutte uguali; quelle spente restano semitrasparenti
    def _maschera(self, q):
        if q not in self.maschere:
            t = np.rint(ridimensiona(FORMA.astype(np.float32) * 255, *q)) > 127
            dentro = _cresci(_cresci(t, np.logical_and), np.logical_and)
            self.maschere[q] = t, dentro, _cresci(t & ~_cresci(t, np.logical_and), np.logical_or)
        return self.maschere[q]

    def stelle(self, f):
        caselle, y = [], STELLE_Y
        for x in STELLE_X:
            cx, cy = _tondo(x, y)
            r, g, b = c = f[cy - 1:cy + 2, cx - 1:cx + 2].reshape(-1, 3).mean(0)
            (x0, y0), (x1, y1) = _tondo(x - STELLA[0], y - STELLA[1]), _tondo(x + STELLA[0], y + STELLA[1])
            q = f[y0:y1 + 1, x0:x1 + 1]
            t, dentro, bordo = self._maschera(q.shape[:2])
            lo, hi = q.min(2), q.max(2)
            bianco = (lo > 165) & (hi - lo < 45)
            che = "bianche" if c.min() > 165 and c.max() - c.min() < 45 else "rosse" if r > 80 and r > 2.2 * g and r > 2.2 * b else "buio" if c.max() < 65 else "?"
            if che in ("bianche", "rosse"):
                su = bianco | ((q[..., 0] > 80) & (q[..., 0] > 2.2 * q[..., 1]) & (q[..., 0] > 2.2 * q[..., 2]))
                if (su & t).sum() / max((su | t).sum(), 1) < 0.48:      # le cifre delle munizioni stanno nello stesso punto
                    che = "?"
            elif che == "buio" and dentro.any() and hi[dentro].mean() < 80 and bianco[dentro].mean() < 0.05 and bianco[bordo].mean() >= 0.12:
                che = "contorno"
            caselle.append((che, q))
        su = [c for c, _ in caselle if c in ACCESE]
        n = len(su)
        if not n or any(c not in ACCESE for c, _ in caselle[-n:]) or len(set(su)) != 1 or not self._spente(caselle[:6 - n]):
            return 0, ""
        return n, su[0]

    def _spente(self, caselle):
        """Un'insegna o una finestra non ha accanto stelle spente tutte uguali."""
        col = []
        for _, q in caselle:
            t, q = self._maschera(q.shape[:2])[0], q.astype(float)
            lum = q.mean(2)
            if lum.std() < 1e-6:
                return False
            if abs(np.corrcoef(t.ravel().astype(float), lum.ravel())[0, 1]) >= 0.3:
                col.append(q[t].mean(0))
            elif not (lum.mean() < 70 and lum.std() < 30):
                return False
        return len(col) < 2 or float(np.array(col).std(0).mean()) <= 15

    @staticmethod
    def _riga(f, x0, x1, y):
        (a, r), (b, _) = _tondo(x0, y), _tondo(x1, y)
        return f[r, a:b + 1]

    def vita(self, f):
        """(quanta vita, chi stai usando): la barra di Lucia è più corta. Tutte e due hanno un divisore bianco a metà."""
        x, y = _tondo(*CUORE)
        if not _rosa(f[y - 1:y + 2, x - 1:x + 2].reshape(-1, 3).mean(0).astype(int)):
            return None, ""
        riga = self._riga(f, *VITA)
        rosa, corta = _rosa(riga), int(round(len(riga) * LUCIA))
        meta = self._meta(riga, rosa)
        if meta is not None:
            self.barra = min(len(riga), int(round(2 * meta)) + 1)
        fine = int(np.where(rosa)[0].max()) + 1 if rosa.any() else 0
        if self.barra is None and fine > corta * 1.06:
            self.barra = len(riga)
        barra = self.barra or corta                      # lunghezza ancora ignota: meglio perdere un allarme di Jason che farne uno falso a Lucia
        chi = ("lucia" if self.barra / len(riga) < 0.78 else "jason") if meta is not None or fine > corta * 1.06 else ""
        return min(1.0, min(fine, barra) / barra), chi

    @staticmethod
    def _meta(riga, rosa):
        n = len(riga)
        da, a, buco, i = int(n * 0.2), int(n * 0.62), max(3, int(n * 0.04)), int(n * 0.2)
        while i < a:
            if rosa[i - 1] and not rosa[i]:
                j = i
                while j < n and not rosa[j] and j - i <= buco:
                    j += 1
                if j < n and rosa[j] and j - i <= buco:
                    return (i + j - 1) / 2
                i = j
            i += 1
        lo, hi = riga.min(1), riga.max(1)
        chiari = [k for k in np.where((lo > 170) & (hi - lo < 45))[0] if da <= k < a]
        return float(chiari[0]) if chiari else None

    def focus(self, f):
        riga = self._riga(f, *FOCUS)
        g, b = riga[:, 1], riga[:, 2]
        pieno, vuoto = (b > 195) & (b - g > 70), (b > 80) & (b - g > 12) & (b - g <= 70)
        if (pieno | vuoto).mean() < 0.7:
            return None
        return (int(np.where(pieno)[0].max()) + 1) / len(riga) if pieno.any() else 0.0

    @staticmethod
    def croce(img, largo):
        """La croce al centro: gialla = nemico a terra, rossa = ucciso. Quattro bracci in diagonale col centro vuoto:
        una macchia rossa (sangue, fuoco, un'auto) ha colore anche sugli assi."""
        r, g, b = img[..., 0], img[..., 1], img[..., 2]
        gialli = (r > 165) & (g > 150) & (r - g < 42) & (g - r < 12) & (b < 0.65 * np.minimum(r, g))
        rossi = (r > 120) & (r > 4 * g) & (r > 4 * b)
        h, w = r.shape
        k = largo / 2000
        passi, giro = np.arange(4, 23) * k, int(np.ceil(10 * k))
        bordo = int(np.ceil(23 * k)) + giro + 2
        spost = np.arange(-giro, giro + 1)
        xx, yy = np.round((w - 1) * 0.5 + spost).astype(int)[None, :], np.round((h - 1) * 0.5 + spost).astype(int)[:, None]

        def lungo(m, versi, cy, cx):
            return np.stack([m[(cy[..., None] + np.round(sy * passi)).astype(int) + bordo, (cx[..., None] + np.round(sx * passi)).astype(int) + bordo].sum(-1) for sx, sy in versi])
        for nome, m in (("gialla", gialli), ("rossa", rossi)):
            if m.sum() < 6:
                continue
            md = m.copy()
            md[1:] |= m[:-1]
            md[:-1] |= m[1:]
            md[:, 1:] |= md[:, :-1]
            md[:, :-1] |= md[:, 1:]
            md = np.pad(md, bordo)
            bracci = lungo(md, ((-1, -1), (1, -1), (-1, 1), (1, 1)), yy, xx)
            ok = (bracci >= 2).sum(0)
            iy, ix = np.unravel_index(int((ok * 1000 + bracci.sum(0)).argmax()), ok.shape)
            cy, cx, a = yy[iy, 0], xx[0, ix], bracci[:, iy, ix]
            assi = lungo(md, ((-1, 0), (1, 0), (0, -1), (0, 1)), np.array(cy), np.array(cx))
            soglia = max(2.0, 0.5 * a[a >= 2].mean()) if (a >= 2).any() else 2.0
            r0 = max(1, int(round(2 * k)))
            buco = m[max(cy - r0, 0):cy + r0 + 1, max(cx - r0, 0):cx + r0 + 1]
            py, px = np.mgrid[0:h, 0:w]
            dist = np.hypot(py - cy, px - cx)
            anello = (dist >= 4 * k) & (dist <= 22 * k)
            if ok[iy, ix] >= 3 and (assi >= soglia).sum() <= 1 and buco.mean() <= 0.3 and (m[anello].mean() if anello.any() else 1.0) <= 0.3:
                return nome
        return ""

    @staticmethod
    def vignetta(p):
        """p: fotogramma 64x36. Nemico a terra = tutti e quattro i bordi gialli."""
        q = np.minimum(p[..., 0], p[..., 1]) - p[..., 2]
        orlo = min(q[:3].mean(), q[-3:].mean(), q[:, :3].mean(), q[:, -3:].mean())
        return float(np.clip((orlo - 18) / 18, 0, 1) * np.clip((orlo - q[12:24, 22:42].mean() - 6) / 12, 0, 1))

    @staticmethod
    def selettore(f):
        """I due ritratti in basso a destra (R1): chi ha il bordo bianco. Il cuore rosa in mezzo dà la posizione e la scala."""
        s = f[int(0.78 * ALTO):, int(0.78 * LARGO):].astype(np.int16)
        r, g, b = s[..., 0], s[..., 1], s[..., 2]
        ys, xs = np.where((r > 215) & (g > 55) & (g < 140) & (b > 120) & (b < 205) & (r - g > 100) & (b - g > 25))
        if len(xs) < 20:
            return ""
        vicini = (np.abs(xs - np.median(xs)) < 40) & (np.abs(ys - np.median(ys)) < 40)
        xs, ys = xs[vicini], ys[vicini]
        if len(xs) < 20:
            return ""
        lw, lh = (np.percentile(v, 97) - np.percentile(v, 3) + 1 for v in (xs, ys))
        if not (6 <= lw <= 80 and 0.6 < lh / lw < 1.4 and len(xs) > 0.35 * lw * lh):
            return ""
        x, y, bianco = xs.mean(), ys.mean(), s.min(2) > 195

        def bordo(da, a):
            q = bianco[int(max(0, y - 2.7 * lw)):int(min(s.shape[0], y + 2.7 * lw)), int(max(0, x + da * lw)):int(min(s.shape[1], x + a * lw))]
            return min(q.mean(0).max(), q.mean(1).max()) if min(q.shape) >= 4 else 0.0
        sx, dx = bordo(-5, -0.2), bordo(0.2, 5)
        return "jason" if sx > 0.35 and sx > 2.5 * dx else "lucia" if dx > 0.35 and dx > 2.5 * sx else ""

    def cambio(self, lum, dett, hud, ora):
        """Il cambio personaggio: due lampi quasi senza dettagli a 1,2-4 secondi, in mezzo la città dall'alto, senza HUD."""
        dt = 0.0 if self.prima is None else min(ora - self.prima, 0.5)
        self.prima = ora
        if hud:
            self.lampi.clear()
            self.nel_lampo = False
            return False
        lampo, si = lum >= 165 and dett <= 19, False
        if not lampo and dett >= 21 and lum <= 150 and self.lampi:
            self.lampi[-1] = (self.lampi[-1][0], self.lampi[-1][1] + dt)
        if lampo and not self.nel_lampo:
            if self.lampi and ora - self.cambiato > 8 and 1.2 <= ora - self.lampi[-1][0] <= 4 and self.lampi[-1][1] >= 0.3:
                si, self.cambiato = True, ora
            self.lampi.append((ora, 0.0))
        self.nel_lampo = lampo
        return si

    def dettagli(self, f):
        g = f[:, :, 1].astype(np.float32)
        x = sum(g[self.iy[:, j]] * self.py[:, j][:, None] for j in range(self.iy.shape[1]))
        q = np.rint(sum(x[:, self.ix[:, j]] * self.px[:, j] for j in range(self.ix.shape[1])))
        c = q[1::2, 1::2]
        return float((np.abs(c - q[1::2, 0:-1:2]) + np.abs(c - q[0:-1:2, 1::2])).mean())

    def caduta(self, p, vita, stelle, ora):
        """Morte o arresto: lo schermo perde il colore, o vira tutto al rosso-marrone. Arresto se avevi le stelle e la vita era buona."""
        q = p.reshape(-1, 3)
        mx, mn = q.max(1), q.min(1)
        s = (mx - mn) / np.maximum(mx, 1)
        sat = float(s.mean())
        if vita is not None:
            self.hud, self.ultima_vita = ora, (vita, ora)
        if stelle:
            self.ultime = stelle, ora
        giu = sat < 0.065 and q.mean() > 25 and self.media is not None and sat < self.media * 0.4
        v = s > 0.08
        if v.mean() > 0.3:
            r, g, b = q[v].T
            z = np.exp(1j * np.arctan2(0.866 * (g - b), r - 0.5 * (g + b))).mean()
            tinta = (np.degrees(np.angle(z)) + 360) % 360
            giu = giu or (sat > 0.45 and abs(z) > 0.95 and (tinta < 25 or tinta > 345))
        if not giu:
            self.media, self.grigio = sat if self.media is None else self.media * 0.97 + sat * 0.03, None
            return ""
        self.grigio = self.grigio or ora
        if ora - self.grigio >= 0.5 and ora - self.caduto > 15 and ora - self.hud < 8:
            self.caduto = ora
            return "arresto" if self.ultime[0] and ora - self.ultime[1] < 3 and self.ultima_vita[0] > 0.3 and ora - self.ultima_vita[1] < 4 else "morte"
        return ""

    def leggi(self, f, centro, largo, ora):
        alto = f[:72].astype(np.int16)                   # l'HUD sta tutto nella striscia in alto
        p = f.reshape(36, 20, 64, 20, 3).mean((1, 3), dtype=np.float32)
        n, che = self.stelle(alto)
        croce, giallo = self.croce(centro.astype(np.int16), largo), self.vignetta(p)
        vita, chi = self.vita(alto)
        focus = self.focus(alto)
        hud = vita is not None or focus is not None or n > 0
        cambio = self.cambio(float(p.mean()), 99.0 if hud else self.dettagli(f), hud, ora)
        if cambio:
            self.barra = None
        self.n += 1
        return {"stelle": n, "che": che, "croce": croce, "giallo": max(giallo, 0.8) if croce == "gialla" else giallo, "vita": vita, "chi": chi, "focus": focus,
                "cambio": cambio, "sceglie": self.selettore(f) if self.n % 3 == 0 else None, "giu": self.caduta(p, vita, n, ora)}


# ---------- la modalità ----------
class Gta6:
    RITMO, PIANO = 1 / 18, 0.4                           # secondi tra una lettura e l'altra: mentre giochi, mentre aspetto
    RESTA = 45                                           # secondi senza HUD (filmati, menu) prima di tornare alla scena

    def __init__(self, imp):
        self.imp, self.lock = imp, threading.RLock()
        self.demo, self.giro, self.errore, self.filo, self.ms = None, None, "", None, 0.0
        self.legge = lambda: Occhio()
        self.azzera()
        self.attiva()

    def azzera(self):
        self.letto, self.visto, self.di_fila, self.lettore = {}, -1e9, 0, Lettore()
        self.st = {"chi": "", "stelle": 0, "che": "", "vita": None, "focus": None, "uccisi": 0, "morti": 0, "arresti": 0, "giallo": 0.0}
        self.ev, self.cand, self.cand_n, self.stelle_t, self.vite, self.fuochi, self.fuoco_fino = [], None, 0, 0.0, deque(maxlen=5), deque(maxlen=40), 0.0
        self.croci, self.chi_c, self.chi_n, self.scelto, self.scelto_t, self.scambio_t = {"rossa": False, "gialla": False}, "", 0, "", -1e9, -1e9
        self.serie, self.ultimo, self.recenti = 0, -1e9, []
        self.peso, self.luce, self.tin, self.giallo, self.rage, self.agg = dict.fromkeys(PESI, 0.0), 1.0, tinte(""), 0.0, 0.0, 0.0

    # ---- lettura
    def attiva(self):
        """Fa partire o lascia finire il filo che guarda lo schermo, secondo l'impostazione."""
        if self.imp["attivo"] and not (self.filo and self.filo.is_alive()):
            self.filo = threading.Thread(target=self._guarda, daemon=True)
            self.filo.start()

    def _guarda(self):
        occhio = self.legge()
        while self.imp["attivo"]:
            da = time.monotonic()
            try:
                v = occhio.guarda(self.imp["dove"])
                if v:
                    self.ricevi(*v, da)
                self.errore = ""
            except (OSError, ValueError) as e:
                self.errore = str(e)
            dura = time.monotonic() - da
            self.ms = self.ms * 0.9 + dura * 100
            time.sleep(max(0.02, (self.RITMO if self.in_partita() or self.di_fila else self.PIANO) - dura))
        occhio.chiudi()
        with self.lock:
            self.azzera()

    def ricevi(self, f, centro, largo, ora):
        if not self.in_partita(ora):                     # finché non vedo per un po' la barra della vita di Jason o Lucia, non è GTA VI
            alto = f[:72].astype(np.int16)
            si = self.lettore.vita(alto)[1] != ""         # il focus di Lucia può non vedersi: non lo pretendo
            self.di_fila = self.di_fila + 1 if si else 0
            if self.di_fila < 12:
                return
            with self.lock:
                self.azzera()
                self.visto = ora
        r = self.lettore.leggi(f, centro, largo, ora)
        with self.lock:
            self._segna(r, ora)

    def _segna(self, r, ora):
        """Rende stabili le letture e trova gli eventi."""
        s, nuovi = self.st, []
        if r["stelle"] or r["vita"] is not None or r["focus"] is not None:
            self.visto = ora
        if r["stelle"]:                                  # cambiano dopo 3 letture uguali e si spengono dopo 1,5 secondi: lampeggiano mentre semini la polizia
            self.stelle_t, k = ora, (r["stelle"], r["che"])
            self.cand_n = self.cand_n + 1 if k == self.cand else 1
            self.cand = k
            if self.cand_n >= (8 if k[0] == 1 and not s["stelle"] else 3):
                s["stelle"], s["che"] = k
        elif ora - self.stelle_t > 1.5:
            s["stelle"], s["che"], self.cand, self.cand_n = 0, "", None, 0
        if r["vita"] is None:
            self.vite.clear()
            s["vita"] = None
        else:
            self.vite.append(r["vita"])
            s["vita"] = float(np.median(self.vite))
        s["focus"] = r["focus"]
        if r["focus"] is None:
            self.fuochi.clear()
        else:                                            # un calo graduale = lo stai usando; un salto = cambio di scena
            self.fuochi.append((ora, r["focus"]))
            v = [x for t, x in self.fuochi if 0.25 <= ora - t <= 0.8]
            if v and 0.015 <= max(v) - r["focus"] <= 0.25:
                self.fuoco_fino = ora + 0.5
        for c in ("rossa", "gialla"):
            if r["croce"] == c and not self.croci[c]:
                nuovi.append(("ucciso" if c == "rossa" else "incapacitato", 0))
            self.croci[c] = r["croce"] == c
        era = s["chi"]
        if r["sceglie"]:
            self.scelto, self.scelto_t = r["sceglie"], ora
        elif self.scelto and ora - self.scelto_t > 0.4:
            if self.scelto != s["chi"]:
                s["chi"], self.scambio_t, self.chi_c, self.chi_n = self.scelto, ora, "", 0
            self.scelto = ""
        if r["cambio"] and ora - self.scambio_t > 15:
            s["chi"] = {"jason": "lucia", "lucia": "jason"}.get(s["chi"], "")
            self.chi_c, self.chi_n = "", 0
        if r["chi"]:
            self.chi_n = self.chi_n + 1 if r["chi"] == self.chi_c else 1
            self.chi_c = r["chi"]
            if self.chi_n >= 4:
                s["chi"] = r["chi"]
        if era and s["chi"] != era:
            nuovi.append(("cambio", s["chi"]))
        s["giallo"] = r["giallo"]
        if r["giu"]:
            s["morti" if r["giu"] == "morte" else "arresti"] += 1
            self.serie, self.recenti = 0, []
            nuovi.append((r["giu"], 0))
        self.ev = [x for x in self.ev if ora - x[0] < 7]
        for tipo, k in nuovi:
            self._evento(tipo, k, ora)

    def _evento(self, tipo, k, ora):
        if tipo in ("ucciso", "incapacitato"):
            if tipo == "ucciso":
                self.st["uccisi"] += 1
                self.serie = self.serie + 1 if ora - self.ultimo <= SERIE else 1
                self.ultimo = ora
                self.recenti = [x for x in self.recenti if ora - x < 4] + [ora]
                k = len(self.recenti)
                tipo = "livello" if self.serie in LIVELLI[1:] else "combo" if k >= 3 else tipo      # al posto del colpo rosso, non insieme
            # colpi a raffica: contano tutti, ma le luci ne mostrano pochi, così non fanno mai più di 3 lampi al secondo
            if any(ora - a < (1.6 if b in ("combo", "livello") else 0.62) for a, b, _ in self.ev if b in ("ucciso", "incapacitato", "combo", "livello")):
                return
        self.ev.append((ora, tipo, k))

    # ---- stato
    def in_partita(self, ora=None):
        return (ora or time.monotonic()) - self.visto < self.RESTA

    def situazione(self):
        with self.lock:
            s, ora = self.st, time.monotonic()
            dt = min(0.2, ora - self.agg)
            if dt > 0.015:                               # i colori si chiedono per ogni luce: i passaggi avanzano una volta sola
                self.agg = ora
                poca = s["vita"] is not None and s["vita"] < 0.25
                su = {"contorno": s["che"] == "contorno", "sirene": s["che"] == "bianche", "nascosto": s["che"] == "rosse", "focus": ora < self.fuoco_fino, "vita": poca}
                for k in PESI:
                    self.peso[k] = min(1.0, max(0.0, self.peso[k] + (dt / 0.25 if su[k] else -dt / 0.5)))
                self.giallo += (min(1.0, s["giallo"] * 1.4) - self.giallo) * min(1.0, dt / (0.06 if s["giallo"] * 1.4 > self.giallo else 0.45))
                if ora - self.ultimo > SERIE:
                    self.serie = 0
                liv = sum(self.serie >= x for x in LIVELLI)
                meta = 0.25 + 0.75 * min(1.0, (self.serie - 3) / 9) if liv else 0.0
                self.rage += (meta - self.rage) * min(1.0, dt / (0.3 if meta > self.rage else 1.6))
                self.tin = self.tin + (tinte(s["chi"]) - self.tin) * min(1.0, dt * 3)
                occupato = max(self.peso.values()) > 0.02 or self.giallo > 0.02 or self.rage > 0.02 or any(ora - a < 1 for a, _, _ in self.ev)
                self.luce = min(1.0, max(0.0, self.luce + (-dt / 0.12 if occupato else dt / 0.8)))
            return {"chi": s["chi"], "tinte": self.tin, "base": self.luce, "w": dict(self.peso), "stelle": s["stelle"] or (self.cand or (1,))[0], "salute": 1.0 if s["vita"] is None else s["vita"],
                    "focus": s["focus"], "giallo": self.giallo, "serie": self.rage, "livello": sum(self.serie >= x for x in LIVELLI), "uccisi": s["uccisi"], "ev": [(ora - a, b, c) for a, b, c in self.ev]}

    def _prova(self):
        """(id, secondi da quando è iniziato) dell'effetto in prova, o None."""
        ora = time.monotonic()
        if self.demo:
            if ora - self.demo[1] <= EFFETTI[self.demo[0]][2]:
                return self.demo[0], ora - self.demo[1]
            self.demo = None
        if self.giro is not None:
            e = ora - self.giro
            for id, x in EFFETTI.items():
                if e < x[2]:
                    return id, e
                e -= x[2]
            self.giro = None
        return None

    def comanda(self, attivo):
        return bool(self._prova() or (attivo and self.in_partita()))

    def colori(self, pos, morbido):
        p = self._prova()
        return fotogramma(pos, p[1], EFFETTI[p[0]][3](p[1]), morbido) if p else fotogramma(pos, time.monotonic(), self.situazione(), morbido)

    def prova(self, id):
        if id in EFFETTI:
            self.giro, self.demo = None, (id, time.monotonic())

    def prova_tutti(self, si):
        self.demo, self.giro = None, time.monotonic() if si else None

    def titoli(self):
        p = self._prova()
        if p:
            i = list(EFFETTI).index(p[0]) + 1
            return EFFETTI[p[0]][0], EFFETTI[p[0]][1] + (f". Effetto {i} di {len(EFFETTI)}" if self.giro is not None else ". È una prova.")
        s = self.st
        come = {"bianche": "Ricercato", "rosse": "Nascosto", "contorno": "Crimine non denunciato"}.get(s["che"])
        return NOMI[s["chi"]], (f"{come}, {s['stelle']} stell{'a' if s['stelle'] == 1 else 'e'}" if come else "Nessuno ti cerca") + f". Eliminati: {s['uccisi']}"

    def per_schermo(self):
        """Per lo schermo del dissipatore: vedi Cs2.per_schermo."""
        p = self._prova() if self.giro is not None else None
        if not p and not (self.imp["attivo"] and self.in_partita()):
            return None
        s = EFFETTI[p[0]][3](p[1]) if p else self.situazione()
        giu = next((b for e, b, _ in s["ev"] if b in ("morte", "arresto") and e < 6), "")
        che = max(PESI[:3], key=lambda k: s["w"].get(k, 0))
        che = che if s["w"].get(che, 0) > 0.5 else ""
        film = "gtagiu" if giu else "gtasirene" if che == "sirene" else "gtanascosto" if che == "nascosto" else "gtalucia" if s["chi"] == "lucia" else "gtajason"
        vita, B, G = min(100, round(100 * s["salute"]) + 1), "FFFFFF", "9AA4B2"
        stato = {"morte": ("FF4655", "MORTO"), "arresto": ("6FB4FF", "ARRESTATO")}.get(giu) or {"sirene": ("FF4655", "RICERCATO"), "nascosto": ("FFA040", "NASCOSTO"), "contorno": ("FFFFFF", "SOSPETTO")}.get(che, ("7CFFB2", "LIBERO"))
        stelle = s["stelle"] if che else 0
        serie = ("SERIE", -1, f"{'B45AFF' if s['livello'] >= 4 else 'FF4F9A'}{('BRACE', 'FUOCO', 'INFERNO', 'RAGE VI')[s['livello'] - 1]}") if s["livello"] else ("STATO", -1, stato[0] + stato[1])
        fuoco = s["focus"]
        caselle = [("VITA", vita, f"{'FF4655' if vita < 25 else B}{vita}"), ("FOCUS", round(100 * fuoco), f"{B}{round(100 * fuoco)}") if fuoco is not None else (),
                   ("STELLE", -1, f"{'FFD25A' if stelle else B}{stelle}", f"{G}/6"), ("PERSONAGGIO", -1, f"{B}{NOMI[s['chi']].upper()}"), ("ELIMINATI", -1, f"{B}{s['uccisi']}"), serie if not giu else ("STATO", -1, stato[0] + stato[1])]
        scritte = [f"VITA\n{vita}", f"FOCUS\n{round(100 * fuoco)}" if fuoco is not None else "", f"STELLE\n{stelle}/6", f"ELIMINATI\n{s['uccisi']}", NOMI[s["chi"]].upper(), stato[1]]
        return film, scritte, "#ff5a66" if giu or che == "sirene" or vita < 25 else "#ffffff", caselle

    def stato(self):
        return {"attivo": self.imp["attivo"], "morbido": self.imp["morbido"], "dove": self.imp["dove"], "schermi": [f"{w}x{h}" for _, _, w, h in schermi()], "errore": self.errore,
                "in_partita": bool(self.imp["attivo"] and self.in_partita()), "tutti": self.giro is not None and self._prova() is not None}

    def riga(self):
        """Per il rapporto."""
        if not self.imp["attivo"]:
            return "  GTA VI: spento"
        s = self.st
        return (f"  GTA VI: legge {'la finestra davanti' if self.imp['dove'] < 0 else 'lo schermo ' + str(self.imp['dove'] + 1)}, {self.ms:.0f} ms per lettura, partita: {'sì' if self.in_partita() else 'no'}, "
                f"visto da: {min(9999, time.monotonic() - self.visto):.0f} s, stelle: {s['stelle']} {s['che']}, vita: {s['vita']}, chi: {s['chi'] or '?'}, eliminati: {s['uccisi']}, errore: {self.errore or 'nessuno'}")
