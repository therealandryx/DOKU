"""Aggiornamenti automatici (solo nel pacchetto): scarica l'ultima versione pubblicata su GitHub e la installa.

Giro completo: DOKU aperto scarica lo zip in %LOCALAPPDATA%\\DOKU\\aggiornamento, lo controlla e prova che la versione nuova
parta (DOKU.exe --prova). Quando l'utente chiude DOKU, o preme "Aggiorna ora", parte il DOKU.exe nuovo con --installa:
aspetta che il vecchio sia chiuso e si copia al suo posto. Se qualcosa va storto rimette la versione di prima."""
import ctypes
import filecmp
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from ctypes import wintypes as w
from pathlib import Path

ULTIMA = "https://api.github.com/repos/therealandryx/DOKU/releases/latest"
FILE = "DOKU.zip"
OGNI = 1800                  # mezz'ora: GitHub accetta 60 richieste all'ora per indirizzo
NASCOSTO = 0x08000000


def _leggi(cartella):
    try:
        return int((cartella / "versione.txt").read_text("utf-8"))
    except (OSError, ValueError):
        return 0


def _apri(url, attesa=20):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "DOKU"}), timeout=attesa)


class Aggiorna:
    def __init__(self, app, dati, attivo):
        """app = cartella di DOKU, dati = cartella delle impostazioni, attivo() = l'utente li vuole?"""
        self.app, self.posto, self.attivo = Path(app), Path(dati) / "aggiornamento", attivo
        self.versione, self.pronta, self.scarica = _leggi(self.app), 0, False
        self.lock = threading.Lock()

    def avvia(self):
        threading.Thread(target=self._giro, daemon=True).start()

    def _giro(self):
        time.sleep(8)                                    # prima le luci
        while True:
            if self.attivo():
                try:
                    self.controlla()
                except Exception:                        # niente rete, GitHub giù, disco pieno: riprovo più tardi
                    pass
            time.sleep(OGNI)

    def controlla(self):
        with self.lock:
            try:
                self._controlla()
            finally:
                self.scarica = False

    def cerca(self):
        """Il tasto "Cerca aggiornamenti": funziona anche con quelli automatici spenti. Restituisce l'errore per l'utente, o niente."""
        try:
            self.controlla()
        except urllib.error.HTTPError as e:
            return "Hai cercato troppe volte: riprova tra un'ora." if e.code in (403, 429) else "Il sito degli aggiornamenti non risponde: riprova più tardi."
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            return "Non riesco a collegarmi: controlla internet e riprova."
        except Exception:
            return "C'è un aggiornamento ma non sono riuscito a prepararlo: riprova tra poco."

    def _controlla(self):
        gia = _leggi(self.posto / "DOKU") if (self.posto / "pronto").exists() else 0
        if gia <= self.versione:
            shutil.rmtree(self.posto, ignore_errors=True)
            gia = 0
        self.pronta = gia
        with _apri(ULTIMA) as r:
            d = json.load(r)
        n = int(d["tag_name"].lstrip("v"))
        if n <= max(self.versione, gia):
            return
        a = next(x for x in d["assets"] if x["name"] == FILE)
        self.pronta, self.scarica = 0, True
        shutil.rmtree(self.posto, ignore_errors=True)
        self.posto.mkdir(parents=True)
        zip_, h = self.posto / FILE, hashlib.sha256()
        with _apri(a["browser_download_url"], 60) as r, zip_.open("wb") as f:
            while b := r.read(1 << 18):
                f.write(b)
                h.update(b)
        if a.get("digest") != "sha256:" + h.hexdigest():
            raise ValueError("lo zip scaricato è rovinato")
        with zipfile.ZipFile(zip_) as z:
            z.extractall(self.posto)
        zip_.unlink()
        nuova = self.posto / "DOKU"
        if _leggi(nuova) != n:
            raise ValueError("versione sbagliata")
        if subprocess.run([str(nuova / "DOKU.exe"), "--prova"], timeout=90, creationflags=NASCOSTO).returncode:
            raise ValueError("la versione nuova qui non parte")
        (self.posto / "pronto").touch()
        self.pronta = n

    def cambi(self):
        """Le novità della versione pronta che questa non ha ancora: [{"titolo", "voci"}]."""
        try:
            n, v = (json.loads((x / "_internal" / "novita.json").read_text("utf-8")) for x in (self.posto / "DOKU", self.app))
            return n[:max(0, len(n) - len(v))]
        except (OSError, ValueError):
            return []

    def installa(self, riapri):
        """Da chiamare quando DOKU ha finito di chiudersi: il resto lo fa la versione nuova."""
        if self.pronta:
            subprocess.Popen([str(self.posto / "DOKU" / "DOKU.exe"), "--installa", str(self.app), str(os.getpid()), "1" if riapri else "0"],
                             cwd=self.posto, creationflags=NASCOSTO, close_fds=True)


# ---------- dentro la versione nuova ----------
def _uguali(a, b):
    if a.is_file() or b.is_file():
        return a.is_file() and b.is_file() and filecmp.cmp(a, b, False)
    if not b.is_dir():
        return False
    fa, fb = ({p.relative_to(x) for p in x.rglob("*") if p.is_file()} for x in (a, b))
    return fa == fb and all(filecmp.cmp(a / f, b / f, False) for f in fa)


def _via(p):
    shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)


def _rinomina(a, b):
    for i in range(20):                                  # l'antivirus può tenere un file aperto per un attimo
        try:
            return a.rename(b)
        except OSError:
            if i == 19:
                raise
            time.sleep(0.5)


def sostituisci(nuova, app):
    """Copia prima tutto accanto (".nuovo"), poi scambia i nomi: DOKU resta a metà solo per un istante."""
    voci = [v.name for v in nuova.iterdir() if not _uguali(v, app / v.name)]
    fatti = []
    try:
        for n in voci:
            _via(app / f"{n}.nuovo")
            _via(app / f"{n}.vecchio")
            (shutil.copytree if (nuova / n).is_dir() else shutil.copy2)(nuova / n, app / f"{n}.nuovo")
        for n in voci:
            if (app / n).exists():
                _rinomina(app / n, app / f"{n}.vecchio")
            fatti.append(n)
            _rinomina(app / f"{n}.nuovo", app / n)
    except OSError:
        for n in fatti:                                  # torno alla versione di prima
            _via(app / n)
            if (app / f"{n}.vecchio").exists():
                _rinomina(app / f"{n}.vecchio", app / n)
        for n in voci:
            _via(app / f"{n}.nuovo")
        return False
    for n in voci:
        _via(app / f"{n}.vecchio")
    return True


def installa(app, pid, riapri):
    k = ctypes.windll.kernel32
    k.OpenProcess.restype, k.CreateMutexW.restype = w.HANDLE, w.HANDLE
    k.WaitForSingleObject.argtypes, k.CloseHandle.argtypes = [w.HANDLE, w.DWORD], [w.HANDLE]
    h = k.OpenProcess(0x100000, False, int(pid))         # SYNCHRONIZE
    if h:
        chiuso = k.WaitForSingleObject(h, 30000) == 0
        k.CloseHandle(h)
        if not chiuso:
            return
    m = k.CreateMutexW(None, False, "DOKU-luci")         # finché copio, DOKU non si può aprire
    if k.GetLastError() == 183:
        return                                           # l'hanno già riaperto: sarà per la prossima chiusura
    app = Path(app)
    if (app / "DOKU.exe").is_file():
        sostituisci(Path(sys.executable).parent, app)
    k.CloseHandle(m)
    if riapri == "1":
        subprocess.Popen([str(app / "DOKU.exe")], cwd=app, close_fds=True)
