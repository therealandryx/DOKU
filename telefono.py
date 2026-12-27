"""DOKU comandato dal telefono (l'app Android in telefono/), in casa e da fuori.

In casa: il telefono dice il suo indirizzo e DOKU si collega a lui sulla rete di casa. Così Windows non deve aprire nessuna porta.
Da fuori: i comandi passano da ntfy.sh, un servizio pubblico. In tutti e due i casi sono cifrati (AES-256-GCM) con un segreto che nasce qui
e che hanno solo i telefoni collegati: chi sta in mezzo non può leggerli né mandarne. Un comando già usato non vale una seconda volta.
Spento finché l'utente non collega un telefono. Dal telefono si può fare solo quello che c'è in COMANDI (doku.py), niente altro del PC.
La stessa busta è scritta in telefono/Filo.java: vanno cambiate insieme."""
import base64
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import socket
import struct
import threading
import time
import urllib.error
import urllib.request
import zlib

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SITO = "https://ntfy.sh"
LETTERE = "ABCDEFGHJKMNPQRSTVWXYZ23456789"      # senza quelle che si confondono
MINUTI = 10                                    # quanto vale il codice per collegare un telefono
APP = 1                                        # la versione dell'app in telefono/DOKU.apk: se quella sul telefono è più vecchia, glielo dice
MASSIMO = 4000                                 # caratteri: ntfy ne accetta 4096


def valido(s):
    return isinstance(s, str) and bool(re.fullmatch(r"[0-9a-f]{40}", s))


def da_codice(codice):
    """Il segreto provvisorio che esce dal codice scritto sul telefono. Lento apposta: non si va a tentativi."""
    c = re.sub(r"[^A-Z0-9]", "", str(codice).upper())
    return hashlib.pbkdf2_hmac("sha256", c.encode(), b"doku-abbina-1", 200_000, 20).hex()


def _chiave(segreto, uso):
    return hmac.new(bytes.fromhex(segreto), b"doku-telefono-1 " + uso.encode(), hashlib.sha256).digest()


def canale(segreto, verso):
    return "doku" + _chiave(segreto, "canale " + verso).hex()[:40]


def chiudi(segreto, verso, d):
    n = secrets.token_bytes(12)
    return n + AESGCM(_chiave(segreto, "cifra " + verso)).encrypt(n, zlib.compress(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode(), 9), None)


def apri(segreto, verso, b):
    """Il contenuto, o None se non viene da chi ha il segreto."""
    try:
        z = zlib.decompressobj()
        d = json.loads(z.decompress(AESGCM(_chiave(segreto, "cifra " + verso)).decrypt(b[:12], b[12:], None), 262144))
        return d if isinstance(d, dict) else None
    except (InvalidTag, ValueError, zlib.error):
        return None


def di_casa(x):
    """(indirizzo, porta) se è un indirizzo della rete di casa."""
    m = re.fullmatch(r"(\d{1,3}(?:\.\d{1,3}){3}):(\d{4,5})", str(x))
    try:
        ip = ipaddress.IPv4Address(m[1]) if m else None
    except ValueError:
        return None
    return (str(ip), int(m[2])) if ip and ip.is_private and not ip.is_loopback and not ip.is_link_local and not ip.is_unspecified and int(m[2]) < 65536 else None


class Telefono:
    """fai(comando, valore) esegue; riassunto(quanto) dà lo stato, più corto se quanto è più piccolo; ricorda(segreto) lo salva."""

    def __init__(self, segreto, fai, riassunto, ricorda):
        self.segreto, self.fai, self.riassunto, self.ricorda = segreto if valido(segreto) else "", fai, riassunto, ricorda
        self.sessione = secrets.token_hex(8)             # cambia a ogni avvio: i comandi di prima non valgono più
        self.collegato, self.errore, self.visto = False, "", 0.0
        self.codice, self._provv, self._scade, self.unito = "", "", 0.0, False
        self._ultimi, self._case, self._lock, self._esegue, self._giro = {}, {}, threading.Lock(), threading.Lock(), 0
        self._parti()

    # ---------- collegare e scollegare ----------
    def abbina(self):
        """Un codice nuovo da scrivere sul telefono."""
        if not self.segreto:
            self.segreto = secrets.token_hex(20)
            self.ricorda(self.segreto)
        c = "".join(secrets.choice(LETTERE) for _ in range(10))
        self.codice, self._provv, self._scade, self.unito = f"{c[:5]}-{c[5:]}", da_codice(c), time.monotonic() + MINUTI * 60, False
        self._parti()

    def smetti(self):
        """Il codice non vale più. Chi è già collegato resta."""
        self.codice = self._provv = ""

    def scollega(self):
        """Tutti i telefoni: il segreto si butta via."""
        self.smetti()
        self.segreto, self.unito, self.visto = "", False, 0.0
        self.ricorda("")
        self._parti()
        case, self._case = self._case, {}
        for s in case.values():
            self._via(s)

    def stato(self):
        """Senza il segreto. Il codice sì: serve a chi sta davanti al PC."""
        if self.codice and time.monotonic() > self._scade:
            self.smetti()
        return {"attivo": bool(self.segreto), "collegato": self.collegato, "codice": self.codice, "unito": self.unito, "casa": len(self._case),
                "visto": self.visto > 0 and time.monotonic() - self.visto < 90, "errore": "" if self.collegato else self.errore}

    # ---------- da fuori: ntfy.sh ----------
    def _parti(self):
        self._giro += 1
        self.collegato = False
        if self.segreto:
            threading.Thread(target=self._ascolta, args=(self._giro,), daemon=True).start()

    def _ascolta(self, giro):
        while giro == self._giro and self.segreto:
            try:
                canali = [canale(self.segreto, "su")] + ([canale(self._provv, "su")] if self._provv else [])
                with urllib.request.urlopen(f"{SITO}/{','.join(canali)}/json", timeout=100) as r:
                    while giro == self._giro and (riga := r.readline(20000)):
                        self.collegato, self.errore = True, ""
                        m = json.loads(riga)
                        if m.get("event") == "message" and giro == self._giro:
                            try:
                                self._da_ntfy(m)
                            except (OSError, ValueError, TypeError) as e:
                                self.errore = f"{type(e).__name__}: {e}"[:120]
            except Exception as e:                       # senza internet: si riprova
                if giro == self._giro:
                    self.errore = f"{type(e).__name__}: {e}"[:120]
            if giro == self._giro:
                self.collegato = False
                time.sleep(5)

    def _da_ntfy(self, m):
        b = base64.b64decode(str(m.get("message", "")), validate=True)
        d = apri(self.segreto, "su", b)
        if d is not None:
            self.unisci(d)
            time.sleep(0.15)                             # il tempo che lo stato si aggiorni
            return self._manda(self.segreto, self._risposta(d, MASSIMO))
        if self._provv and time.monotonic() < self._scade and apri(self._provv, "su", b):
            self._manda(self._provv, chiudi(self._provv, "giu", {"segreto": self.segreto}))

    @staticmethod
    def _manda(segreto, busta):
        q = urllib.request.Request(f"{SITO}/{canale(segreto, 'giu')}", base64.b64encode(busta), {"Cache": "no", "Firebase": "no"})
        urllib.request.urlopen(q, timeout=10).close()

    # ---------- quello che chiede il telefono ----------
    def unisci(self, d):
        """Un messaggio col segreto giusto: esegue i comandi nuovi, e se il telefono è in casa si collega a lui."""
        self.visto = time.monotonic()
        if self.codice and d.get("nuovo") is True:       # il telefono nuovo ha già il segreto: il codice non serve più
            self.smetti()
            self.unito = True
        f, n, c = str(d.get("f"))[:16], d.get("n"), d.get("c")
        with self._esegue:
            if isinstance(c, list) and d.get("s") == self.sessione and type(n) is int and n > self._ultimi.get(f, 0):
                self._ultimi = {**dict(list(self._ultimi.items())[-20:]), f: n}
                for x in c[:20]:
                    try:
                        self.fai(str(x[0]), x[1])
                    except Exception as e:               # un comando sbagliato non deve fermare gli altri
                        self.errore = f"{type(e).__name__}: {e}"[:120]
        for x in (d.get("ip") if isinstance(d.get("ip"), list) else [])[:4]:
            dove = di_casa(x)
            if dove and dove not in self._case and len(self._case) < 6:
                threading.Thread(target=self._casa, args=(dove, f), daemon=True).start()

    def _risposta(self, d, massimo=0):
        f = str(d.get("f"))[:16]
        for quanto in (40, 15, 5, 0):
            b = chiudi(self.segreto, "giu", {"s": self.sessione, "f": f, "ok": self._ultimi.get(f, 0), "stato": self.riassunto(quanto)})
            if not massimo or len(b) * 4 / 3 + 4 <= massimo:
                break
        return b

    # ---------- in casa: DOKU chiama il telefono ----------
    def _casa(self, dove, f):
        segreto = self.segreto
        try:
            s = self._chiama(dove)
        except OSError:                                  # è fuori casa, o su un'altra rete
            return
        with self._lock:
            if dove in self._case or segreto != self.segreto:
                return s.close()
            self._case[dove] = s
        try:
            s.settimeout(45)                             # il telefono dà un segno di vita ogni 15 secondi
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=self._racconta, args=(dove, s, f), daemon=True).start()
            leggi = s.makefile("rb")
            while segreto == self.segreto and len(t := leggi.read(4)) == 4 and 28 < (n := struct.unpack(">I", t)[0]) < 65536:
                d = apri(segreto, "su", leggi.read(n))
                if d is None:
                    break
                d.pop("ip", None)
                self.unisci(d)
        except OSError:
            pass
        finally:
            if self._case.get(dove) is s:
                del self._case[dove]
            self._via(s)

    @staticmethod
    def _chiama(dove):
        return socket.create_connection(dove, 2)

    def _racconta(self, dove, s, f):
        """Lo stato al telefono, appena cambia."""
        prima, quando = None, 0.0
        while self._case.get(dove) is s:
            try:
                ora = (self.riassunto(40), self._ultimi.get(f, 0))
                if ora != prima or time.monotonic() - quando > 10:
                    b = self._risposta({"f": f})
                    s.sendall(struct.pack(">I", len(b)) + b)
                    prima, quando = ora, time.monotonic()
            except OSError:
                return self._via(s)
            time.sleep(0.2)

    @staticmethod
    def _via(s):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        s.close()
