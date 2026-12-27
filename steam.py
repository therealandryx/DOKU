"""Steam con i colori e le animazioni di DOKU. Serve Millennium (steambrew.app), che carica i temi in Steam e che l'utente installa da sé.

DOKU copia un tema (tema_steam/) nella cartella di Millennium e ci scrive accanto doku.json: solo effetto, colori e velocità, niente altro.
Nessuna porta aperta e nessun file di Steam toccato. Il tema rilegge doku.json una volta al secondo e disegna le animazioni da solo,
con la stessa funzione dell'interfaccia: la prende da ui/index.html, tra "const uno" e la sua fine. Mentre si gioca si ferma."""
import json
import os
import shutil
import threading
import time
import winreg
from pathlib import Path

NOME, PREDEFINITO = "DOKU", "__default__"
COLORI = {"fissa": 1, "supercar": 2, "scontro": 2, "fuoco": 1, "arcobaleno": 0, "wave": 0}      # quanti ne usa l'effetto (gli altri fino a 5)
FERMI = ("fissa", "sfumatura")


def pulisci(d):
    d = d if isinstance(d, dict) else {}
    return {"attivo": d.get("attivo") is True, "prima": d["prima"][:120] if isinstance(d.get("prima"), str) else ""}


def _registro(chiave, nome):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Valve\\Steam" + chiave) as k:
            return winreg.QueryValueEx(k, nome)[0]
    except OSError:
        return None


def cartella():
    """La cartella di Steam, o None."""
    p = _registro("", "SteamPath")
    return Path(p) if p and Path(p).is_dir() else None


def acceso():
    return bool(_registro("\\ActiveProcess", "pid"))


def in_gioco():
    return bool(_registro("", "RunningAppID"))


def apri(indirizzo):
    os.startfile(indirizzo)


def dati(scena, musica, inizio, luci, gioco):
    """Quello che finisce in Steam. luci spente o gioco aperto: i colori restano, il movimento si ferma."""
    if musica["attiva"]:                                 # il ritmo non ci arriva (un colore al secondo): i colori della Musica scorrono piano
        scena = {"effetto": "onda", "colori": musica["colori"], "velocita": 1.0, "forza": 1.0}
    e, col = scena["effetto"], scena["colori"]
    n = COLORI.get(e, 5)
    col = [[int(v) for v in c[:3]] for c in col[:n or 1]] or [[255, 0, 0]]
    tav = scena["livelli"] if e == "mio" else col
    if len(col) == 1 and e in ("onda", "respiro", "sfumatura"):      # come pulita() in ui/index.html
        tav = [col[0], [int(v * 0.35) for v in col[0]]]
    return {"colori": col, "arcobaleno": n == 0, "effetto": e, "tavolozza": tav, "velocita": scena["velocita"],
            "forza": round(max(0.25, min(1.0, scena["forza"])), 2), "inizio": round(inizio, 2), "muove": bool(luci and not gioco and e not in FERMI)}


class Steam:
    def __init__(self, qui, imp, leggi, salva):
        """leggi() restituisce gli argomenti di dati() tranne il gioco, che si vede da qui."""
        self.qui, self.imp, self.leggi, self.salva = qui, imp, leggi, salva
        self.vivo, self.scritto, self.lock = True, None, threading.Lock()
        self.errore = ""
        if imp["attivo"]:
            self._prepara()                              # dopo un aggiornamento di DOKU: il tema nuovo vale dalla prossima apertura di Steam
        threading.Thread(target=self._giro, daemon=True).start()

    def millennium(self):
        s = cartella()
        return s / "millennium" if s and (s / "millennium").is_dir() and any((s / f).exists() for f in ("millennium/lib", "wsock32.dll")) else None

    def stato(self):
        return {"attivo": self.imp["attivo"], "steam": bool(cartella()), "millennium": bool(self.millennium()), "errore": self.errore}

    def _tema(self):
        m = self.millennium()
        return m / "themes" / NOME if m else None

    def _js(self):
        pagina = (self.qui / "ui" / "index.html").read_text("utf-8")
        i = pagina.index("const uno = (() => {")
        effetti = pagina[i:pagina.index("\n})();", i) + 6]
        t = self.qui / "tema_steam"
        return (t / "doku.js").read_text("utf-8").replace("/*EFFETTI*/", effetti).replace("/*QUADRI*/", (t / "quadri.js").read_text("utf-8"))

    def _prepara(self):
        """Copia il tema. Restituisce se c'è riuscito."""
        t = self._tema()
        if not t:
            return False
        try:
            t.mkdir(parents=True, exist_ok=True)
            for nome, testo in (("skin.json", (self.qui / "tema_steam" / "skin.json").read_text("utf-8")), ("doku.js", self._js())):
                if not (t / nome).is_file() or (t / nome).read_text("utf-8") != testo:
                    (t / nome).write_text(testo, "utf-8")
            with self.lock:
                self.scritto = None
                self._scrivi(t)
            self.errore = ""
            return True
        except (OSError, ValueError):
            self.errore = "Non riesco a scrivere nella cartella di Steam."
            return False

    def _scrivi(self, t, luci=None):
        a = list(self.leggi())
        if luci is not None:
            a[3] = luci
        testo = json.dumps(dati(*a, in_gioco()))
        if testo != self.scritto:
            (t / "doku.json").write_text(testo, "utf-8")
            self.scritto = testo

    def _giro(self):
        while self.vivo:
            time.sleep(0.4)
            if self.imp["attivo"]:
                try:
                    t = self._tema()
                    if t and t.is_dir():
                        with self.lock:
                            if self.vivo and self.imp["attivo"]:
                                self._scrivi(t)
                except (OSError, KeyError, ValueError, TypeError):
                    pass                                 # Steam lo sta leggendo: si riprova

    def _tema_di_ora(self):
        try:
            return json.loads((self.millennium() / "config" / "config.json").read_text("utf-8"))["themes"]["activeTheme"]
        except (OSError, ValueError, KeyError, TypeError):
            return ""

    def usa(self, si):
        """Accende o spegne. Restituisce l'errore, o niente."""
        if si:
            if not self.millennium():
                return "Millennium non c'è ancora: installalo, apri Steam una volta e riprova."
            prima = self._tema_di_ora()
            if not self._prepara():
                return self.errore
            if prima != NOME:
                self.imp["prima"] = prima if isinstance(prima, str) and prima != PREDEFINITO else ""
            self.imp["attivo"] = True
            self.salva()
            apri(f"steam://millennium/settings/themes/enable/{NOME}")
            return None
        era, self.imp["attivo"] = self.imp["attivo"], False
        self.salva()
        t, prima = self._tema(), self.imp["prima"]
        if era and t:
            if acceso():
                torna = prima and "/" not in prima and "\\" not in prima and (t.parent / prima).is_dir()
                apri("steam://millennium/settings/themes/" + (f"enable/{prima}" if torna else "disable"))
                threading.Timer(4, self._togli, [t]).start()
            else:
                self._togli(t)
        return None

    def _togli(self, t):
        with self.lock:
            if not self.imp["attivo"] and t.name == NOME:      # riacceso nel frattempo: resta
                shutil.rmtree(t, ignore_errors=True)
                self.scritto = None

    def ferma(self):
        """DOKU si chiude: in Steam restano i colori, fermi."""
        with self.lock:
            self.vivo = False
            try:
                t = self._tema()
                if self.imp["attivo"] and t and t.is_dir():
                    self._scrivi(t, False)
            except (OSError, KeyError, ValueError, TypeError):
                pass
