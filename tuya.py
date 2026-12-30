"""Strisce LED Wi-Fi Tuya (app Smart Life / Tuya Smart), comandate in rete locale con tinytuya.
I colori passano SOLO dal comando "musica" (DP 28), fatto per il tempo reale: l'app di Tuya lo manda ogni 300 ms. Mai usare il colore normale
(DP 24) a tempo con le scene: è un'impostazione che la striscia può salvare in memoria ogni volta.
Le strisce "calme" (quella di Ale, prova del 30/12/2026: senza DP 22, con 53 e 101) accettano la modalità musica ma ignorano il DP 28 e cambiano solo
col DP 24: a loro va un colore fermo, mandato solo quando cambia la scena.
La chiave della striscia resta su questo PC, cifrata da Windows: non va mai in stato(), nel rapporto, nei messaggi o nel repository."""
import base64
import colorsys
import ctypes
import ipaddress
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes

RITMO = 0.3                                              # secondi tra un colore e l'altro, come l'app di Tuya
CHIAVE_KO = {"900", "904", "914"}                        # come tinytuya dice che non riesce a leggere la risposta
VERSIONI = ("3.3", "3.4", "3.5")
_esito = "mai fatta"                                     # l'ultima ricerca, per il rapporto: solo quanti, mai chi
_cerco = threading.Lock()                                # la ricerca usa porte fisse: una alla volta


class Guaio(Exception):
    """Il testo è per l'utente."""


class _Blob(ctypes.Structure):
    _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(nome, dati):
    buf, fuori = ctypes.create_string_buffer(dati, len(dati)), _Blob()
    dentro = _Blob(len(dati), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    if not getattr(ctypes.windll.crypt32, nome)(ctypes.byref(dentro), None, None, None, None, 1, ctypes.byref(fuori)):
        raise OSError("DPAPI")
    try:
        return ctypes.string_at(fuori.p, fuori.n)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(fuori.p, ctypes.c_void_p))


def cifra(chiave):
    """Solo questo utente di Windows, su questo PC, la può rileggere."""
    return base64.b64encode(_dpapi("CryptProtectData", chiave.encode())).decode()


def decifra(testo):
    return _dpapi("CryptUnprotectData", base64.b64decode(testo)).decode()


def pulisci(d):
    """Le strisce salvate nel file delle impostazioni."""
    return {k: {c: str(v.get(c) or "")[:n] for c, n in (("nome", 40), ("ip", 40), ("versione", 5), ("chiave", 2000))}
            for k, v in (d.items() if isinstance(d, dict) else ()) if isinstance(v, dict) and v.get("chiave")}


def cerca(solo=None, secondi=8):
    """I dispositivi Tuya in rete (non solo luci): {id: {"ip", "versione"}}. La chiave non si vede da qui."""
    from tinytuya import scanner
    with _cerco:
        try:
            v = scanner.devices(verbose=False, scantime=secondi, color=False, poll=False, byID=True, wantids=[solo] if solo else None)
        except OSError:
            raise Guaio("Un altro programma sta già cercando i dispositivi Tuya. Chiudilo e riprova.") from None
    return {k: {"ip": str(d.get("ip") or ""), "versione": str(d.get("version") or "3.3")} for k, d in v.items() if d.get("ip")}


def porte(reti=None):
    """Gli indirizzi della rete di casa dove risponde la porta dei Tuya. Serve quando il firewall di Windows blocca gli annunci
    che aspetta cerca(): qui è DOKU a chiamare. L'identificativo del dispositivo però da qui non si sa."""
    if reti is None:
        miei = {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
        reti = sorted({ipaddress.ip_network(f"{ip}/24", False) for ip in miei if ipaddress.ip_address(ip).is_private and not ip.startswith(("127.", "169.254."))})[:4]

    def prova(ip):
        try:
            socket.create_connection((ip, 6668), 0.8).close()
            return ip
        except OSError:
            return None
    with ThreadPoolExecutor(64) as p:
        return [ip for ip in p.map(prova, [str(h) for r in reti for h in ipaddress.ip_network(r).hosts()]) if ip]


def cerca_tutto(noti=()):
    """Le due ricerche insieme: (quelli che si annunciano, gli indirizzi di quelli che rispondono e basta). noti = indirizzi già collegati."""
    global _esito
    with ThreadPoolExecutor(1) as p:
        altre = p.submit(porte)
        errore, v = None, {}
        try:
            v = cerca()
        except Guaio as e:
            errore = e
        muti = [ip for ip in altre.result() if ip not in {d["ip"] for d in v.values()} and ip not in noti]
    _esito = f"{len(v)} si annunciano, {len(muti)} rispondono e basta" + (", porte degli annunci occupate" if errore else "")
    if errore and not muti:
        raise errore
    return v, muti


CALMA = 1.0                                              # strisce calme: mai più di un colore al secondo


def comando(rgb):
    """Un colore per il DP 28: 1 = ci arriva sfumando, poi tinta 0-360, saturazione e luce 0-1000, e il bianco spento."""
    h, s, v = colorsys.rgb_to_hsv(*(max(0, min(255, int(x))) / 255 for x in rgb))
    return f"1{int(h * 360):04x}{int(s * 1000):04x}{int(v * 1000):04x}00000000"


class Striscia(threading.Thread):
    """Parla con una striscia in un filo suo: se il Wi-Fi rallenta, le altre luci non aspettano."""

    def __init__(self, id, chiave, ip="", versione="", trovata=None):
        super().__init__(daemon=True)
        self.id, self._chiave, self.ip, self.versione, self.trovata = id, chiave, ip, versione, trovata
        self.pronta, self.stato, self.ko = False, "Mi collego…", False      # ko: inutile riprovare
        self.calma = False                               # vero: solo colori fermi, vedi in cima
        self.provata = threading.Event()
        self._voglio, self._basta, self._rifai, self._spegni = None, threading.Event(), False, False
        self._d, self._prima = None, None

    def __repr__(self):
        return "<Striscia>"                              # mai la chiave

    def colors(self, rgb):
        self._voglio = rgb[0]

    def riparti(self):
        self._rifai = True

    def ferma(self, spegni=False):
        """Rimette la striscia com'era, o la spegne."""
        self._spegni = spegni
        self._basta.set()
        if self.is_alive():
            self.join(3)

    def _collega(self):
        import tinytuya
        for v in (self.versione,) if self.versione else VERSIONI:      # se non si è annunciata, la versione si trova provando: una volta sola
            d = tinytuya.BulbDevice(self.id, self.ip, self._chiave, version=float(v), connection_timeout=3, persist=True)
            d.set_socketRetryLimit(1)
            d.set_sendRetryLimit(1)
            r = d.status() or {}
            if not r.get("Err") and r.get("dps"):
                break
            d.close()
            if r.get("Err") in ("901", "905"):           # non risponde nessuno
                raise Guaio("rete")
        else:
            raise Guaio("chiave" if not self.versione or r.get("Err") in CHIAVE_KO else "rete")
        if v != self.versione:
            self.versione = v
            if self.trovata:
                self.trovata(self)
        dps = r.get("dps") or {}
        if not {"20", "21", "24"} <= dps.keys():
            d.close()
            raise Guaio("tipo")
        self.calma = "22" not in dps
        if self._prima is None:
            self._prima = {k: dps[k] for k in (("20", "24", "21") if self.calma else ("20", "21"))}
        if self.calma:
            d.set_multiple_values({"20": True, "21": "colour"})
            self._d = d
            return
        d.set_multiple_values({"20": True, "21": "music"})
        time.sleep(0.2)
        r = (d.status() or {}).get("dps") or {}
        if r.get("21") not in (None, "music"):
            d.set_multiple_values(self._prima)
            d.close()
            raise Guaio("tipo")
        self._d = d

    def _svuota(self):
        """Butta le risposte: se si accumulano, dopo un po' la striscia si blocca. False = ha chiuso il collegamento."""
        s = self._d.socket
        if s is None:
            return False
        attesa = s.gettimeout()
        try:
            s.setblocking(False)
            while True:
                if not s.recv(4096):
                    return False
        except BlockingIOError:
            return True
        except OSError:
            return False
        finally:
            try:
                s.settimeout(attesa)
            except OSError:
                pass

    def run(self):
        from_ip = bool(self.ip)
        while not self._basta.is_set():
            try:
                if not from_ip:
                    v = cerca(self.id).get(self.id)
                    if not v:
                        raise Guaio("rete")
                    if (v["ip"], v["versione"]) != (self.ip, self.versione):
                        self.ip, self.versione = v["ip"], v["versione"]
                        if self.trovata:
                            self.trovata(self)
                self._collega()
                self.pronta, self.stato, from_ip = True, "", True
                self.provata.set()
                self._manda()
            except Guaio as e:
                from_ip = not from_ip and bool(self.ip)  # la volta dopo: prima l'indirizzo che so, poi lo ricerco
                causa = str(e)
                if causa == "tipo" or causa == "chiave" and not self.pronta:      # con una chiave sbagliata non si insiste: la striscia si può bloccare
                    self.ko = True
                    self.stato = "Questa striscia non ha i comandi che servono a DOKU. Manda il rapporto ad Andrea." if causa == "tipo" else "Chiave o Device ID non sono giusti: ricontrollali. Se la striscia è stata riassociata all'app, la chiave è cambiata."
                    break
                self.stato = "Non la trovo in rete: controlla che sia accesa e collegata allo stesso router del PC. Riprovo da solo."
            except Exception as e:
                self.stato = f"Il collegamento è caduto ({type(e).__name__}). Riprovo da solo."
            self.provata.set()
            self._basta.wait(10 if self.stato else 1)
        self.provata.set()
        self._chiudi()

    def _manda_calma(self):
        """Un colore solo quando cambia e si è fermato: né le dissolvenze né un cursore trascinato devono riempire la memoria della striscia."""
        ultimo, visto, quando, vivo = None, None, 0.0, time.monotonic()
        while not self._basta.wait(RITMO):
            if self._rifai or not self._svuota():
                self._rifai = False
                self._d.close()
                return
            m, c = time.monotonic(), self._voglio and comando(self._voglio)[1:13]
            fermo, visto = c == visto, c
            r = None
            if c and fermo and c != ultimo and m - quando >= CALMA:
                buio = int(c[8:], 16) < 10               # sotto 10 non scende: la spengo
                r = self._d.set_multiple_values({"20": False} if buio else {"20": True, "21": "colour", "24": c}, nowait=True)
                ultimo, quando, vivo = c, m, m
            elif m - vivo > 5:                           # tiene vivo il collegamento senza scrivere niente
                r, vivo = self._d.heartbeat(nowait=True), m
            if r and r.get("Err"):
                self._d.close()
                raise Guaio("rete")

    def _manda(self):
        if self.calma:
            return self._manda_calma()
        ultimo, quando = None, 0.0
        while not self._basta.wait(RITMO):
            if self._rifai or not self._svuota():
                self._rifai = False
                self._d.close()
                return
            c, m = self._voglio, time.monotonic()
            if c is None:
                continue
            c = comando(c)
            if c != ultimo or m - quando > 5:            # ogni 5 secondi lo ripete: tiene vivo il collegamento
                r = self._d.set_value("28", c, nowait=True)
                if r and r.get("Err"):
                    self._d.close()
                    raise Guaio("rete")
                ultimo, quando = c, m

    def _chiudi(self):
        if self._d and self._prima:
            try:
                self._d.set_multiple_values({**self._prima, **({"20": False} if self._spegni else {})}, nowait=True)
                time.sleep(0.1)
                self._d.close()
            except Exception:
                pass
