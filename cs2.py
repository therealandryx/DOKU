"""Counter-Strike 2: è il gioco a mandare il suo stato (Game State Integration, funzione ufficiale di Valve).

CS2 legge  game/csgo/cfg/gamestate_integration_doku.cfg  e a ogni cambiamento manda qui un JSON con
round, bomba, vita, uccisioni... Niente lettura dello schermo né della memoria del gioco.

Il disegno è diviso in due: Cs2.situazione() riassume i dati del gioco, fotogramma() li trasforma in colori.
Gli stessi colori servono per le luci, per la striscia della finestra e per le anteprime degli effetti."""
import base64
import json
import math
import re
import threading
import time
import winreg
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

PORTA = 8794
NOME_CFG = "gamestate_integration_doku.cfg"
BOMBA = 40.0                                             # secondi della C4
CFG = '''"DOKU"
{
  "uri"        "http://127.0.0.1:%d/cs2"
  "timeout"    "1.1"
  "buffer"     "0.05"
  "throttle"   "0.1"
  "heartbeat"  "10.0"
  "auth"       { "token" "%s" }
  "data"
  {
    "provider"            "1"
    "map"                 "1"
    "round"               "1"
    "player_id"           "1"
    "player_state"        "1"
    "player_weapons"      "1"
    "player_match_stats"  "1"
  }
}
'''
ROSSO, BIANCO, ORO = [255, 10, 30], [255, 255, 255], [255, 190, 40]
SQUADRA = {"CT": ([20, 70, 255], [0, 200, 255]), "T": ([255, 100, 0], [255, 180, 30]), "": ([122, 0, 255], ROSSO)}
FERMO = {"squadra": "CT", "fase": "live", "vita": 100, "io": True, "bomba": None, "fuoco": 0.0, "flash": 0.0, "vince": "", "film": "ct", "ev": []}


# ---------- disegno ----------
def fotogramma(pos, t, s, morbido=False):
    """Colori 0..255 per ogni LED. s: vedi FERMO; ev = [(secondi passati, tipo, numero)].
    morbido = lampi attenuati. Nessun effetto lampeggia più di 3 volte al secondo."""
    n, due = len(pos), 2 * math.pi
    lampo = 0.4 if morbido else 1.0
    d = np.abs(pos - 0.5) * 2                            # 0 al centro, 1 ai lati
    a, b = (np.array(c, float) for c in SQUADRA.get(s["squadra"], SQUADRA[""]))
    onda = (0.5 + 0.5 * np.sin(due * (pos * 1.2 - t * 0.35)))[:, None]
    col = a * (1 - onda) + b * onda

    def sopra(c, quanto):
        nonlocal col
        q = np.clip(np.broadcast_to(quanto, (n,)), 0, 1)[:, None]
        col = col * (1 - q) + np.asarray(c, float) * q

    # la base: cosa sta succedendo. "film" è l'animazione che c'è sul dissipatore: stessi colori anche qui
    if s["film"] in ("vinto", "ace", "perso"):
        c1, c2 = ([255, 130, 0.], [255, 205, 70.]) if s["film"] != "perso" else ([130, 0, 16.], [30, 0, 5.])
        u = (0.5 + 0.5 * np.sin(due * (pos * 1.5 - t * (0.3 if s["film"] == "perso" else 0.7))))[:, None]
        col = np.array(c1) * (1 - u) + np.array(c2) * u
    elif s["fase"] == "warmup":
        u = (0.5 + 0.5 * np.sin(due * (pos - t * 0.12)))[:, None]
        col = np.array([122, 0, 255.]) * (1 - u) + np.array(ROSSO, float) * u
    elif s["fase"] == "gameover":
        corre = 0.5 + 0.5 * np.sin(due * (pos * 3 - t))
        col = np.array(SQUADRA.get(s["vince"], SQUADRA[""])[0], float) * (0.35 + 0.65 * corre[:, None])
    elif s["bomba"] is not None:
        g = min(1.0, max(0.0, s["bomba"] / BOMBA))
        # la fase è l'integrale della frequenza (da 1 a 3 battiti al secondo): accelera senza salti
        v = s.get("svelta", 1)                           # nell'anteprima i 40 secondi passano prima, i battiti no
        ph = (s["bomba"] / v + 2 * BOMBA / v * g ** 3 / 3) % 1.0
        batte = math.exp(-ph * 5)
        col = np.array(ROSSO, float) * (0.22 + 0.78 * batte * (1 - 0.35 * d[:, None] * (1 - g)))
    elif not s["io"] or s["vita"] <= 0:
        col = np.tile([36, 40, 62.], (n, 1))
    elif s["fase"] == "freezetime":
        col = col * (0.55 + 0.35 * math.sin(t * due / 1.6))
        sopra(BIANCO, 0.7 * np.exp(-((pos - t % 1.0) / 0.05) ** 2))
    else:
        col = col * (0.4 + 0.6 * max(0.0, min(1.0, s["vita"] / 100)))
    if s["film"] in ("ct", "t") and 0 < s["vita"] <= 30:
        sopra(ROSSO, 0.5 + 0.35 * math.sin(t * 5))

    # gli eventi, sopra alla base
    for e, tipo, k in s["ev"]:
        if tipo in ("kill", "testa") and e < 0.75:       # onda dal centro: fronte bianco, coda rossa (oro da 3 in su)
            f = e / 0.45
            sopra(ORO if k >= 3 else ROSSO, np.where(d < f, np.exp(-(f - d) / 0.45), 0) * (1 - e / 0.75))
            sopra(BIANCO, np.exp(-((d - f) / (0.2 if tipo == "testa" else 0.09)) ** 2) * (1 - e / 0.75) * (1 if tipo == "testa" else 0.8))
        elif tipo == "ace" and e < 2.6:                  # cinque onde, una per nemico, poi tutto oro
            for j in range(5):
                f = (e - j * 0.34) / 0.4
                if 0 <= f < 1.4:
                    sopra(BIANCO if j == 4 else ORO, np.exp(-((d - f) / 0.16) ** 2) * (1.4 - f) / 1.4)
            if e > 1.6:
                sopra(ORO, 1 - (e - 1.6))
        elif tipo == "coltello" and e < 0.9:             # due tagli in diagonale, uno per verso
            p, f = (pos, e / 0.4) if e < 0.45 else (1 - pos, (e - 0.45) / 0.4)
            sopra(ROSSO, np.where(p < f, np.exp(-(f - p) / 0.25), 0) * (1 - e / 0.95))
            sopra(BIANCO, np.exp(-((p - f) / 0.05) ** 2))
        elif tipo == "cecchino" and e < 0.8:             # la riga del proiettile
            f = e / 0.4
            sopra(BIANCO, np.where(pos < f, np.exp(-(f - pos) / 0.3), np.exp(-((pos - f) / 0.02) ** 2)) * (1 - e / 0.8))
        elif tipo == "morte" and e < 2.5:                # rosso che cola via dai lati e si spegne
            f = e / 2.5
            sopra(np.array(ROSSO) * (1 - f) ** 1.5, np.clip((1.1 - f - d) / 0.25, 0, 1))
        elif tipo == "round" and e < 3 and s["film"] not in ("vinto", "perso"):      # non so di che squadra sono: il colore di chi ha vinto
            u = 0.5 + 0.5 * np.sin(due * (pos * 1.5 - e * 1.2))
            sopra(SQUADRA.get(k, SQUADRA[""])[0], (0.5 + 0.5 * u) * (1 - (e / 3) ** 2))
        elif tipo == "via" and e < 0.9:                  # dai lati verso il centro
            sopra(BIANCO, np.exp(-((d - (1 - e / 0.5)) / 0.15) ** 2) * (1 - e / 0.9))
        elif tipo == "disinnescata" and e < 2.5:
            sopra([0, 140, 255], (0.4 + 0.6 * np.clip(1 - np.abs(pos - e * 1.2 + 0.1) / 0.25, 0, 1)) * (1 - e / 2.5))
        elif tipo == "esplosa" and e < 3.5:              # lampo, poi fuoco che si spegne dai lati
            u = 0.75 + 0.25 * np.sin(pos * 31 + e * 9) * np.sin(pos * 13 - e * 7)
            sopra([255, 90, 10], np.clip((1.25 - e / 3.5 - d * 0.6) / 0.4, 0, 1) * u * (1 - e / 3.5) ** 0.6)
            sopra(BIANCO, lampo * math.exp(-e / 0.22))
    if s["fuoco"] > 0:
        u = 0.65 + 0.35 * np.sin(pos * 37 + t * 9) * np.sin(pos * 11 - t * 7)
        sopra([255, 80, 5], u * s["fuoco"])
    if s["flash"] > 0:
        sopra(BIANCO, s["flash"] * lampo)
    return np.clip(col, 0, 255)


def _ev(tipo, k=0, **altro):
    return lambda e: {**FERMO, "ev": [(e, tipo, k)], **altro}


# id: (nome, spiegazione, secondi, situazione dopo e secondi). Servono per le anteprime e per provarli sulle luci.
EFFETTI = {
    "compra": ("Fase d'acquisto", "Il colore della squadra respira", 3.2, lambda e: {**FERMO, "fase": "freezetime"}),
    "via": ("Inizio round", "Luce dai lati al centro", 1.6, _ev("via")),
    "kill": ("Uccisione", "Onda rossa dal centro", 1.4, _ev("kill", 1)),
    "testa": ("Colpo alla testa", "Onda con fronte bianco", 1.4, _ev("testa", 1)),
    "coltello": ("Coltello", "Due tagli, uno per verso", 1.6, _ev("coltello", 1)),
    "cecchino": ("Fucile da cecchino", "La riga del proiettile", 1.4, _ev("cecchino", 1)),
    "ace": ("Ace", "Cinque onde, poi tutto oro", 3.2, _ev("ace", 5)),
    "flash": ("Accecato", "Bianco finché dura la flash", 2.4, lambda e: {**FERMO, "flash": max(0.0, min(1.0, 1.9 - e))}),
    "fuoco": ("Molotov", "Fiamme mentre bruci", 2.6, lambda e: {**FERMO, "fuoco": min(1.0, max(0.0, 2.4 - e) * 3), "vita": 60}),
    "vita": ("Poca vita", "Respiro rosso sotto i 30", 3.8, lambda e: {**FERMO, "vita": 20}),
    "bomba": ("Bomba piazzata", "Battito sempre più veloce", 5.0, lambda e: {**FERMO, "bomba": e * 8, "svelta": 8}),
    "disinnescata": ("Bomba disinnescata", "Spazzata azzurra", 2.8, _ev("disinnescata")),
    "esplosa": ("Bomba esplosa", "Lampo e fuoco", 3.8, _ev("esplosa")),
    "morte": ("Morte", "Il rosso si spegne", 3.0, _ev("morte", vita=0)),
    "round": ("Fine round", "Oro se vinci, rosso scuro se perdi", 4.0, lambda e: {**FERMO, "film": "vinto" if e < 2 else "perso"}),
}


def anteprime(led=32, fps=15):
    """Gli effetti già disegnati, per la finestra: così le formule stanno in un posto solo."""
    pos, out = np.linspace(0, 1, led), []
    for id, (nome, testo, secondi, f) in EFFETTI.items():
        q = b"".join(fotogramma(pos, i / fps, f(i / fps)).astype(np.uint8).tobytes() for i in range(int(secondi * fps)))
        out.append({"id": id, "nome": nome, "testo": testo, "led": led, "fps": fps, "dati": base64.b64encode(q).decode()})
    return out


# ---------- collegamento col gioco ----------
def cartella_cfg():
    """La cartella cfg di CS2, cercata in tutte le librerie di Steam. None = CS2 non c'è."""
    basi = []
    for radice, chiave, nome in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                                 (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(radice, chiave) as k:
                basi.append(Path(winreg.QueryValueEx(k, nome)[0]))
        except OSError:
            pass
    for b in list(basi):
        try:
            testo = (b / "steamapps" / "libraryfolders.vdf").read_text("utf-8", errors="replace")
            basi += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', testo)]
        except OSError:
            pass
    for b in basi:
        c = b / "steamapps" / "common" / "Counter-Strike Global Offensive" / "game" / "csgo" / "cfg"
        if c.is_dir():
            return c
    return None


class Cs2:
    def __init__(self, token):
        self.token, self.lock = token, threading.RLock()
        self.cartella, self.errore = cartella_cfg(), ""
        self.demo, self.finta, self.passo = None, None, ""     # demo = (id, inizio): un effetto provato dalla finestra
        self.azzera()
        self._server()
        try:                                             # collegato da una versione vecchia: il file di DOKU va rifatto
            f = self.cartella and self.cartella / NOME_CFG
            if f and f.is_file() and f.read_text("utf-8") != self._testo():
                f.write_text(self._testo(), "utf-8")
        except (OSError, ValueError):
            pass

    def azzera(self):
        self.d, self.at, self.ev, self.bomba_da, self.mie = {}, 0.0, [], None, {}

    def _server(self):
        cs = self

        class Riceve(BaseHTTPRequestHandler):
            timeout = 5

            def do_POST(self):
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    dati = json.loads(self.rfile.read(n)) if 0 < n < 200_000 else None
                    if isinstance(dati, dict) and (dati.get("auth") or {}).get("token") == cs.token and not cs.finta:
                        cs.aggiorna(dati)
                except Exception:                        # un messaggio rotto non deve fermare niente
                    pass
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_):
                pass
        try:
            s = ThreadingHTTPServer(("127.0.0.1", PORTA), Riceve)
            s.daemon_threads = True
            threading.Thread(target=s.serve_forever, daemon=True).start()
        except OSError:
            self.errore = "Un altro programma occupa il canale che serve a CS2. Riavvia il PC e riapri DOKU."

    # ---------- file di configurazione ----------
    def _testo(self):
        return CFG % (PORTA, self.token)

    def collegato(self):
        try:
            return self.cartella is not None and (self.cartella / NOME_CFG).read_text("utf-8") == self._testo()
        except OSError:
            return False

    def collega(self):
        self.cartella = cartella_cfg()
        if self.cartella is None:
            return False
        try:
            (self.cartella / NOME_CFG).write_text(self._testo(), "utf-8")
        except OSError:
            self.errore = "Windows non mi lascia scrivere nella cartella di CS2. Chiudi il gioco e riprova."
            return False
        self.errore = ""
        return True

    def scollega(self):
        if self.cartella:
            (self.cartella / NOME_CFG).unlink(missing_ok=True)       # solo il file di DOKU

    # ---------- dati dal gioco ----------
    @staticmethod
    def _arma(pl):
        w = next((x for x in (pl.get("weapons") or {}).values() if x.get("state") == "active"), {})
        return (w.get("name") or "").replace("weapon_", "")

    def aggiorna(self, d):
        with self.lock:
            prima, self.d, self.at = self.d, d, time.monotonic()
            g = d.get("player") or {}
            if g.get("team") and g.get("steamid") == (d.get("provider") or {}).get("steamid"):
                self.mie = {**(g.get("match_stats") or {}), "team": g["team"]}      # restano anche mentre guardo un compagno
            if not prima or not (d.get("map") or {}).get("name"):
                self.bomba_da = None if (d.get("round") or {}).get("bomb") != "planted" else self.at
                return
            ora, io = self.at, (d.get("provider") or {}).get("steamid")
            pl, ppl = d.get("player") or {}, prima.get("player") or {}
            st, pst = pl.get("state") or {}, ppl.get("state") or {}
            r, pr = d.get("round") or {}, prima.get("round") or {}
            nuovi = []
            if pl.get("steamid") == io == ppl.get("steamid"):        # non mentre guardo un compagno
                k, pk = st.get("round_kills", 0), pst.get("round_kills", 0)
                if k > pk:
                    arma = self._arma(pl) or self._arma(ppl)
                    nuovi.append(("ace" if k == 5 else "coltello" if "knife" in arma or "bayonet" in arma
                                  else "cecchino" if arma in ("awp", "ssg08", "scar20", "g3sg1")
                                  else "testa" if st.get("round_killhs", 0) > pst.get("round_killhs", 0) else "kill", k))
                if pst.get("health", 0) > 0 and st.get("health", 100) == 0:
                    nuovi.append(("morte", 0))
            b, pb = r.get("bomb"), pr.get("bomb")
            if b != pb:
                self.bomba_da = ora if b == "planted" else None
                if b in ("defused", "exploded"):
                    nuovi.append(("disinnescata" if b == "defused" else "esplosa", 0))
            if r.get("phase") == "over" and r.get("win_team") and pr.get("phase") != "over" and b not in ("defused", "exploded"):
                nuovi.append(("round", r["win_team"]))
            if pr.get("phase") == "freezetime" and r.get("phase") == "live":
                nuovi.append(("via", 0))
            self.ev = [x for x in self.ev if ora - x[0] < 6] + [(ora, *x) for x in nuovi]

    def in_partita(self):
        """Dal menu il gioco manda solo il giocatore, senza la mappa."""
        return bool((self.d.get("map") or {}).get("name")) and time.monotonic() - self.at < 30

    def situazione(self):
        with self.lock:
            d, ora = self.d, time.monotonic()
            m, r, pl = d.get("map") or {}, d.get("round") or {}, d.get("player") or {}
            st, fase = pl.get("state") or {}, m.get("phase")
            ct, t = (m.get("team_ct") or {}).get("score", 0), (m.get("team_t") or {}).get("score", 0)
            bomba, io = ora - self.bomba_da if self.bomba_da is not None else None, self.mie.get("team", "")
            chi = ("CT" if ct > t else "T" if t > ct else "") if fase == "gameover" else r.get("win_team") if r.get("phase") == "over" else None
            vivo = (d.get("provider") or {}).get("steamid") == pl.get("steamid") and st.get("health", 100) > 0
            film = ("bomba" if bomba is not None else "ace" if any(ora - a < 6 and b == "ace" for a, b, _ in self.ev)
                    else ("vinto" if chi == io else "perso") if chi and io else "morto" if not vivo else "t" if io == "T" else "ct")
            return {"film": film, "squadra": pl.get("team") or "", "fase": fase if fase in ("warmup", "gameover") else r.get("phase") or "live",
                    "vita": st.get("health", 100), "io": (d.get("provider") or {}).get("steamid") == pl.get("steamid"),
                    "bomba": bomba,
                    "fuoco": min(1.0, st.get("burning", 0) / 255), "flash": min(1.0, st.get("flashed", 0) / 255),
                    "vince": "CT" if ct > t else "T" if t > ct else "", "ev": [(ora - a, b, c) for a, b, c in self.ev]}

    def per_schermo(self):
        """Per lo schermo del dissipatore: (animazione, sei scritte, colore, sei caselle), o None fuori dalla partita.
        Le scritte sono la riserva; una casella è (etichetta, barra da 0 a 100 o -1, "RRGGBBvalore", ...): tre a sinistra, tre a destra."""
        if not (self.finta or self.in_partita()):
            return None
        with self.lock:
            s, m, pl, k = self.situazione(), self.d.get("map") or {}, self.d.get("player") or {}, self.mie
            st, r = pl.get("state") or {}, self.d.get("round") or {}
            arma = next((w for w in (pl.get("weapons") or {}).values() if w.get("state") in ("active", "reloading")), {})
            nome = re.sub(r"^(de|cs|ar)_", "", str(m.get("name") or "").rsplit("/", 1)[-1]).replace("_", " ").upper()[:14]
            ct, t = ((m.get(x) or {}).get("score", 0) for x in ("team_ct", "team_t"))
            vivo, film = s["io"] and s["vita"] > 0, s["film"]
            resta = max(0, math.ceil(BOMBA - s["bomba"])) if s["bomba"] is not None else None
            fase = (f"BOMBA {resta}" if resta is not None else "ACE!" if film == "ace" else "PARTITA FINITA" if s["fase"] == "gameover" else "RISCALDAMENTO" if s["fase"] == "warmup"
                    else {"vinto": "ROUND VINTO", "perso": "ROUND PERSO"}.get(film) or (nome or "ACQUISTI" if s["fase"] == "freezetime" else "IN GIOCO"))
            B, G, vita, arm = "FFFFFF", "9AA4B2", st.get("health", 100), st.get("armor", 0)
            colpi = (arma["ammo_clip"], arma.get("ammo_reserve", 0)) if vivo and "ammo_clip" in arma else None
            caselle = [("VITA", vita, f"{'FF4655' if vita <= 30 else B}{vita}") if vivo else ("STATO", -1, "FF4655ELIMINATO"),
                       ("ARMATURA", arm, f"{B}{arm}") if vivo else (),
                       ("COLPI", -1, f"{'FF4655' if not colpi[0] else B}{colpi[0]}", f"{G}/{colpi[1]}") if colpi else (),
                       ("PUNTEGGIO", -1, f"6FB4FF{ct}", f"{G}:", f"FFA040{t}"), ("K / D", -1, f"{B}{k.get('kills', 0)}", f"{G}/{k.get('deaths', 0)}"),
                       ("BOMBA", -1, f"FFD25A{resta}") if resta is not None else ("ROUND", -1, "FFD25AACE!") if film == "ace" else ("PARTITA", -1, "FFFFFFFINITA") if s["fase"] == "gameover"
                       else ("ROUND", -1, "FFD25AVINTO") if film == "vinto" else ("ROUND", -1, "FF4655PERSO") if film == "perso" else ("MAPPA", -1, f"{B}{nome or 'CS2'}")]
            scritte = [f"VITA\n{vita}" if vivo else "ELIMINATO", f"ARMATURA\n{arm}" if vivo else "",
                       f"COLPI\n{colpi[0]}/{colpi[1]}" if colpi else "",
                       f"K / D\n{k.get('kills', 0)}/{k.get('deaths', 0)}", f"CT : T\n{ct} : {t}", fase.replace("BOMBA ", "BOMBA\n")]
            colore = "#ffd25a" if film in ("ace", "vinto", "bomba") else "#ff5a66" if film == "perso" or vivo and s["vita"] <= 30 else "#ffffff"
            return film, scritte, colore, caselle

    def comanda(self, attivo):
        """Le luci devono seguire CS2 in questo momento?"""
        demo = self.demo
        if demo and time.monotonic() - demo[1] > EFFETTI[demo[0]][2]:
            self.demo = demo = None
        return bool(demo or self.finta or (attivo and self.in_partita()))

    def colori(self, pos, morbido):
        demo, ora = self.demo, time.monotonic()
        if demo:
            e = ora - demo[1]
            return fotogramma(pos, e, EFFETTI[demo[0]][3](e), morbido)
        return fotogramma(pos, ora, self.situazione(), morbido)

    def prova(self, id):
        if id in EFFETTI:
            self.demo = (id, time.monotonic())

    def titoli(self):
        """(titolo, riga sotto) per la finestra."""
        if self.demo:
            return EFFETTI[self.demo[0]][0], EFFETTI[self.demo[0]][1] + ". È una prova."
        d = self.d
        m, st = d.get("map") or {}, (d.get("player") or {}).get("state") or {}
        nome = re.sub(r"^(de|cs|ar)_", "", m.get("name", "")).replace("_", " ").title() or "CS2"
        s = self.situazione()
        riga = f"CT {(m.get('team_ct') or {}).get('score', 0)} a {(m.get('team_t') or {}).get('score', 0)} T"
        if s["fase"] == "warmup":
            riga = "Riscaldamento"
        elif s["fase"] == "gameover":
            riga += ". Partita finita"
        elif s["bomba"] is not None:
            riga += f". Bomba: {max(0, math.ceil(BOMBA - s['bomba']))} secondi"
        elif s["io"]:
            riga += f". Vita {st.get('health', 100)}"
        return nome, f"{riga}. Partita finta: {self.passo}" if self.finta else riga

    # ---------- partita finta ----------
    def finta_avvia(self):
        if not self.finta:
            self.demo = None
            self.azzera()
            self.finta = threading.Event()
            threading.Thread(target=self._recita, args=(self.finta,), daemon=True).start()

    def finta_ferma(self):
        if self.finta:
            self.finta.set()

    def _recita(self, stop):
        """Manda gli stessi dati che manderebbe il gioco, in una partita accelerata di circa 50 secondi."""
        S = {"fase": "freezetime", "k": 0, "hs": 0, "vita": 100, "fuoco": 0, "flash": 0, "arma": "ak47", "bomba": None, "vince": None, "ct": 9, "t": 7, "tot": 14, "morti": 9, "soldi": 4200}

        def passo(testo, secondi, **cambia):
            S["tot"] += max(0, cambia.get("k", S["k"]) - S["k"])
            S["morti"] += cambia.get("vita") == 0
            S.update(cambia)
            self.passo = testo
            r = {"phase": S["fase"]}
            if S["bomba"]:
                r["bomb"] = S["bomba"]
            if S["vince"]:
                r["win_team"] = S["vince"]
            self.aggiorna({"provider": {"steamid": "1"}, "round": r,
                           "map": {"name": "de_mirage", "phase": "live", "team_ct": {"score": S["ct"]}, "team_t": {"score": S["t"]}},
                           "player": {"steamid": "1", "team": "CT", "weapons": {"w": {"name": "weapon_" + S["arma"], "state": "active", **({} if "knife" in S["arma"] else {"ammo_clip": 30 - 4 * S["k"], "ammo_reserve": 90})}},
                                      "match_stats": {"kills": S["tot"], "deaths": S["morti"], "assists": 3},
                                      "state": {"health": S["vita"], "armor": min(100, S["vita"]), "money": S["soldi"], "burning": S["fuoco"], "flashed": S["flash"],
                                                "round_kills": S["k"], "round_killhs": S["hs"]}}})
            return stop.wait(secondi)
        copione = [
            ("fase d'acquisto", 4, {}), ("inizio round", 2.5, {"fase": "live"}),
            ("uccisione", 1.8, {"k": 1}), ("colpo alla testa", 1.8, {"k": 2, "hs": 1}),
            ("accecato", 0.9, {"flash": 255}), ("accecato", 0.5, {"flash": 120}), ("round in corso", 1.5, {"flash": 0}),
            ("bomba piazzata", 7, {"bomba": "planted"}), ("bomba disinnescata", 3, {"bomba": "defused", "fase": "over", "vince": "CT", "ct": 10}),
            ("nuovo round", 2.5, {"bomba": None, "vince": None, "fase": "freezetime", "k": 0, "hs": 0}), ("inizio round", 1.5, {"fase": "live"}),
            ("fucile da cecchino", 1.8, {"k": 1, "arma": "awp"}), ("coltello", 1.8, {"k": 2, "arma": "knife_karambit"}),
            ("molotov", 2, {"fuoco": 255, "vita": 45, "arma": "ak47"}), ("poca vita", 3, {"fuoco": 0, "vita": 18}),
            ("morte", 3, {"vita": 0}), ("round perso", 3, {"fase": "over", "vince": "T", "t": 8}),
            ("ultimo round", 2, {"vita": 100, "vince": None, "fase": "live", "k": 0, "hs": 0}),
            *[(f"{i} uccisioni" if i > 1 else "1 uccisione", 0.8, {"k": i, "hs": i}) for i in range(1, 5)],
            ("ace", 3, {"k": 5, "hs": 5}), ("round vinto", 3, {"fase": "over", "vince": "CT", "ct": 11})]
        for testo, secondi, cambia in copione:
            if passo(testo, secondi, **cambia):
                break
        with self.lock:
            self.azzera()
            self.finta, self.passo = None, ""

    def stato(self, attivo):
        return {"trovato": self.cartella is not None, "collegato": self.collegato(), "errore": self.errore,
                "riceve": bool(self.d) and not self.finta and time.monotonic() - self.at < 30, "in_partita": self.in_partita() and not self.finta,
                "comanda": self.comanda(attivo), "finta": bool(self.finta)}
