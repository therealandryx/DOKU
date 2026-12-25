"""I messaggi e le GIF che arrivano dal programma di Andrea (Andryx Live Studio) e si vedono sul dissipatore per 10 secondi.
Passano da ntfy.sh, un servizio pubblico, o arrivano dal PC di Andrea e da lì passa solo l'indirizzo: in tutti e due i casi sono cifrati, e chi non ha il codice non può né leggerli né mandarne.
Il codice nasce qui e arriva ad Andrea con un annuncio che solo il suo programma sa aprire (ANDREA è la sua chiave pubblica).
È una sorpresa: la finestra non ne parla finché non arriva il primo messaggio. Da lì in poi c'è il pulsante per spegnerli, e deve restare.
Si collega solo se c'è il dissipatore. Dal PC non esce altro che l'annuncio e se il messaggio si è visto (con quanto i colori dello schermo somigliano a quelli del messaggio, mai la foto). Mai il codice in stato(), nel rapporto o nel repository.
La stessa busta è scritta anche in gta6-leds/messaggi.py: vanno cambiate insieme."""
import base64
import hashlib
import hmac
import json
import re
import secrets
import ssl
import threading
import time
import urllib.request

import certifi
import numpy as np

SITO = "https://ntfy.sh"
ANDREA = int(
    "8e7d8595e1e25adba84c3080e1da5f3b5da5a05e49044a92987df366ed6cc1d3179ff511996a2fddc49e62e606fc7ee2317d1863df929b9eb2264dd29de3a1b7"
    "62a57186f42250ea66c6284db7de3454322c9225faeb1b6e202504f2488406d207113d7b3eb486afd76c7dd685a681f4de263adf2621e2f38d760d5378f9b011"
    "d01333552d370127f7eeb9f1131ba936c1ef1599a298f96ae1a297389e2a3b3e4d1198e006ab2980ee1bd588cdeac301f7538885bbc1702e199a33c5cd2752b2"
    "e14a4863064ebca081d9d36a52807e9eb80c2c865cb012037eb64da7a9a5f813eeb5fd44e67bb0a29d33c6f41eb0e8231971e0e70cf242ee3fa79de548bd7aed", 16)
ANNUNCI = "doku" + hashlib.sha256(b"annunci" + ANDREA.to_bytes(256, "big")).hexdigest()[:40]
DIRETTO = re.compile(r"https://[a-z0-9\-]+\.trycloudflare\.com/[\w\-]{20,64}")      # il PC di Andrea, con un indirizzo che dura un minuto
MASSIMO_DIRETTO = 12_000_000
MASSIMO = 2_100_000                                      # byte: il servizio ne accetta circa 2 milioni


def codice_nuovo():
    return base64.b32encode(secrets.token_bytes(20)).decode()          # 32 lettere e numeri


def valido(c):
    try:
        return isinstance(c, str) and len(c) == 32 and len(base64.b32decode(c)) == 20
    except ValueError:
        return False


# ---------- la busta: SHAKE-256 come cifrario a flusso, poi HMAC-SHA256 ----------
def _chiave(codice, uso):
    return hmac.new(base64.b32decode(codice), b"doku-posta-1 " + uso.encode(), hashlib.sha256).digest()


def canale(codice, verso):
    return "doku" + _chiave(codice, "canale " + verso).hex()[:40]


def _mischia(chiave, n, dati):
    flusso = hashlib.shake_256(chiave + n).digest(len(dati))
    return (int.from_bytes(dati, "big") ^ int.from_bytes(flusso, "big")).to_bytes(len(dati), "big")


def chiudi(codice, verso, dati):
    n = secrets.token_bytes(24)
    c = n + _mischia(_chiave(codice, "cifra " + verso), n, dati)
    return c + hmac.new(_chiave(codice, "firma " + verso), c, hashlib.sha256).digest()


def apri(codice, verso, busta):
    """I dati, o None se la busta non è di chi ha il codice."""
    c, firma = busta[:-32], busta[-32:]
    if len(busta) < 56 or not hmac.compare_digest(firma, hmac.new(_chiave(codice, "firma " + verso), c, hashlib.sha256).digest()):
        return None
    return _mischia(_chiave(codice, "cifra " + verso), c[:24], c[24:])


def annuncio(codice, n=ANDREA):
    """Il codice, chiuso in modo che lo apra solo chi ha la chiave privata (RSA-KEM)."""
    r = secrets.randbelow(n - 2) + 2
    k = base64.b32encode(hashlib.sha256(r.to_bytes(256, "big")).digest()[:20]).decode()
    return base64.b64encode(pow(r, 65537, n).to_bytes(256, "big") + chiudi(k, "annuncio", codice.encode()))


def pulisci(d):
    d = d if isinstance(d, dict) else {}
    si = d.get("attiva") is not False
    return {"attiva": si, "vista": d.get("vista") is True, "codice": d["codice"] if valido(d.get("codice")) else codice_nuovo() if si else ""}


class Posta:
    """Ascolta finché c'è un codice e il dissipatore è collegato. mostra(video) lo mette sul dissipatore e dice com'è andata."""

    def __init__(self, codice, mostra, pronto, primo, annuncia=True, misure=lambda: ""):
        self.codice, self.mostra, self.pronto, self.primo, self.annuncia, self.misure = codice, mostra, pronto, primo, annuncia, misure
        self._detto = 0.0
        self.collegata, self.errore, self.arrivati, self._visti = False, "", 0, []
        self._giro = 0
        self._parti()

    def cambia(self, codice):
        self.codice, self._detto = codice, 0.0
        self._parti()

    def _parti(self):
        self._giro += 1                                  # il filo di prima butta via quello che arriva, e si ferma da solo entro 45 secondi
        self.collegata = False
        if valido(self.codice):
            threading.Thread(target=self._ascolta, args=(self._giro, self.codice), daemon=True).start()

    def ferma(self):
        self.cambia("")

    def _ascolta(self, giro, codice):
        while giro == self._giro:
            if not self.pronto():
                time.sleep(2)
                continue
            try:
                self._annuncia(codice)
                # quelli dell'ultimo minuto si recuperano: la linea può cadere proprio mentre ne arriva uno
                r = urllib.request.urlopen(f"{SITO}/{canale(codice, 'video')}/json?since=60s", timeout=100)      # ogni 45 secondi arriva un segno di vita
                with r:
                    if giro != self._giro:
                        return
                    self.collegata, self.errore = True, ""
                    while giro == self._giro and (riga := r.readline(20000)):
                        self._annuncia(codice)
                        m = json.loads(riga)
                        if m.get("event") == "message":
                            self._arrivato(giro, codice, m)
            except Exception as e:                       # senza internet, servizio fermo: si riprova
                if giro == self._giro:
                    self.errore = f"{type(e).__name__}: {e}"[:120]
            if giro == self._giro:
                self.collegata = False
                time.sleep(10)

    def _annuncia(self, codice):
        """A ogni avvio e ogni 6 ore: ntfy tiene i messaggi per 12."""
        if self.annuncia and (not self._detto or time.monotonic() - self._detto > 6 * 3600):
            urllib.request.urlopen(urllib.request.Request(f"{SITO}/{ANNUNCI}", annuncio(codice, ANDREA)), timeout=10).close()
            self._detto = time.monotonic()

    def _arrivato(self, giro, codice, m):
        url = str((m.get("attachment") or {}).get("url", ""))
        if giro != self._giro or m.get("id") in self._visti:
            return
        self._visti = [*self._visti[-50:], m.get("id")]
        if url.startswith(SITO + "/file/"):
            with urllib.request.urlopen(url, timeout=30) as r:
                busta = r.read(MASSIMO + 1)
            dati = apri(codice, "video", busta) if len(busta) <= MASSIMO else None
        else:
            busta = self._dal_pc(codice, m)
            dati = apri(codice, "video", busta) if busta else None
        if dati is None or busta[:24] in self._visti:    # non è di Andrea, oppure è una copia di uno già visto
            return
        self._visti.append(busta[:24])
        testa, video = dati.split(b"\n", 1)
        self.arrivati += 1
        testa = json.loads(testa)
        if testa["id"] in self._visti:                   # lo stesso messaggio, arrivato per tutte e due le strade
            return
        self._visti.append(testa["id"])
        id, imp = testa["id"], bytes.fromhex(str(testa.get("impronta") or ""))
        imp = np.frombuffer(imp, np.uint8).reshape(6, 12, 3).astype(float) if len(imp) == 216 else None
        self._rispondi(codice, id, "arrivato")
        esito = self.mostra(video, impronta=imp) if giro == self._giro else "spento"
        if esito not in ("spento", "errore"):
            self.primo()
        self._rispondi(codice, id, esito, self.misure())

    def _dal_pc(self, codice, m):
        """La busta presa direttamente dal PC di Andrea, o None. Se non riesce lo dice, e lui la rimanda da ntfy.sh."""
        try:
            d = json.loads(apri(codice, "link", base64.b64decode(str(m.get("message", "")), validate=True)) or b"{}")
        except ValueError:
            return None
        id, url = str(d.get("id", "")), str(d.get("url", ""))
        if not DIRETTO.fullmatch(url) or id in self._visti:
            return None
        self._rispondi(codice, id, "scarico")
        fine, sicuro = time.monotonic() + 35, ssl.create_default_context()
        sicuro.load_verify_locations(certifi.where())    # Windows non ha sempre tutti i certificati
        while time.monotonic() < fine:
            try:
                q = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(q, timeout=10, context=sicuro if url.startswith("https:") else None) as r:
                    b = bytearray()
                    while p := r.read(65536):
                        b += p
                        if len(b) > MASSIMO_DIRETTO or time.monotonic() > fine:
                            raise ValueError("troppo grande o troppo lento")
                return bytes(b)
            except ValueError:
                break
            except OSError as e:                         # l'indirizzo è nuovo: a volte ci vuole qualche secondo perché si trovi
                self.errore = f"{type(e).__name__}: {e}"[:120]
                time.sleep(2)
        self._rispondi(codice, id, "nonriesco")
        return None

    @staticmethod
    def _rispondi(codice, id, esito, misure=""):
        b = chiudi(codice, "esito", json.dumps({"id": id, "esito": esito, "misure": misure}).encode())
        try:
            urllib.request.urlopen(urllib.request.Request(f"{SITO}/{canale(codice, 'esito')}", base64.b64encode(b)), timeout=10).close()
        except OSError:
            pass

    def riga(self):
        """Per il rapporto."""
        return f"  messaggi: {'accesi' if self.codice else 'spenti'}, collegati: {'sì' if self.collegata else 'no'}, arrivati: {self.arrivati}, errore: {self.errore or 'nessuno'}"

    def stato(self):
        """Senza il codice."""
        return {"attiva": bool(self.codice), "collegata": self.collegata, "errore": self.errore if not self.collegata else ""}
