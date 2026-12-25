"""Lo schermo del dissipatore ASUS ROG RYUO IV: sfondo, scritte, luminosità, e la vista di quello che mostra adesso.
Dentro c'è un piccolo computer Android. I comandi passano da USB (HID); i file e la vista da adb, il componente ufficiale di Google.
Protocollo studiato su github.com/FoxPodZ/ryuo-iv-screen (qui non c'è codice di quel progetto).
Regole: su adb si scrivono solo i file doku_* in /sdcard/pcMedia. Mai i comandi upgrade, transport e transported (firmware).
Un messaggio USB senza riga iniziale completa o senza intestazioni blocca lo schermo: si creano solo con messaggio()."""
import atexit
import base64
import ctypes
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
import hid                                               # qui in cima: alla chiusura di Python si libera dopo il filo di Schermo (vedi atexit)

PRODOTTO, MARCHE = 0x1C76, (0x0B05, 0x1C75)              # la marca cambia con la versione del firmware, il prodotto no
PEZZO = 1024                                             # un messaggio più lungo viene buttato via senza dirlo
CARTELLA = "/sdcard/pcMedia/"
FABBRICA = [f"RYUO_IV_HW_Info_0{i}.mp4" for i in range(1, 6)]
SCRITTE = ("", "Date&Time", "CPU Usage", "GPU Temperature", "GPU Load", "GPU Speed", "GPU Power", "Memory Utilization")
BASE = {"attivo": False, "sfondo": FABBRICA[0], "scritte": ["GPU Temperature", "CPU Usage", "Memory Utilization", "Date&Time", "", ""],
        "titoli": "#ff2036", "valori": "#ffffff", "luce": 85, "miei": [], "cs2": True, "posti": None, "fuso": "Europe/Rome"}
MIO = re.compile(r"doku_[0-9a-f]{8}\.(jpg|mp4)")
MASSIMO = 60_000_000                                     # byte per un file
QUANTI = 12


def pulisci(s):
    """Impostazioni valide qualunque cosa arrivi."""
    s = {**BASE, **(s if isinstance(s, dict) else {})}
    miei = [{"file": m["file"], "nome": str(m.get("nome") or "Il tuo sfondo")[:40], "pulito": bool(m.get("pulito"))} for m in (s["miei"] or [])
            if isinstance(m, dict) and MIO.fullmatch(str(m.get("file")))][:QUANTI]
    scritte = [x if x in SCRITTE else "" for x in (s["scritte"] if isinstance(s["scritte"], list) else BASE["scritte"])][:6]
    colore = lambda k: s[k].lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", str(s[k])) else BASE[k]
    p = s["posti"]                                       # dove cadono le sei scritte: [x, y, larghezza, altezza] per ognuna
    posti = p if isinstance(p, list) and len(p) == 6 and all(isinstance(q, list) and len(q) == 4 and all(isinstance(n, int) for n in q) for q in p) else None
    return {"attivo": bool(s["attivo"]), "cs2": bool(s["cs2"]), "posti": posti, "miei": miei, "scritte": scritte + [""] * (6 - len(scritte)),
            "sfondo": s["sfondo"] if s["sfondo"] in FABBRICA or s["sfondo"] in [m["file"] for m in miei] else FABBRICA[0],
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
    """Quello che Windows e NVIDIA dicono senza installare driver. La temperatura del processore non c'è: servirebbe un driver."""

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

    def _schermo(self):
        """Un collegamento già rivolto al dissipatore: nessun altro dispositivo Android viene mai toccato."""
        with self._apri() as s:
            self._chiedi(s, "host:devices-l")
            righe = self._tanti(s, int(self._tanti(s, 4), 16)).decode("utf-8", "replace").splitlines()
        v = [r.split()[0] for r in righe if " device " in r and re.search(r"\b(device|product):cm16\b", r)]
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

    def pixel(self):
        """La luminosità di ogni punto dello schermo, da 0 a 255."""
        b = self.esegui("screencap")
        w, h = struct.unpack("<II", b[:8])
        if not (0 < w <= 4096 and 0 < h <= 4096) or len(b) - w * h * 4 not in (12, 16):
            raise OSError("immagine dello schermo non riconosciuta")
        return np.frombuffer(b, np.uint8, offset=len(b) - w * h * 4).reshape(h, w, 4)[:, :, :3].max(axis=2)

    def metti(self, nome, dati):
        assert MIO.fullmatch(nome)
        with self._schermo() as s:
            s.settimeout(60)
            self._chiedi(s, "sync:")
            dove = f"{CARTELLA}{nome},33188".encode()    # 0644
            s.sendall(b"SEND" + struct.pack("<I", len(dove)) + dove)
            for i in range(0, len(dati), 65536):
                p = dati[i:i + 65536]
                s.sendall(b"DATA" + struct.pack("<I", len(p)) + p)
            s.sendall(b"DONE" + struct.pack("<I", int(time.time())))
            esito, n = self._tanti(s, 4), struct.unpack("<I", self._tanti(s, 4))[0]
            if esito != b"OKAY":
                raise OSError("copia: " + self._tanti(s, n).decode("utf-8", "replace")[:100])

    def togli(self, nome):
        assert MIO.fullmatch(nome)
        self.esegui(f"rm -f {CARTELLA}{nome}")

    def ci_sono(self):
        return set(self.esegui(f"ls {CARTELLA}").decode("utf-8", "replace").split())

    def ferma(self):
        """Solo se il servizio l'ho aperto io."""
        if self.mio:
            try:
                with self._chiama() as s:
                    self._chiedi(s, "host:kill")
            except OSError:
                pass


class Schermo:
    def __init__(self, imp, adb, casa):
        self.imp, self.adb, self.casa = imp, adb, casa
        self.trovato, self.collegato, self.errore, self.firmware = False, False, "", ""
        self.h, self.n, self.sens, self.vivo = None, 0, None, True
        self._prove, self.errore_cs2 = 0, ""
        self._fai, self._sveglia, self._carico = set(), threading.Event(), bytearray()
        self.lock = threading.Lock()
        self.cs2, self.disegna, self.salva = lambda: None, None, lambda: None      # dati della partita, chi disegna (la finestra), chi salva
        self._cs, self._dis = None, {"chiesto": None, "fatto": None, "file": "", "lavora": False, "quando": 0.0}
        self._vecchi = []                                # disegni non più in uso, da togliere dal dissipatore
        self.giro = threading.Thread(target=self._giro, daemon=True)
        self.giro.start()
        atexit.register(self.chiudi)                     # chiudere la libreria USB mentre il filo cerca fa cadere il programma

    # ---- quello che chiede la finestra
    def imposta(self, dati):
        with self.lock:
            nuovo = pulisci({**self.imp, **{k: v for k, v in dati.items() if k not in ("miei", "posti")}})
            cambi = {k for k in nuovo if nuovo[k] != self.imp.get(k)}
            self.imp.update(nuovo)
            if "sfondo" in cambi:
                self._fai.add("tutto")
            if cambi & {"scritte", "titoli", "valori"}:
                self._fai.add("scritte")
            if "luce" in cambi:
                self._fai.add("luce")
        self._sveglia.set()

    def vista(self):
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
            (self.casa / file).write_bytes(dati)
            (self.casa / f"{file}.mini").write_bytes(base64.b64decode(mini.split(",")[-1])[:200_000])
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            self.errore = str(e)[:120]
            return "Non riesco a copiare il file sullo schermo. Controlla che il cavo USB del dissipatore sia collegato e riprova."
        with self.lock:
            self.imp["miei"].append({"file": file, "nome": str(nome)[:40] or "Il tuo sfondo", "pulito": bool(pulito)})
        self.imposta({"sfondo": file, "attivo": True})
        return ""

    def elimina(self, file):
        if file not in [m["file"] for m in self.imp["miei"]]:
            return
        with self.lock:
            self.imp["miei"][:] = [m for m in self.imp["miei"] if m["file"] != file]
        self.imposta({"sfondo": FABBRICA[0]} if self.imp["sfondo"] == file else {})
        for f in (self.casa / file, self.casa / f"{file}.mini"):
            f.unlink(missing_ok=True)
        try:
            self.adb.togli(file)
        except (OSError, subprocess.SubprocessError):
            pass                                         # resta un file inutile sul dissipatore, nient'altro

    def mini(self):
        v = {}
        for m in self.imp["miei"]:
            f = self.casa / f"{m['file']}.mini"
            v[m["file"]] = "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode() if f.is_file() else ""
        return v

    def stato(self):
        return {**{k: v for k, v in self.imp.items() if k not in ("fuso", "posti")}, "in_cs2": self._cs is not None, "trovato": self.trovato, "collegato": self.collegato, "fabbrica": FABBRICA}

    def righe(self):
        """Per il rapporto."""
        return [f"  trovato: {'sì' if self.trovato else 'no'}, lo comanda DOKU: {'sì' if self.imp['attivo'] else 'no'}, collegato: {'sì' if self.collegato else 'no'}",
                f"  firmware: {self.firmware or 'non letto'}, messaggi: {self.n}, ultimo errore: {self.errore or 'nessuno'}",
                f"  CS2: {'sì' if self.imp['cs2'] else 'no'}, posti delle scritte: {self.imp['posti'] or 'non misurati'}, errore: {self.errore_cs2 or 'nessuno'}"]

    # ---- il filo che parla con lo schermo
    def _manda(self, risorsa, dati=None):
        self.n += 1
        if self.h.write(b"\0" + messaggio(self.n, risorsa, dati)) < 0:
            raise OSError("lo schermo non risponde")

    def _ascolta(self):
        b = bytearray()
        while p := self.h.read(PEZZO):
            b += bytes(p)
        for r in risposte(bytes(b)):
            if m := re.search(r'"firmware":\s*"([\w.\-]{1,20})"', r):
                self.firmware = m[1]

    def _scritte(self):
        i = self.imp
        pulito = any(m["file"] == i["sfondo"] and m.get("pulito") for m in i["miei"])
        return {"id": "Customization", "sysinfoDisplay": [""] * 6 if pulito else i["scritte"],
                "settings": {"titleColor": i["titoli"], "contentColor": i["valori"], "filter": {"value": None, "opacity": 100}, "badges": []}}

    # ---- CS2: un disegno fisso (logo, mappa, punteggio) e sei scritte che cambiano dal vivo.
    # Il nome dopo "Fan Speed " è testo libero. Il numero sotto avrebbe sempre "RPM": lo rendo trasparente.
    # Cambiare disegno fa ripartire lo sfondo (un secondo e mezzo): succede solo quando cambiano punteggio, mappa o squadra.
    def _scritte_cs2(self, testi, colore):
        return {"id": "Customization", "sysinfoDisplay": [f"Fan Speed {t}" if t else "" for t in testi],
                "settings": {"titleColor": colore, "contentColor": "#00000000", "filter": {"value": None, "opacity": 100}, "badges": []}}

    def _tutto_cs2(self, file, testi, colore):
        t = self._tutto()
        t["waterBlockScreen"]["id"].update({**self._scritte_cs2(testi, colore), "media": [file]})
        return t

    def _nuovo_disegno(self, cosa):
        """Disegna e copia sullo schermo. Restituisce il nome del file: sempre nuovo, perché lo schermo ricorda i vecchi."""
        b = base64.b64decode(str(self.disegna(cosa)).split(",")[-1])
        if b[:3] != b"\xff\xd8\xff":
            raise OSError("disegno non riuscito")
        file = f"doku_{uuid.uuid4().hex[:8]}.jpg"
        self.adb.metti(file, b)
        return file

    def _lavora(self, cosa):
        """In un filo a parte: lo schermo non deve restare senza notizie mentre si disegna e si copia."""
        d = self._dis
        try:
            file = self._nuovo_disegno(cosa)
            if d["file"]:
                self._vecchi.append(d["file"])
            d["file"], d["fatto"] = file, cosa
            for v in self._vecchi[:-1]:                  # l'ultimo potrebbe essere ancora sullo schermo
                self.adb.togli(v)
                self._vecchi.remove(v)
        except Exception as e:                           # niente disegno: restano le scritte sullo sfondo di prima
            self.errore_cs2 = f"{type(e).__name__}: {e}"[:120]
        d["quando"], d["lavora"] = time.monotonic(), False

    def _aspetta(self, s):
        """Aspetta senza far cadere il collegamento."""
        fine = time.monotonic() + s
        while (resta := fine - time.monotonic()) > 0:
            self._manda("all", self.sens.leggi())
            self._ascolta()
            time.sleep(min(0.9, resta))

    def _misura(self):
        """Una volta sola: accende le scritte una per una su sfondo nero e guarda dove cadono."""
        nero = self._nuovo_disegno({"nero": True})
        try:
            posti, vuote = [], [""] * 6
            self._manda("config", self._tutto_cs2(nero, vuote, "#ffffff"))
            time.sleep(1.6)
            self._aspetta(1.5)
            base = self.adb.pixel().astype(np.int16)
            for i in range(6):
                self._manda("preset", self._scritte_cs2([("ARMATURA 1000" if j == i else "") for j in range(6)], "#ffffff"))
                self._aspetta(0.6)
                y, x = np.nonzero(self.adb.pixel().astype(np.int16) - base > 90)
                if len(x) < 200:
                    raise OSError(f"scritta {i + 1} non vista")
                posti.append([int(x.min()), int(y.min()), int(x.max() - x.min()) + 1, int(y.max() - y.min()) + 1])
            if len({(p[0] // 20, p[1] // 20) for p in posti}) < 6:
                raise OSError("scritte sovrapposte")
            self.imp["posti"] = posti
            self.salva()
        finally:
            self._vecchi.append(nero)

    def _giro_cs2(self):
        """Un giro in modalità CS2. Falso se non si è in partita."""
        v = self.cs2() if self.imp["cs2"] and self.disegna else None
        if v is None:
            if self._cs is not None:                     # partita finita: torna lo sfondo scelto
                self._cs = None
                self._fai.add("tutto")
            return False
        cosa, testi, allarme = v
        d, ora = self._dis, time.monotonic()
        if self._cs is None:
            d.update(fatto=None, quando=0.0)
            self._cs = {"testi": None, "file": None}
            if self.imp["posti"] is None and self._prove < 2:
                self._prove += 1
                try:
                    self._misura()
                except (OSError, ValueError, subprocess.SubprocessError) as e:
                    self.errore_cs2 = f"misura: {e}"[:120]
        cosa = {**cosa, "posti": self.imp["posti"]}
        if cosa != d["fatto"] and not d["lavora"] and ora - d["quando"] > 5:
            d["lavora"] = True
            threading.Thread(target=self._lavora, args=(cosa,), daemon=True).start()
        colore = "#ff5a66" if allarme else "#ffffff"
        if d["lavora"] and self._cs["file"] is None:     # il primo disegno sta arrivando
            return True
        file = d["file"] if d["fatto"] else self._cs["file"] or self.imp["sfondo"]
        if file != self._cs["file"]:
            self._cs.update(file=file, testi=(testi, colore))
            self._manda("config", self._tutto_cs2(file, testi, colore))
            time.sleep(1.6)
        elif (testi, colore) != self._cs["testi"]:
            self._cs["testi"] = (testi, colore)
            self._manda("preset", self._scritte_cs2(testi, colore))
        return True

    def _tutto(self):
        i = self.imp
        return {"temperature": "Celsius", "waterBlockScreen": {"enable": True, "displayInSleep": True, "brightness": i["luce"], "id": {
            **self._scritte(), "screenMode": "Full Screen", "playMode": "Single", "media": [i["sfondo"]], "timeZone": i["fuso"]}},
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
        """Disegni di CS2 rimasti da una chiusura brusca."""
        try:
            for f in self.adb.ci_sono():
                if MIO.fullmatch(f) and f.endswith(".jpg") and f not in [m["file"] for m in self.imp["miei"]] and f != self._dis["file"]:
                    self.adb.togli(f)
        except (OSError, subprocess.SubprocessError):
            pass

    def _chiudi(self, saluta):
        self._cs = None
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
        cerca, dati = 0.0, 0.0
        while self.vivo:
            try:
                ora = time.monotonic()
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
                            self._fai, self._cs = {"tutto"}, None
                            self._togli_orfani()
                elif not self.imp["attivo"]:
                    self._chiudi(True)
                gioca = bool(self.h) and self._giro_cs2()
                if self.h:
                    with self.lock:
                        fai, self._fai = self._fai, set()
                    if gioca:                            # lo schermo è della partita: le scelte valgono dopo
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
                        self._manda("all", self.sens.leggi())
                    self._ascolta()
                    self.collegato, self.errore = True, ""
            except Exception as e:                       # staccato, addormentato, occupato: si riprova
                self.errore = f"{type(e).__name__}: {e}"[:120]
                self._chiudi(False)
            # al massimo 5 giri al secondo: lo schermo risponde a circa 8 messaggi al secondo
            time.sleep(0.2)
            self._sveglia.wait(0.2 if self._cs is not None else 0.8 if self.h else 1)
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
