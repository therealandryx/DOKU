"""Modalità Musica: ascolta quello che suona sul PC (Spotify, YouTube, giochi) e lo trasforma in colori.

Non registra e non salva niente: di ogni pezzetto di audio tiene solo quanto sono forti bassi, medi e alti.
Sicurezza: la luce può fare un salto al massimo 3 volte al secondo, qualunque musica arrivi (vedi Analisi.senti)."""
import base64
import math
import threading
import time
import warnings
from collections import deque

import numpy as np

SR, BLOCCO, FINESTRA = 48000, 1024, 2048
PASSO = BLOCCO / SR                                      # ~21 ms
SALTO = 0.38                                             # secondi tra un salto di luce e il successivo
BASE = {"attiva": False, "effetto": "barre", "bassi": 1.0, "medi": 1.0, "alti": 1.0, "sensibilita": 1.0, "morbidezza": 0.35,
        "fondo": 0.12, "colori": [[255, 10, 30], [122, 0, 255], [0, 200, 255]], "uscita": ""}
LIMITI = {"bassi": (0, 2), "medi": (0, 2), "alti": (0, 2), "sensibilita": (0.3, 2), "morbidezza": (0, 1), "fondo": (0, 0.6)}
EFFETTI = {"barre": ("Tre zone", "Bassi a sinistra, medi al centro, alti a destra"),
           "centro": ("Cassa dal centro", "I bassi si allargano dal centro verso i lati"),
           "battito": ("Tutta la stanza", "Ogni luce pulsa con i bassi, gli alti accendono i bordi"),
           "onda": ("Onda", "Ogni colpo parte dal centro e corre ai lati"),
           "mescola": ("Colori mescolati", "Il colore cambia con il suono che prevale")}
_F = np.fft.rfftfreq(FINESTRA, 1 / SR)
_BANDE = [(_F >= a) & (_F < b) for a, b in ((30, 160), (160, 2500), (2500, 12000))]
_HANN = np.hanning(FINESTRA)


def per_schermo(m):
    """La scena per lo sfondo del dissipatore: onde dal centro coi colori della musica. A tempo no: a ogni cambio di video lo schermo si ferma un secondo e mezzo."""
    return {"effetto": "centro", "colori": m["colori"], "velocita": 1.0}


def pulisci(m):
    """Impostazioni valide qualunque cosa arrivi (finestra o file)."""
    m, p = m if isinstance(m, dict) else {}, dict(BASE)
    for k, (a, b) in LIMITI.items():
        if isinstance(m.get(k), (int, float)) and math.isfinite(m[k]):
            p[k] = min(b, max(a, float(m[k])))
    p["attiva"], p["uscita"] = bool(m.get("attiva")), str(m.get("uscita") or "")[:200]
    if m.get("effetto") in EFFETTI:
        p["effetto"] = m["effetto"]
    try:
        c = [[min(255, max(0, int(v))) for v in x[:3]] for x in m["colori"]]
        if len(c) == 3 and all(len(x) == 3 for x in c):
            p["colori"] = c
    except (KeyError, TypeError, ValueError):
        pass
    return p


class Analisi:
    """Il calcolo, separato dall'audio: si prova anche senza musica."""

    def __init__(self):
        self.buf = np.zeros(FINESTRA)
        self.alto, self.basso = np.full(3, -30.0), np.full(3, -60.0)      # quanto è forte e quanto è piano il brano, per banda (dB)
        self.liv, self.volume = np.zeros(3), -99.0
        self.storia = deque([np.zeros(3)] * 60, 60)      # ~1,3 secondi: serve all'onda
        self.eco = np.zeros(3)                           # medi e alti di poco fa: i piatti cadono tra una cassa e l'altra
        self.tempo, self.salto, self.cassa = 0.0, -9.0, -9.0

    def senti(self, blocco, imp):
        """Un blocco di audio (una colonna, -1..1). Aggiorna liv: bassi, medi, alti da 0 a 1."""
        self.tempo += PASSO
        self.buf = np.concatenate([self.buf[len(blocco):], blocco])
        self.volume = 10 * math.log10(float(np.mean(self.buf ** 2)) + 1e-12)
        sp = np.abs(np.fft.rfft(self.buf * _HANN)) ** 2
        db = 10 * np.log10(np.array([sp[b].sum() for b in _BANDE]) + 1e-9)
        if self.volume < -65:                            # silenzio
            v = np.zeros(3)
        else:
            self.alto = np.maximum(db, self.alto - 1.2 * PASSO)
            self.basso = np.clip(np.minimum(db, self.basso + 4 * PASSO), self.alto - 30, self.alto - 9)
            v = np.clip((db - self.basso) / (self.alto - self.basso), 0, 1) ** 1.8
            v = np.clip(v * [imp["bassi"], imp["medi"], imp["alti"]] * imp["sensibilita"], 0, 1)
        # Un salto dura al massimo 80 ms e in quel tempo la luce sale soltanto; poi, per il resto degli 0,38 s, scende o quasi non sale
        # (sotto il 10% non è un lampo). Così anche con suoni a raffica i lampi restano meno di 3 al secondo.
        # Decide la cassa; medi e alti fanno partire un salto solo se la cassa tace da un po'.
        self.eco = np.maximum(v, self.eco * math.exp(-PASSO / 0.6)) * [0, 1, 1]
        su = np.maximum(v, self.eco if self.volume >= -65 else 0) - self.liv
        if self.tempo - self.salto >= SALTO and (su[0] > 0.12 or (su.max() > 0.12 and self.tempo - self.cassa > 1.2)):
            self.salto = self.tempo
            if su[0] > 0.12:
                self.cassa = self.tempo
        if self.tempo - self.salto < 0.08:
            sale, scende = su * (1 - 0.75 * imp["morbidezza"]), np.zeros(3)
        else:
            su = v - self.liv
            sale, scende = np.minimum(su, 0.15 * PASSO), su * (1 - math.exp(-PASSO / (0.09 + 0.7 * imp["morbidezza"])))
        self.liv = np.clip(self.liv + np.where(su > 0, sale, scende), 0, 1)
        self.storia.append(self.liv)


def disegna(effetto, colori, fondo, pos, liv, storia):
    """Un colore per LED, 0..255. liv: bassi, medi, alti; storia: i livelli passati, dal più vecchio."""
    c, pos, L = np.asarray(colori, float), np.asarray(pos, float), np.asarray(liv, float)
    d = np.abs(pos - 0.5) * 2
    luce = lambda x: fondo + (1 - fondo) * x

    def mescola(L):                                      # L: una riga di livelli per LED
        w = L ** 1.5 + 0.02
        return (w / w.sum(axis=1, keepdims=True)) @ c * luce((L * [1, 0.85, 0.75]).max(axis=1))[:, None]

    if effetto == "barre":
        w = np.clip(1 - np.abs(pos[:, None] - np.array([1 / 6, 0.5, 5 / 6])) / (1 / 3), 0, 1)
        w[:, 0], w[:, 2] = np.where(pos < 1 / 6, 1, w[:, 0]), np.where(pos > 5 / 6, 1, w[:, 2])
        w = w * w * (3 - 2 * w)
        return (w * luce(L)) @ c
    if effetto == "centro":
        sotto = (c[1] * luce(L[1]) * (1 - d)[:, None] + c[2] * luce(L[2]) * d[:, None]) * 0.55
        q = (np.clip((0.1 + L[0] * 1.4 - d) / 0.5, 0, 1) * luce(L[0]))[:, None]
        return sotto * (1 - q) + c[0] * q
    if effetto == "battito":
        q = (d ** 2 * L[2])[:, None]
        return (c[0] * luce(L[0]) * (1 - 0.35 * L[1]) + c[1] * 0.35 * L[1] * luce(L[0])) * (1 - q) + c[2] * q
    if effetto == "onda":
        h = np.asarray(storia)
        return mescola(h[np.clip(len(h) - 1 - np.round(d * 0.7 / PASSO).astype(int), 0, len(h) - 1)])
    return mescola(np.repeat(L[None], len(pos), axis=0))


def finta(t, rnd):
    """Un blocco di una canzone inventata a 120 battiti: cassa, accordo e piatti."""
    x = t + np.arange(BLOCCO) / SR
    b, h = x % 0.5, (x + 0.25) % 0.5
    return (0.6 * np.sin(2 * math.pi * 55 * x) * np.exp(-b * 9) + 0.12 * np.sin(2 * math.pi * 440 * x) * (0.6 + 0.4 * np.sin(2 * math.pi * x / 2))
            + 0.1 * rnd.standard_normal(BLOCCO) * np.exp(-h * 22))


def anteprime(imp, led=32, fps=15):
    """Per la finestra: ogni effetto con i colori scelti, su due secondi di canzone finta."""
    a, rnd, foto = Analisi(), np.random.default_rng(1), []
    p = {**BASE, "colori": imp["colori"], "fondo": imp["fondo"]}
    for i in range(int(8 / PASSO)):
        a.senti(finta(i * PASSO, rnd), p)
        if i * PASSO >= 6 + len(foto) / fps and len(foto) < 2 * fps:
            foto.append((a.liv, list(a.storia)))
    pos = np.linspace(0, 1, led)
    return [{"id": k, "nome": n, "testo": t, "led": led, "fps": fps, "dati": base64.b64encode(np.concatenate(
        [np.clip(disegna(k, p["colori"], p["fondo"], pos, l, s), 0, 255) for l, s in foto]).astype(np.uint8).tobytes()).decode()} for k, (n, t) in EFFETTI.items()]


class Musica:
    """Un filo solo per tutta la vita di DOKU (l'audio di Windows vuole sempre lo stesso): ascolta quando serve, se no dorme."""

    def __init__(self, imp):
        self.imp, self.an, self.fonte, self.errore = imp, Analisi(), "", ""
        self._vai, self.uscite = threading.Event(), []
        self._filo = None

    def aggiorna(self, serve):
        """serve = le luci stanno seguendo la musica (o la finestra vuole l'elenco delle uscite)."""
        if serve:
            self._vai.set()
            if self._filo is None:
                self._filo = threading.Thread(target=self._giro, daemon=True)
                self._filo.start()
        else:
            self._vai.clear()

    def colori(self, pos):
        return disegna(self.imp["effetto"], self.imp["colori"], self.imp["fondo"], pos, self.an.liv, list(self.an.storia))

    def titoli(self):
        if self.errore:
            return "Musica", self.errore
        if not self.fonte:
            return "Musica", "Apro l'audio del PC…"
        return "Musica", "In attesa: fai partire una canzone." if self.an.volume < -65 else f"{EFFETTI[self.imp['effetto']][0]}: ascolto {self.fonte}"

    def _apri(self, sc):
        """L'uscita scelta, se c'è ancora; se no quella predefinita di Windows."""
        casse = sc.all_speakers()
        self.uscite = [s.name for s in casse]
        s = next((s for s in casse if s.name == self.imp["uscita"]), None) or sc.default_speaker()
        return s.id, s.name

    def _giro(self):
        while True:
            self._vai.wait()
            try:
                import soundcard as sc
                id, nome = self._apri(sc)
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")      # un avviso a ogni silenzio
                    with sc.get_microphone(id, include_loopback=True).recorder(samplerate=SR, blocksize=BLOCCO) as r:
                        self.fonte, self.errore, visto = nome, "", time.monotonic()
                        while self._vai.is_set():
                            x = r.record(numframes=BLOCCO)
                            self.an.senti(x.mean(axis=1) if x.ndim > 1 else x, self.imp)
                            if time.monotonic() - visto > 3:             # cuffie attaccate, uscita cambiata
                                visto = time.monotonic()
                                if self._apri(sc)[0] != id:
                                    break
            except Exception as e:
                self.errore = f"Non riesco ad ascoltare l'audio del PC ({type(e).__name__}). Riprovo da solo."
                time.sleep(2)
            if not self._vai.is_set():
                self.fonte, self.an = "", Analisi()
