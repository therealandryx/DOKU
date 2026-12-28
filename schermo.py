"""Lo schermo del dissipatore ASUS ROG RYUO IV: sfondo, scritte, luminosità, e la vista di quello che mostra adesso.
Dentro c'è un piccolo computer Android. I comandi passano da USB (HID); i file e la vista da adb, il componente ufficiale di Google.
Protocollo studiato su github.com/FoxPodZ/ryuo-iv-screen (qui non c'è codice di quel progetto).
Regole: su adb si scrivono solo i file doku_* in /sdcard/pcMedia. Mai i comandi upgrade, transport e transported (firmware).
Un messaggio USB senza riga iniziale completa o senza intestazioni blocca lo schermo: si creano solo con messaggio()."""
import atexit
import base64
import ctypes
import hashlib
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import uuid
import winreg
from pathlib import Path

import numpy as np

import giri
from effetti import tavolozza
import hid                                               # qui in cima: alla chiusura di Python si libera dopo il filo di Schermo (vedi atexit)

PRODOTTO, MARCHE = 0x1C76, (0x0B05, 0x1C75)              # la marca cambia con la versione del firmware, il prodotto no
PEZZO = 1024                                             # un messaggio più lungo viene buttato via senza dirlo
CARTELLA = "/sdcard/pcMedia/"
NEON = "scena"                                           # lo sfondo DOKU al neon, che prende i colori della scena
FABBRICA = [f"RYUO_IV_HW_Info_0{i}.mp4" for i in range(1, 6)]
SCRITTE = ("", "Date&Time", "CPU Usage", giri.CPU, "GPU Temperature", "GPU Load", "GPU Speed", "GPU Power", "Memory Utilization", *giri.VOCI)
BASE = {"attivo": False, "sfondo": NEON, "neon": True, "scritte": ["GPU Temperature", "CPU Usage", "Memory Utilization", "Date&Time", "", ""],
        "titoli": "#ff2036", "valori": "#ffffff", "luce": 85, "miei": [], "cs2": True, "fuso": "Europe/Rome", "pompa": -1, "ventole": -1, "profilo": 0, "curva": {"ventole": [30, 60, 80], "pompa": [50, 70, 90]}, "nomi": [""] * 7}
MIO = re.compile(r"doku_[0-9a-f]{8}\.(jpg|mp4)")
NEONI = re.compile(r"doku_neon[0-9a-f]{10}\.mp4")
POSTA = re.compile(r"doku_posta[0-9a-f]{8}\.mp4")           # i messaggi di Andrea: restano sul dissipatore solo mentre si vedono
FILM = re.compile(r"doku_cs2[a-z]+_[0-9a-f]{6}\.mp4")        # le animazioni di CS2, fatte da film_cs2.py
INFO = re.compile(r"doku_(info|vista)_[0-9a-f]{6}\.jar")     # i programmini che disegnano sullo schermo, in info/
TEMP = "/data/local/tmp/"
MASSIMO = 60_000_000                                     # byte per un file
QUANTI = 12


def _curva(c):
    """Le velocità scelte a mano, in %: processore fresco, caldo, molto caldo. Non scendono mai salendo di temperatura."""
    f = {}
    for k, base in BASE["curva"].items():
        v = c.get(k) if isinstance(c, dict) else None
        v = v if isinstance(v, list) and len(v) == 3 and all(type(x) is int for x in v) else base
        v = [max(20, min(100, x)) for x in v]
        f[k] = [v[0], max(v[:2]), max(v)]
    return f


def pulisci(s):
    """Impostazioni valide qualunque cosa arrivi."""
    s = {**BASE, "neon": False, **(s if isinstance(s, dict) else {})}
    if not s["neon"] and s["sfondo"] == FABBRICA[0]:     # chi non aveva mai scelto uno sfondo trova quello nuovo, una volta sola
        s["sfondo"] = NEON
    miei = [{"file": m["file"], "nome": str(m.get("nome") or "Il tuo sfondo")[:40], "pulito": bool(m.get("pulito"))} for m in (s["miei"] or [])
            if isinstance(m, dict) and MIO.fullmatch(str(m.get("file")))][:QUANTI]
    scritte = [x if x in SCRITTE else "" for x in (s["scritte"] if isinstance(s["scritte"], list) else BASE["scritte"])][:6]
    colore = lambda k: s[k].lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", str(s[k])) else BASE[k]
    return {"attivo": bool(s["attivo"]), "cs2": bool(s["cs2"]), "neon": True, "miei": miei, "scritte": scritte + [""] * (6 - len(scritte)),
            "sfondo": s["sfondo"] if s["sfondo"] in (NEON, *FABBRICA) or s["sfondo"] in [m["file"] for m in miei] else NEON,
            **{k: s[k] if type(s[k]) is int and -1 <= s[k] < 7 else -1 for k in ("pompa", "ventole")},
            "profilo": s["profilo"] if type(s["profilo"]) is int and 0 <= s["profilo"] <= 4 else 0, "curva": _curva(s["curva"]),
            "nomi": [str(x or "")[:24].strip() for x in (s["nomi"] if isinstance(s["nomi"], list) else [])[:7] + [""] * 7][:7],
            "titoli": colore("titoli"), "valori": colore("valori"), "luce": max(5, min(100, int(s["luce"]))) if isinstance(s["luce"], (int, float)) else 85,
            "fuso": s["fuso"] if re.fullmatch(r"[A-Za-z_+\-0-9/]{1,40}", str(s["fuso"])) else BASE["fuso"]}


# ---------- messaggi USB ----------
def messaggio(n, risorsa, dati=None):
    testo = b"" if dati is None else json.dumps(dati, ensure_ascii=False, separators=(",", ":")).encode()
    corpo = f"POST {risorsa} 1\r\nContentType=json\r\nContentLength={len(testo)}\r\nSeqNumber={n}\r\n\r\n".encode() + testo
    corpo = struct.pack(">H", len(corpo) + 5) + corpo
    corpo += bytes([sum(corpo) & 0xFF])
    m = b"\x5a" + corpo.replace(b"\x5b", b"\x5b\x02").replace(b"\x5a", b"\x5b\x01") + b"\x5a"
    if len(m) > PEZZO:
        raise ValueError("messaggio troppo lungo per lo schermo")
    return m.ljust(PEZZO, b"\0")


def risposte(dati):
    """I testi delle risposte complete dentro i byte ricevuti."""
    for p in dati.split(b"\x5a"):
        p = p.replace(b"\x5b\x01", b"\x5a").replace(b"\x5b\x02", b"\x5b")
        if len(p) > 5 and struct.unpack(">H", p[:2])[0] == len(p) + 2 and sum(p[:-1]) & 0xFF == p[-1]:
            yield p[2:-1].decode("utf-8", "replace")


def _cerca():
    """Il percorso USB dello schermo, o None."""
    v = [d for d in hid.enumerate(0, PRODOTTO) if d["vendor_id"] in MARCHE and d["interface_number"] in (0, -1)]
    return v[0]["path"] if v else None


def _apri(percorso):
    h = hid.device()
    h.open_path(percorso)
    h.set_nonblocking(True)
    return h


# ---------- numeri da mostrare ----------
class Sensori:
    """Quello che Windows e NVIDIA dicono senza installare driver. La temperatura del processore la dà giri.py."""

    def __init__(self):
        self.k, self.prima, self.gpu = ctypes.windll.kernel32, None, None
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as c:
                self.cpu = winreg.QueryValueEx(c, "ProcessorNameString")[0].strip()[:40]
        except OSError:
            self.cpu = "CPU"
        self.nome = "GPU"
        try:
            self.n = ctypes.CDLL("nvml.dll")
            h, b = ctypes.c_void_p(), ctypes.create_string_buffer(96)
            if self.n.nvmlInit_v2() == 0 and self.n.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(h)) == 0:
                self.gpu = h
                if self.n.nvmlDeviceGetName(h, b, 96) == 0:
                    self.nome = b.value.decode("ascii", "replace")[:40]
        except (OSError, AttributeError):                # niente NVIDIA
            pass

    def _cpu(self):
        t = [ctypes.c_uint64() for _ in range(3)]
        self.k.GetSystemTimes(*map(ctypes.byref, t))
        ora, era = [x.value for x in t], self.prima
        self.prima = ora
        if not era or sum(ora[1:]) <= sum(era[1:]):
            return 0
        return max(0, min(100, round(100 * (1 - (ora[0] - era[0]) / (sum(ora[1:]) - sum(era[1:]))))))

    def _leggi_gpu(self):
        t, w, f, u = ctypes.c_uint(), ctypes.c_uint(), ctypes.c_uint(), (ctypes.c_uint * 2)()
        if self.gpu:
            self.n.nvmlDeviceGetTemperature(self.gpu, 0, ctypes.byref(t))
            self.n.nvmlDeviceGetPowerUsage(self.gpu, ctypes.byref(w))
            self.n.nvmlDeviceGetClockInfo(self.gpu, 0, ctypes.byref(f))
            self.n.nvmlDeviceGetUtilizationRates(self.gpu, ctypes.byref(u))
        return {"hasDedicated": bool(self.gpu), "load": u[0], "usage": u[0], "temperature": t.value, "fan": 0, "speed": f.value,
                "power": round(w.value / 1000), "voltage": 0}

    def leggi(self):
        m = (ctypes.c_uint64 * 8)()
        ctypes.cast(m, ctypes.POINTER(ctypes.c_uint32))[0] = 64
        self.k.GlobalMemoryStatusEx(m)
        carico, tot, lib, c = ctypes.cast(m, ctypes.POINTER(ctypes.c_uint32))[1], m[1] >> 20, m[2] >> 20, self._cpu()
        return {"network": {"upload": 0, "download": 0}, "memory": {"total": tot, "used": tot - lib, "load": carico, "temperature": 0, "speed": 0},
                "cpu": {"load": c, "usage": c, "temperature": 0, "temperaturePackage": 0, "speedAverage": 0, "power": 0, "voltage": 0},
                "gpu": self._leggi_gpu(), "disk": {"total": 0, "used": 0, "load": 0, "activity": 0, "temperature": 0, "readSpeed": 0, "writeSpeed": 0},
                "fans": [], "motherboard": {"temperature": 0, "chipsetTemperature": 0}, "timestamp": int(time.time() * 1000)}


# ---------- adb: si parla col suo servizio, che può essere anche quello aperto dal programma ASUS ----------
class Adb:
    QUALE = r"\b(device|product):cm16\b"                 # solo il dissipatore

    def __init__(self, exe, casa, porta=5037):
        self.exe, self.casa, self.porta, self.mio, self.lock = exe, casa, porta, False, threading.Lock()

    def _parti(self):
        """Apre il servizio, da una copia fuori dalla cartella di DOKU: se no bloccherebbe gli aggiornamenti."""
        if not self.exe or not self.exe.is_file():
            raise OSError("manca adb")
        self.casa.mkdir(parents=True, exist_ok=True)
        for f in ("adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll"):
            a, b = self.exe.parent / f, self.casa / f
            if a.is_file() and not (b.is_file() and b.stat().st_size == a.stat().st_size):
                shutil.copy2(a, b)
        subprocess.run([str(self.casa / "adb.exe"), "-P", str(self.porta), "start-server"], cwd=self.casa, timeout=20, creationflags=0x08000000,
                       env={**os.environ, "ADB_MDNS": "0", "ADB_MDNS_OPENSCREEN": "0"}, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.mio = True

    def _chiama(self):
        return socket.create_connection(("127.0.0.1", self.porta), 1)

    def _apri(self):
        try:
            s = self._chiama()
        except OSError:
            with self.lock:                              # uno solo alla volta
                try:
                    s = self._chiama()
                except OSError:
                    self._parti()
                    s = self._chiama()
        s.settimeout(10)
        return s

    @staticmethod
    def _tanti(s, n):
        b = bytearray()
        while len(b) < n:
            p = s.recv(min(65536, n - len(b)))
            if not p:
                raise OSError("adb ha chiuso")
            b += p
        return bytes(b)

    def _chiedi(self, s, cosa):
        c = cosa.encode()
        s.sendall(b"%04x" % len(c) + c)
        if self._tanti(s, 4) != b"OKAY":
            raise OSError("adb: " + self._tanti(s, int(self._tanti(s, 4), 16)).decode("utf-8", "replace")[:100])

    def _schermo(self, prove=2):
        """Un collegamento già rivolto al dissipatore: nessun altro dispositivo Android viene mai toccato."""
        with self._apri() as s:
            self._chiedi(s, "host:devices-l")
            righe = self._tanti(s, int(self._tanti(s, 4), 16)).decode("utf-8", "replace").splitlines()
        v = [r.split()[0] for r in righe if " device " in r and re.search(self.QUALE, r)]
        if not v and prove:                              # il servizio appena aperto ci mette un attimo a vederlo
            time.sleep(1)
            return self._schermo(prove - 1)
        if not v:
            raise OSError("schermo non visto da adb")
        s = self._apri()
        try:
            self._chiedi(s, "host:transport:" + v[0])
        except Exception:
            s.close()
            raise
        return s

    def esegui(self, comando):
        with self._schermo() as s:
            self._chiedi(s, "exec:" + comando)
            b = bytearray()
            while p := s.recv(262144):
                b += p
            return bytes(b)

    def foto(self):
        b = self.esegui("screencap -p")
        i = b.find(b"\x89PNG")
        if i < 0 or b"IEND" not in b[-16:]:
            raise OSError("lo schermo non ha mandato l'immagine")
        return b[i:]

    def metti(self, nome, dati):
        assert any(x.fullmatch(nome) for x in (MIO, FILM, INFO, NEONI, POSTA))
        with self._schermo() as s:
            s.settimeout(60)
            self._chiedi(s, "sync:")
            dove = f"{TEMP if INFO.fullmatch(nome) else CARTELLA}{nome},33188".encode()    # 0644
            s.sendall(b"SEND" + struct.pack("<I", len(dove)) + dove)
            for i in range(0, len(dati), 65536):
                p = dati[i:i + 65536]
                s.sendall(b"DATA" + struct.pack("<I", len(p)) + p)
            s.sendall(b"DONE" + struct.pack("<I", int(time.time())))
            esito, n = self._tanti(s, 4), struct.unpack("<I", self._tanti(s, 4))[0]
            if esito != b"OKAY":
                raise OSError("copia: " + self._tanti(s, n).decode("utf-8", "replace")[:100])

    def togli(self, nome):
        assert any(x.fullmatch(nome) for x in (MIO, FILM, NEONI, POSTA))
        self.esegui(f"rm -f {CARTELLA}{nome}")

    def ci_sono(self):
        return set(self.esegui(f"ls {CARTELLA}").decode("utf-8", "replace").split())

    def grandezze(self, cosa="cs2"):
        """{nome: byte} delle animazioni di CS2, o degli sfondi al neon, già sullo schermo."""
        r = self.esegui(f"stat -c '%s %n' {CARTELLA}doku_{cosa}* 2>/dev/null").decode("utf-8", "replace")
        return {n.rsplit("/", 1)[-1]: int(b) for b, n in re.findall(r"(?m)^(\d+) (\S+)", r)}

    def pronto(self, nome, quanto, attesa=2.5):
        """Aspetta che il file appena copiato ci sia tutto, e un attimo in più: il programma dello schermo i file nuovi non li vede subito."""
        fine = time.monotonic() + 8
        while f"{quanto} {CARTELLA}{nome}" not in self.esegui(f"stat -c '%s %n' {CARTELLA}{nome} 2>/dev/null").decode("utf-8", "replace"):
            if time.monotonic() > fine:
                raise OSError("file copiato male")
            time.sleep(0.4)
        time.sleep(attesa)

    def macchie(self):
        """Quello che si vede adesso, ridotto a 12x6 macchie di colore. None se la foto non riesce."""
        try:
            w, h, d = self.grezza(True)
            a = np.frombuffer(d, np.uint8).reshape(h, w, 4)[:h // 6 * 6:4, :w // 12 * 12, :3]
            a = a[:a.shape[0] // 6 * 6]
            return a.reshape(6, a.shape[0] // 6, 12, a.shape[1] // 12, 3).mean((1, 3))
        except (OSError, ValueError):
            return None

    def riavvia(self):
        """Riaccende solo lo schermo del dissipatore, come staccargli la corrente. La pompa non c'entra: la comanda la scheda madre."""
        with self._schermo() as s:
            self._chiedi(s, "reboot:")

    def acceso(self):
        """Da quanti secondi è acceso."""
        return float(self.esegui("cat /proc/uptime").split()[0])

    def diario(self):
        """Per il rapporto: cosa dice di sé lo schermo. Si legge soltanto. Via i numeri di serie."""
        t = self.esegui("echo acceso da $(cat /proc/uptime); df -h /sdcard | tail -n 1; ls -l /sdcard/pcMedia/; echo programmi:; ps -A | grep baiyi; echo diario:; "
                        "tail -n 60 /sdcard/catchlog/log/home_log.txt | cut -c1-240; echo errori:; logcat -d -t 300 '*:E' | tail -n 25 | cut -c1-240").decode("utf-8", "replace")
        t = re.sub(r"(?i)(serial\w*|\bsn)(\W{1,4})[\w\-]+", r"\1\2...", t)
        return [re.sub(r"\b(?=\w*\d)[A-Z0-9]{10,}\b", "...", r.strip()) for r in t.splitlines() if r.strip()][:200]

    def dispositivi(self):
        """Per il rapporto: cosa vede adb, senza numeri di serie."""
        with self._apri() as s:
            self._chiedi(s, "host:devices-l")
            r = self._tanti(s, int(self._tanti(s, 4), 16)).decode("utf-8", "replace")
        return "; ".join(" ".join(x.split()[1:4]) for x in r.splitlines() if x.strip()) or "nessuno"

    def grezza(self, tutta=False):
        """Lo schermo punto per punto: (largo, alto, dati RGBA). Senza `tutta`, solo le misure."""
        with self._schermo() as s:
            self._chiedi(s, "exec:screencap")
            w, h, _, _ = struct.unpack("<IIII", self._tanti(s, 16))
            if not 100 < w < 9999 or not 100 < h < 9999:
                raise OSError("lo schermo non ha mandato le misure")
            return w, h, self._tanti(s, w * h * 4) if tutta else b""

    def programma(self, nome, classe, w, h):
        """Avvia un programmino che disegna sullo schermo (info/*.java). Vive finché resta aperto il collegamento restituito."""
        assert INFO.fullmatch(nome)
        s = self._schermo()
        try:
            self._chiedi(s, f"exec:CLASSPATH={TEMP}{nome} app_process / {classe} {w} {h} 2>&1")
        except Exception:
            s.close()
            raise
        return s

    def ferma(self):
        """Solo se il servizio l'ho aperto io."""
        if self.mio:
            try:
                with self._chiama() as s:
                    self._chiedi(s, "host:kill")
            except OSError:
                pass


class Info:
    """Le info di CS2 col nostro carattere, disegnate sopra al video da un programmino lanciato via adb.
    Il dissipatore da solo non lascia scegliere né carattere né posizione. Se qualcosa non va restano le sue scritte."""

    def __init__(self, adb, jar):
        self.adb, self.jar, self.va, self.errore, self.prove = adb, jar, False, "", 0
        self.s, self.filo, self.ultime, self.quando, self.vivo = None, None, "", 0.0, False
        self.dopo, self.partite, self.cadute = 0.0, 0.0, 0         # quando si può riprovare, da quando si vedono, quante volte sono sparite
        self.contano = False                             # l'elenco dei riquadri dello schermo mostra i nostri?

    def mostra(self, caselle):
        """Da chiamare a ogni giro durante la partita. Vero se le info si vedono."""
        riga = "C" + "\t".join("\x1f".join(str(x) for x in c) for c in caselle)
        ora, s = time.monotonic(), self.s                # s: intanto _guarda può accorgersi che sono sparite
        if not self.vivo:
            self.vivo, self.prove, self.dopo = True, 0, 0.0
        if self.filo is None and not self.va and ora >= self.dopo:
            self.prove += 1                              # non ci si arrende mai: le prime tre subito, poi una ogni mezzo minuto
            self.dopo = ora + (0 if self.prove < 3 else 30)
            self.ultime = riga
            self.filo = threading.Thread(target=self._parti, daemon=True)
            self.filo.start()
        elif self.va and s and (riga != self.ultime or ora - self.quando > 1):
            try:
                s.sendall(((riga if riga != self.ultime else "P") + "\n").encode())
                self.ultime, self.quando = riga, ora
            except OSError as e:
                self._cade(e, s)
        return self.va

    def _cade(self, e, s):
        if self.s is not s:                              # già fatto, o partita finita
            return
        self.s, self.va, self.errore = None, False, f"{type(e).__name__}: {e}"[:160]
        self.cadute += 1
        if time.monotonic() - self.partite > 20:         # hanno funzionato per un po': si riparte subito
            self.prove, self.dopo = 0, 0.0
        s.close()

    def _riquadri(self):
        """Quanti dei nostri riquadri esistono ancora. Quelli "[BBQ]" non contano: restano nell'elenco anche quando non si vede più niente."""
        return int(self.adb.esegui("dumpsys SurfaceFlinger --list 2>/dev/null | grep doku_info | grep -vc BBQ").strip() or 0)

    def _guarda(self, s):
        """Il programmino può rispondere anche quando le sue scritte non ci sono più: ogni 5 secondi si chiede allo schermo se le ha ancora."""
        while self.contano:
            for _ in range(20):
                time.sleep(0.25)
                if self.s is not s:
                    return
            try:
                ci_sono = self._riquadri()
            except (OSError, ValueError):                # adb occupato: non vuol dire che siano sparite
                continue
            if not ci_sono:
                self._cade(OSError("info sparite dallo schermo"), s)
                return

    def _parti(self):
        s = None
        try:
            b = self.jar.read_bytes()
            nome = f"doku_info_{hashlib.sha1(b).hexdigest()[:6]}.jar"
            self.adb.metti(nome, b)
            w, h, _ = self.adb.grezza()
            s = self.adb.programma(nome, "Info", w, h)
            s.sendall((self.ultime + "\n").encode())
            detto, fine = b"", time.monotonic() + 15
            while b"pronto" not in detto:
                s.settimeout(max(0.1, fine - time.monotonic()))
                p = s.recv(4096)
                detto += p
                if not p or time.monotonic() > fine or len(detto) > 9000:
                    raise OSError("info: " + (detto.decode("utf-8", "replace").strip()[:120] or "nessuna risposta"))
            # si vede davvero? nell'angolo c'è un quadratino verde, finché non lo faccio togliere
            for _ in range(3):
                time.sleep(0.2)
                s.sendall(b"P\n")
                w, h, d = self.adb.grezza(True)
                i = (6 * w + 6) * 4
                if all(abs(a - c) < 50 for a, c in zip(d[i:i + 3], (0x1E, 0xE3, 0xA7))):
                    break
            else:
                raise OSError("info disegnate ma non si vedono")
            if not self.contano:                         # adesso si vedono di sicuro: se l'elenco non le conta, non servirà a niente
                try:
                    self.contano = self._riquadri() > 0
                except (OSError, ValueError):
                    pass
            s.sendall(b"V\n")
            s.settimeout(2)
            if not self.vivo:                            # nel frattempo la partita è finita
                raise OSError("partita finita")
            self.s, self.ultime, self.partite = s, "", time.monotonic()
            self.va, self.errore = True, ""
            threading.Thread(target=self._guarda, args=(s,), daemon=True).start()
        except Exception as e:
            if s:
                s.close()
            self.errore = f"{type(e).__name__}: {e}"[:160]
        self.filo = None

    def ferma(self):
        self.vivo = self.va = False
        s, self.s = self.s, None
        if s:
            s.close()


class Schermo:
    def __init__(self, imp, adb, casa, film, info):
        self.imp, self.adb, self.casa, self.film, self.info = imp, adb, casa, film, Info(adb, info)
        self.pronti, self.quanti, self._copia = {}, 0, None      # animazioni di CS2 già sullo schermo
        self.trovato, self.collegato, self.errore, self.firmware = False, False, "", ""
        self.h, self.n, self.sens, self.vivo = None, 0, None, True
        self.errore_cs2 = ""
        self._dati = None                                # gli ultimi numeri mandati allo schermo
        self.giri, self._rpm = giri.Giri(), {}           # _rpm: gli ultimi giri mandati allo schermo
        self.giri.scegli(imp["profilo"], imp["curva"])
        self._fai, self._sveglia, self._carico = set(), threading.Event(), bytearray()
        self.lock = threading.Lock()
        self.cs2 = lambda: None                          # chi dà i dati della partita
        self._cs = None
        self.scena = lambda: None                        # la scena delle luci: ne prende i colori lo sfondo DOKU
        try:
            self._neon = json.loads((film / "neon" / "scene.json").read_text("utf-8"))      # {chiave: video già colorato}
        except (OSError, ValueError):
            self._neon = {}
        self._neon_ora, self._neon_su, self._neon_filo = "", set(), None                  # quello in vista, quelli già sul dissipatore, la copia in corso
        self._neon_uno = threading.Lock()                # una copia alla volta
        self._ripeti, self._ricomincia, self._sentito, self.risposte = [], False, 0.0, 0    # quando rimandare lo sfondo; le risposte dello schermo
        self._ultimo, self.errore_sfondo = ("", 0.0), ""                                  # (video mandato allo schermo, quando)
        self.misure = ""                                 # del controllo sull'ultimo messaggio, per capire cosa non va
        self._visita, self._posta = None, threading.Lock()     # il messaggio in vista adesso; uno alla volta
        self.giro = threading.Thread(target=self._giro, daemon=True)
        self.giro.start()
        atexit.register(self.chiudi)                     # chiudere la libreria USB mentre il filo cerca fa cadere il programma

    # ---- quello che chiede la finestra
    def imposta(self, dati):
        with self.lock:
            nuovo = pulisci({**self.imp, **{k: v for k, v in dati.items() if k != "miei"}})
            cambi = {k for k in nuovo if nuovo[k] != self.imp.get(k)}
            self.imp.update(nuovo)
            if "sfondo" in cambi:
                self._fai.add("tutto")
            if cambi & {"scritte", "titoli", "valori"}:
                self._fai.add("scritte")
            if "luce" in cambi:
                self._fai.add("luce")
            if cambi & {"profilo", "curva"}:
                self.giri.scegli(self.imp["profilo"], self.imp["curva"])
        self._sveglia.set()

    def _file_locale(self, nome):
        """La copia sul PC di uno sfondo che sta sul dissipatore, o None (quelli di fabbrica stanno solo lì)."""
        f = self._neon_file(nome[9:-4]) if NEONI.fullmatch(nome) else self.casa / nome if nome in [m["file"] for m in self.imp["miei"]] else None
        return f if f and f.is_file() else None

    def film_pezzo(self, nome, da):
        """Lo sfondo a pezzi, per farlo scorrere nella finestra."""
        f = self._file_locale(str(nome))
        if not f:
            return None
        with f.open("rb") as x:
            x.seek(int(da))
            return {"pezzo": base64.b64encode(x.read(1_500_000)).decode(), "tutto": f.stat().st_size}

    def _righe_vista(self):
        """[[etichetta, numero]] delle sei scritte, come le scrive lo schermo."""
        d, r, f = self._dati, self._rpm, []
        for x in self._scritte()["sysinfoDisplay"]:
            if x in giri.VOCI:
                f.append([x[10:], f"{r[giri.VOCI[x]]} RPM"])
            elif x == "Date&Time":
                f.append([time.strftime("%d/%m/%Y"), time.strftime("%H:%M")])
            elif x and d:
                a, b, u = {"CPU Usage": ("cpu", "usage", "%"), giri.CPU: ("cpu", "temperature", "°C"), "GPU Temperature": ("gpu", "temperature", "°C"), "GPU Load": ("gpu", "load", "%"),
                           "GPU Speed": ("gpu", "speed", " MHz"), "GPU Power": ("gpu", "power", " W"), "Memory Utilization": ("memory", "load", "%")}[x]
                f.append([x.split()[0], f"{d[a][b]}{u}"])
            else:
                f.append(["", ""])
        return f

    def vista(self):
        """Se lo sfondo c'è anche sul PC la finestra lo fa scorrere da sola. Se no una foto dello schermo: ne arriva al massimo una o due al secondo."""
        if self.imp["attivo"] and self.collegato and self._visita is None and self._cs is None and self._file_locale(self._ultimo[0] or ""):
            return {"film": self._ultimo[0], "righe": self._righe_vista(), "titoli": self.imp["titoli"], "valori": self.imp["valori"]}
        try:
            return {"img": "data:image/png;base64," + base64.b64encode(self.adb.foto()).decode()}
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            return {"errore": str(e)[:120]}

    def carica(self, pezzo, primo):
        """I file arrivano dalla finestra a pezzi, già convertiti."""
        if primo:
            self._carico = bytearray()
        self._carico += base64.b64decode(pezzo)
        if len(self._carico) > MASSIMO:
            self._carico = bytearray()
            return False
        return True

    def aggiungi(self, nome, tipo, mini, pulito=False):
        """pulito = si vede senza le sei scritte sopra. Mette sullo schermo il file appena caricato. Restituisce "" o cosa non è andato."""
        dati, self._carico = bytes(self._carico), bytearray()
        if not (dati[:3] == b"\xff\xd8\xff" if tipo == "jpg" else tipo == "mp4" and dati[4:8] == b"ftyp"):
            return "Il file non si è convertito bene. Provane un altro."
        if len(self.imp["miei"]) >= QUANTI:
            return f"Hai già {QUANTI} sfondi tuoi: eliminane uno."
        file = f"doku_{uuid.uuid4().hex[:8]}.{tipo}"
        try:
            self.casa.mkdir(parents=True, exist_ok=True)
            self.adb.metti(file, dati)
            self._con_calma(file, len(dati))
            (self.casa / file).write_bytes(dati)
            (self.casa / f"{file}.mini").write_bytes(base64.b64decode(mini.split(",")[-1])[:200_000])
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            self.errore = str(e)[:120]
            return "Non riesco a copiare il file sullo schermo. Controlla che il cavo USB del dissipatore sia collegato e riprova."
        with self.lock:
            self.imp["miei"].append({"file": file, "nome": str(nome)[:40] or "Il tuo sfondo", "pulito": bool(pulito)})
        self.imposta({"sfondo": file, "attivo": True})
        return ""

    def messaggio(self, video, secondi=10, impronta=None):
        """Fa vedere un video per qualche secondo sopra a tutto, partita compresa, poi torna quello di prima. impronta: i suoi colori
        medi in 12x6 macchie, per controllare con una foto che si veda davvero. Restituisce "mostrato", "nonvisto" (comandato, ma nella
        foto non c'è), "mandato" (non si riesce a controllare), "spento" (lo schermo non lo comanda DOKU) o "errore"."""
        self.misure = ""
        if video[4:8] != b"ftyp":
            return "errore"
        with self._posta:
            if not self.collegato:
                return "spento"
            nome = f"doku_posta{uuid.uuid4().hex[:8]}.mp4"
            v = {"file": nome, "secondi": secondi, "fine": 0.0, "esito": "errore", "finito": threading.Event()}
            try:
                self.adb.metti(nome, video)
                self.adb.pronto(nome, len(video))
                prima = self.adb.macchie() if impronta is not None else None
                self._visita = v
                self._sveglia.set()
                visto = self._si_vede(v, prima, impronta)
                if visto is False:                       # una seconda volta: magari adesso il file lo trova
                    v["fine"] = 0.0
                    visto = self._si_vede(v, prima, impronta)
                v["finito"].wait(secondi + 15)
                if v["esito"] == "mostrato" and not visto:
                    v["esito"] = "mandato" if visto is None else "nonvisto"
            except (OSError, subprocess.SubprocessError) as e:
                self.errore = str(e)[:120]
            self._visita = None
            self._togli_poi(nome)
            return v["esito"]

    def riavvia(self):
        """Restituisce "" o cosa non è andato."""
        try:
            self.adb.riavvia()
        except (OSError, subprocess.SubprocessError) as e:
            self.errore = str(e)[:120]
            return "Non riesco a riavviarlo. Spegni il PC, stacca la corrente per 30 secondi e riaccendi."
        self._ricomincia = True
        self._sveglia.set()
        return ""

    def _appena_acceso(self):
        """Lo schermo risponde all'USB prima di essere pronto: uno sfondo mandato in quel momento va perso. Se si è acceso da poco, lo rimando."""
        for _ in range(8):
            try:
                da = self.adb.acceso()
                break
            except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                time.sleep(2)
        else:
            return
        if da < 120:
            ora = time.monotonic()
            self._ripeti = [ora + 8, ora + 20, ora + 40]

    def _con_calma(self, nome, quanto):
        """Aspetta il file appena copiato. Se il controllo non riesce si prova lo stesso: uno sfondo non deve restare fermo per questo."""
        try:
            self.adb.pronto(nome, quanto, 0.6)
        except (OSError, subprocess.SubprocessError) as e:
            self.errore_sfondo = f"{type(e).__name__}: {e}"[:120]

    def _togli_poi(self, *nomi, tra=8.0):
        """Cancella dal dissipatore, ma con calma: cambiare sfondo gli costa un paio di secondi, e se il video sparisce mentre lo usa
        il suo lettore può restare bloccato. Quello che non si riesce a togliere lo ritrova _togli_orfani."""
        def via():
            for n in nomi:
                v = self._visita
                if not self.collegato or n in (self._ultimo[0], v and v["file"]) or time.monotonic() - self._ultimo[1] < 4:
                    continue
                try:
                    self.adb.togli(n)
                except (OSError, subprocess.SubprocessError):
                    pass
        t = threading.Timer(tra, via)
        t.daemon = True
        t.start()

    def _si_vede(self, v, prima, impronta):
        """Confronta la foto dello schermo coi colori del messaggio. None se non si può dire."""
        if impronta is None or prima is None:
            return None
        lontano, era = (lambda a: float(np.abs(a - impronta).mean())), None
        for _ in range(3):                               # il video parte dopo un secondo e mezzo, a volte di più
            if v["finito"].wait(2.2):
                return None
            foto = self.adb.macchie()
            if foto is None:
                return None
            era = min(lontano(foto), era if era is not None else 999)
            self.misure = f"{self.misure} {lontano(prima):.0f}>{lontano(foto):.0f}".strip()
            if era < lontano(prima) * 0.6 or era < 22 and np.abs(foto - prima).mean() > 8:      # simile non basta: due sfondi scuri si somigliano
                return True
        return None if np.abs(foto - foto.mean((0, 1))).max() < 3 and np.abs(foto - prima).max() < 3 else False      # tutto di un colore, come prima: la foto non prende i video

    def _giro_visita(self):
        """Vero finché si vede un messaggio."""
        v, ora = self._visita, time.monotonic()
        if v is None or v["finito"].is_set():
            return False
        if self.info.va:                                 # via le info della partita, se no restano sopra
            self.info.mostra([()] * 6)
        if not v["fine"]:
            t = self._tutto()
            t["waterBlockScreen"]["id"].update({"sysinfoDisplay": [""] * 6, "media": [v["file"]]})
            self._manda("config", t)
            v["fine"] = ora + 1.6 + v["secondi"]         # un secondo e mezzo se ne va per cambiare video
        elif ora >= v["fine"]:
            if self._cs is not None:                     # in partita: rimette l'animazione del momento
                self._cs = {"file": None, "testi": None, "quando": 0.0}
            else:
                self._fai.add("tutto")
            v["esito"] = "mostrato"
            v["finito"].set()
            return False
        return True

    def elimina(self, file):
        if file not in [m["file"] for m in self.imp["miei"]]:
            return
        with self.lock:
            self.imp["miei"][:] = [m for m in self.imp["miei"] if m["file"] != file]
        self.imposta({"sfondo": NEON} if self.imp["sfondo"] == file else {})
        for f in (self.casa / file, self.casa / f"{file}.mini"):
            f.unlink(missing_ok=True)
        self._togli_poi(file)

    # ---- lo sfondo DOKU: un video per ogni scena. Quelli delle scene pronte sono in film/neon, gli altri li disegna la finestra
    @staticmethod
    def chiave(s):
        return hashlib.sha1(json.dumps([s["effetto"], tavolozza(s), f"{s['velocita']:.2f}"], separators=(",", ":")).encode()).hexdigest()[:10]

    def _neon_file(self, k):
        f = self.film / "neon" / self._neon[k] if k in self._neon else self.casa / f"doku_neon{k}.mp4"
        return f if f.is_file() else None

    def neon_manca(self):
        """La scena di adesso, se il suo sfondo va ancora disegnato: {"chiave", "scena"}."""
        s = self.scena()
        if not s or not self.collegato or self.imp["sfondo"] != NEON or self._cs is not None:
            return None
        k = self.chiave(s)
        return None if self._neon_file(k) else {"chiave": k, "scena": s}

    def neon_fatto(self, k):
        """Il video appena caricato è quello della scena k."""
        dati, self._carico = bytes(self._carico), bytearray()
        if not re.fullmatch(r"[0-9a-f]{10}", str(k)) or dati[4:8] != b"ftyp":
            return False
        self.casa.mkdir(parents=True, exist_ok=True)
        (self.casa / f"doku_neon{k}.mp4").write_bytes(dati)
        vecchi = sorted(self.casa.glob("doku_neon*.mp4"), key=lambda f: f.stat().st_mtime)[:-8]      # ne tengo otto
        for f in vecchi:
            f.unlink(missing_ok=True)
            self._neon_su.discard(f.name)
        self._togli_poi(*[f.name for f in vecchi])
        self._sveglia.set()
        return True

    def scena_cambiata(self):
        """Da chiamare quando cambia scena: se no il filo se ne accorge fino a un secondo dopo."""
        self._sveglia.set()

    def _neon_metti(self, k, file):
        """Lo sfondo sul dissipatore, se non c'è già intero: una copia interrotta a metà pesa meno."""
        nome = f"doku_neon{k}.mp4"
        with self._neon_uno:
            if nome not in self._neon_su:
                b = file.read_bytes()
                if self.adb.grandezze("neon").get(nome) != len(b):
                    self.adb.metti(nome, b)
                    self._con_calma(nome, len(b))
                self._neon_su.add(nome)
        return nome

    def _neon_prima(self, h):
        """Porta sul dissipatore gli sfondi delle scene pronte prima che servano, uno alla volta e quando non c'è altro da fare."""
        manca = list(self._neon)
        while manca and self.vivo and self.h is h:
            time.sleep(1.5)
            if self._visita or self._cs is not None or self._copia or self._neon_filo or not self._neon_ora or self.imp["sfondo"] != NEON:
                continue
            k = manca.pop(0)
            try:
                if f := self._neon_file(k):
                    self._neon_metti(k, f)
            except (OSError, subprocess.SubprocessError):      # si copierà quando serve
                time.sleep(5)

    def _neon_copia(self, k, file):
        try:
            self._neon_ora = self._neon_metti(k, file)
            if self.imp["sfondo"] == NEON:
                self._fai.add("tutto")
            self._sveglia.set()
        except (OSError, subprocess.SubprocessError) as e:
            self.errore = self.errore_sfondo = str(e)[:120]
            time.sleep(4)
        self._neon_filo = None

    def _giro_neon(self):
        """Lo sfondo prende i colori della scena: subito, ma tra un video e l'altro passano almeno tre secondi, come prima: allo schermo
        cambiare ne costa quasi due. Vero se manca poco: chi chiama torna presto."""
        s = self.scena() if self.imp["sfondo"] == NEON else None
        if not s:
            return False
        k, ora = self.chiave(s), time.monotonic()
        nome, file = f"doku_neon{k}.mp4", self._neon_file(k)
        if nome == self._neon_ora or not file or self._neon_filo or self._visita or self._cs is not None:
            return False
        if self._neon_ora and ora - self._ultimo[1] < 3:
            return True
        if nome in self._neon_su:                        # è già sul dissipatore
            self._neon_ora = nome
            self._fai.add("tutto")
            return False
        self._neon_filo = threading.Thread(target=self._neon_copia, args=(k, file), daemon=True)
        self._neon_filo.start()
        return False

    def _sfondo(self):
        return (self._neon_ora or FABBRICA[0]) if self.imp["sfondo"] == NEON else self.imp["sfondo"]

    def mini(self):
        v = {}
        for m in self.imp["miei"]:
            f = self.casa / f"{m['file']}.mini"
            v[m["file"]] = "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode() if f.is_file() else ""
        return v

    def stato(self):
        return {**{k: v for k, v in self.imp.items() if k != "fuso"}, "in_cs2": self._cs is not None, "film": [len(self.pronti), self.quanti], "film_errore": self.errore_cs2, "neon_manca": bool(self.neon_manca()), "trovato": self.trovato, "collegato": self.collegato, "fabbrica": FABBRICA, "giri": self.giri.stato(self.imp)}

    def righe(self):
        """Per il rapporto."""
        try:
            adb = self.adb.dispositivi() if self.trovato else "non provato"
            sopra = ", ".join(f"{n} {b}" for n, b in self.adb.grandezze().items()) if self.trovato else ""
        except Exception as e:
            adb, sopra = f"{type(e).__name__}: {e}"[:120], ""
        try:
            diario = self.adb.diario() if self.trovato else []
        except (OSError, subprocess.SubprocessError) as e:
            diario = [f"{type(e).__name__}: {e}"[:120]]
        muove = "non provato"
        if self.collegato and (a := self.adb.macchie()) is not None:       # due foto: dicono se il video va o è bloccato
            time.sleep(1)
            b = self.adb.macchie()
            muove = "non si sa" if b is None else f"{np.abs(a - b).mean():.1f}, luce {b.mean():.0f}"
        return [f"  trovato: {'sì' if self.trovato else 'no'}, lo comanda DOKU: {'sì' if self.imp['attivo'] else 'no'}, collegato: {'sì' if self.collegato else 'no'}",
                f"  firmware: {self.firmware or 'non letto'}, messaggi: {self.n}, ultimo errore: {self.errore or 'nessuno'}",
                f"  adb: {adb}, sfondo: {self.imp['sfondo']}, sfondi tuoi: {len(self.imp['miei'])}",
                f"  ultimo sfondo mandato: {self._ultimo[0] or 'nessuno'}, {time.monotonic() - self._ultimo[1]:.0f} s fa, errore: {self.errore_sfondo or 'nessuno'}, si muove: {muove}",
                f"  risposte dello schermo: {self.risposte}, l'ultima {time.monotonic() - self._sentito:.0f} s fa",
                f"  CS2: {'sì' if self.imp['cs2'] else 'no'}, animazioni: {len(self.pronti)} di {self.quanti}, sullo schermo: {sopra or 'nessuna'}, errore: {self.errore_cs2 or 'nessuno'}",
                f"  giri: {'attivi' if self.giri.pronto else 'non attivati'}, prese: {self.giri.prese() or 'non lette'}, scelte: {self.imp['pompa']} {self.imp['ventole']}, errore: {self.giri.errore or 'nessuno'}, letture saltate: {self.giri.saltate} {self.giri.perche}, lettore {'vecchio' if self.giri.vecchio else 'nuovo'}, profilo: {self.imp['profilo']} {self.giri.ventole or 'non detto'}",
                f"  info col nostro carattere: {'sì' if self.info.va else 'no'}, errore: {self.info.errore or 'nessuno'}, sparite: {self.info.cadute} volte",
                "  dal diario dello schermo:", *(f"    {r}" for r in diario)]

    # ---- il filo che parla con lo schermo
    def _manda(self, risorsa, dati=None):
        self.n += 1
        if risorsa == "config":
            self._ultimo = (dati["waterBlockScreen"]["id"]["media"][0], time.monotonic())
        if self.h.write(b"\0" + messaggio(self.n, risorsa, dati)) < 0:
            raise OSError("lo schermo non risponde")

    def _ascolta(self):
        b = bytearray()
        while p := self.h.read(PEZZO):
            b += bytes(p)
        for r in risposte(bytes(b)):
            self._sentito, self.risposte = time.monotonic(), self.risposte + 1
            if m := re.search(r'"firmware":\s*"([\w.\-]{1,20})"', r):
                self.firmware = m[1]

    def _scritte(self):
        i = self.imp
        pulito = any(m["file"] == i["sfondo"] and m.get("pulito") for m in i["miei"])
        # se i giri non si sanno, via la scritta: lo schermo terrebbe sotto il numero di prima, come fosse vero
        scritte = [""] * 6 if pulito else [x if {**giri.VOCI, giri.CPU: "cpu"}.get(x, "") in ("", *self._rpm) else "" for x in i["scritte"]]
        return {"id": "Customization", "sysinfoDisplay": scritte,
                "settings": {"titleColor": i["titoli"], "contentColor": i["valori"], "filter": {"value": None, "opacity": 100}, "badges": []}}

    # ---- CS2: un'animazione per ogni momento della partita, e sei scritte che cambiano dal vivo.
    # Il nome dopo "Fan Speed " è testo libero. Il numero sotto avrebbe sempre "RPM": lo rendo trasparente.
    def _scritte_cs2(self, testi, colore):
        return {"id": "Customization", "sysinfoDisplay": [f"Fan Speed {t}" if t else "" for t in testi],
                "settings": {"titleColor": colore, "contentColor": "#00000000", "filter": {"value": None, "opacity": 100}, "badges": []}}

    def _tutto_cs2(self, file, testi, colore):
        t = self._tutto()
        t["waterBlockScreen"]["id"].update({**self._scritte_cs2(testi, colore), "media": [file]})
        return t

    def _copia_film(self):
        """Una volta per collegamento, in un filo a parte: le animazioni devono essere sullo schermo prima della partita."""
        while self.h and self.vivo and self.imp["cs2"]:
            try:
                sopra = self.adb.grandezze()
                giusti = {}
                for f in sorted(self.film.glob("*.mp4")):
                    b = f.read_bytes()
                    giusti[f.stem] = (f"doku_cs2{f.stem}_{hashlib.sha1(b).hexdigest()[:6]}.mp4", b)
                self.quanti = len(giusti)
                for n, (nome, b) in giusti.items():
                    if sopra.get(nome) != len(b):
                        self.adb.metti(nome, b)
                        if self.adb.grandezze().get(nome) != len(b):
                            raise OSError(f"{n} copiato male")
                    self.pronti[n] = nome
                for x in sopra:                          # versioni vecchie delle animazioni
                    if FILM.fullmatch(x) and x not in [n for n, _ in giusti.values()]:
                        self.adb.togli(x)
                self.errore_cs2 = ""
                break
            except Exception as e:                       # dissipatore ancora in avvio, adb occupato: si riprova
                self.errore_cs2 = f"{type(e).__name__}: {e}"[:120]
                time.sleep(5)
        self._copia = None

    def _giro_cs2(self):
        """Un giro in modalità CS2. Falso se non si è in partita."""
        if self.imp["cs2"] and self._copia is None and (not self.quanti or len(self.pronti) < self.quanti):
            self._copia = threading.Thread(target=self._copia_film, daemon=True)
            self._copia.start()
        v = self.cs2() if self.imp["cs2"] else None
        if v is None:
            if self._cs is not None:                     # partita finita: torna lo sfondo scelto
                self._cs = None
                self.info.ferma()
                self._fai.add("tutto")
            return False
        film, testi, colore, caselle = v
        if self.info.mostra(caselle):                    # le disegniamo noi: via quelle del dissipatore
            testi = [""] * 6
        ora = time.monotonic()
        file = self.pronti.get(film) or self.pronti.get("ct") or self._sfondo()
        cs = self._cs = self._cs or {"file": None, "testi": None, "quando": 0.0}
        # cambiare animazione costa un secondo e mezzo: non più di una volta ogni 4, ma la bomba non aspetta
        if file != cs["file"] and (film == "bomba" or ora - cs["quando"] > 4):
            cs.update(file=file, testi=(testi, colore), quando=ora)
            self._manda("config", self._tutto_cs2(file, testi, colore))
            time.sleep(1.6)
        elif (testi, colore) != cs["testi"]:
            cs["testi"] = (testi, colore)
            self._manda("preset", self._scritte_cs2(testi, colore))
        return True

    def _tutto(self):
        i = self.imp
        return {"temperature": "Celsius", "waterBlockScreen": {"enable": True, "displayInSleep": True, "brightness": i["luce"], "id": {
            **self._scritte(), "screenMode": "Full Screen", "playMode": "Single", "media": [self._sfondo()], "timeZone": i["fuso"]}},
            "spec": {"cpu": self.sens.cpu, "gpu": self.sens.nome}}

    def _rimetti(self):
        """Se lo sfondo scelto è mio e sul dissipatore non c'è più (per esempio dopo un ripristino), lo ricopio."""
        f = self.imp["sfondo"]
        if MIO.fullmatch(f) and (self.casa / f).is_file():
            try:
                if f not in self.adb.ci_sono():
                    self.adb.metti(f, (self.casa / f).read_bytes())
            except (OSError, subprocess.SubprocessError) as e:
                self.errore = str(e)[:120]

    def _togli_orfani(self):
        """Disegni di CS2 lasciati dalle versioni 13, 14 e 15, messaggi rimasti a metà e sfondi eliminati."""
        try:
            for f in self.adb.ci_sono():
                if POSTA.fullmatch(f) or MIO.fullmatch(f) and f not in [m["file"] for m in self.imp["miei"]]:
                    self._togli_poi(f)
        except (OSError, subprocess.SubprocessError):
            pass

    def _chiudi(self, saluta):
        self._cs = None
        if self._visita:                                 # interrotto a metà: resta "errore"
            self._visita["finito"].set()
        self.info.ferma()
        h, self.collegato = self.h, False
        if h:
            try:
                if saluta:
                    self._manda("disconn")               # lo schermo torna subito com'era
                    time.sleep(0.1)
            except (OSError, ValueError):
                pass
            self.h = None
            try:
                h.close()
            except OSError:
                pass

    def _giro(self):
        cerca, dati, presto = 0.0, 0.0, False
        while self.vivo:
            try:
                ora = time.monotonic()
                if self._ricomincia:                     # si sta riavviando: ci si ricollega quando torna
                    self._ricomincia, self.errore = False, "lo schermo si riavvia"
                    self._chiudi(False)
                    cerca = ora + 8
                if self.h is None:
                    if ora >= cerca:
                        cerca = ora + (5 if self.trovato or self.imp["attivo"] else 15)
                        percorso = _cerca()
                        self.trovato = percorso is not None
                        if percorso and self.imp["attivo"]:
                            self.sens = self.sens or Sensori()
                            self._rimetti()
                            self.h = _apri(percorso)
                            self._manda("conn")
                            time.sleep(0.4)
                            self._fai, self._cs, self.pronti = {"tutto"}, None, {}
                            self._neon_ora, self._neon_su = "", set()
                            self._ripeti = []
                            threading.Thread(target=self._appena_acceso, daemon=True).start()
                            threading.Thread(target=self._neon_prima, args=(self.h,), daemon=True).start()
                            self._togli_orfani()
                elif not self.imp["attivo"]:
                    self._chiudi(True)
                if self.h:
                    rpm = self.giri.leggi(self.imp)
                    presto = self._giro_neon()
                    if rpm.keys() != self._rpm.keys():
                        self._fai.add("scritte")
                    self._rpm = rpm
                    if self._ripeti and ora >= self._ripeti[0] and not self._visita:
                        self._ripeti = self._ripeti[1:]
                        if self._cs is not None:
                            self._cs = {"file": None, "testi": None, "quando": 0.0}
                        else:
                            self._fai.add("tutto")
                visita = bool(self.h) and self._giro_visita()
                gioca = bool(self.h) and not visita and self._giro_cs2()
                if self.h:
                    with self.lock:
                        fai, self._fai = self._fai, set()
                    if visita:                           # le scelte valgono quando il messaggio finisce
                        self._fai |= fai
                        fai = set()
                    elif gioca:                            # lo schermo è della partita: le scelte valgono dopo
                        if "luce" in fai:
                            self._manda("brightness", {"value": self.imp["luce"]})
                    elif "tutto" in fai:                 # rifà partire lo sfondo: solo quando cambia
                        self._manda("config", self._tutto())
                        time.sleep(1.6)
                    else:
                        if "scritte" in fai:
                            self._manda("preset", self._scritte())
                        if "luce" in fai:
                            self._manda("brightness", {"value": self.imp["luce"]})
                    if time.monotonic() - dati >= 0.95 or "tutto" in fai:      # senza questi, dopo 10 secondi lo schermo torna com'era
                        dati = time.monotonic()
                        d, gradi = self.sens.leggi(), self._rpm.get("cpu", 0)
                        d["cpu"].update(temperature=gradi, temperaturePackage=gradi)
                        self._dati = d
                        self._manda("all", {**d, "fans": [{"onBoard": True, "name": v[10:], "value": self._rpm[k]} for v, k in giri.VOCI.items() if k in self._rpm]})
                    self._ascolta()
                    self.collegato, self.errore = True, ""
            except Exception as e:                       # staccato, addormentato, occupato: si riprova
                self.errore = f"{type(e).__name__}: {e}"[:120]
                self._chiudi(False)
            # al massimo 5 giri al secondo: lo schermo risponde a circa 8 messaggi al secondo
            time.sleep(0.2)
            self._sveglia.wait(0.2 if self._cs is not None or self._visita or presto else 0.8 if self.h else 1)
            self._sveglia.clear()
            if self.h is None and self.imp["attivo"] and self.trovato and not self.errore:
                cerca = 0.0

    def chiudi(self):
        atexit.unregister(self.chiudi)
        self.vivo = False
        self._sveglia.set()
        self.giro.join(4)
        self._chiudi(True)
        self.adb.ferma()
