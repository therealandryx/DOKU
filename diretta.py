"""Le immagini dal vivo che arrivano dal PC di Andrea, disegnate sul dissipatore finché non smette (vedi posta.py, che apre e chiude).
Si prendono dal suo PC, cifrate, due richieste alla volta, e si mostra sempre l'ultima: se la linea è lenta diventano meno, ma non restano indietro.
Le disegna info/Vista.java sopra allo sfondo, senza mandare comandi USB: quando finisce sotto c'è ancora quello di prima."""
import hashlib
import http.client
import ssl
import struct
import threading
import time
import urllib.parse

import certifi

FOTO = 600_000                                           # byte, al massimo per una


class Vista:
    """Il programmino sullo schermo. Si usa con `with`; mostra() torna quando la foto è disegnata."""

    def __init__(self, adb, jar):
        self.adb, self.jar, self.s, self._detto = adb, jar, None, b""

    def __enter__(self):
        b = self.jar.read_bytes()
        nome = f"doku_vista_{hashlib.sha1(b).hexdigest()[:6]}.jar"
        self.adb.metti(nome, b)
        w, h, _ = self.adb.grezza()
        self.s = self.adb.programma(nome, "Vista", w, h)
        try:
            self._aspetta(b"pronto", 15)
        except BaseException:
            self.s.close()
            raise
        return self

    def __exit__(self, *a):
        self.s.close()

    def _aspetta(self, cosa, quanto):
        fine = time.monotonic() + quanto
        while True:
            *righe, self._detto = self._detto.split(b"\n")
            if cosa in [r.strip() for r in righe]:
                return
            if len(self._detto) > 9000 or time.monotonic() > fine:
                raise OSError("vista: " + (self._detto.decode("utf-8", "replace").strip()[:120] or "nessuna risposta"))
            self.s.settimeout(max(0.1, fine - time.monotonic()))
            p = self.s.recv(4096)
            if not p:
                raise OSError("vista: " + (b" ".join([*righe, self._detto]).decode("utf-8", "replace").strip()[:120] or "si è chiusa"))
            self._detto = b"\n".join([*righe, self._detto]) + p

    def _manda(self, tipo, dati=b""):
        self.s.settimeout(8)
        self.s.sendall(tipo + struct.pack(">I", len(dati)) + dati)

    def mostra(self, foto):
        self._manda(b"F", foto)
        self._aspetta(b"ok", 8)

    def viva(self):
        self._manda(b"P")

    def controlla(self, foto):
        """La prima foto ha nell'angolo un quadratino verde: se in una foto dello schermo c'è, si vede davvero. Poi lo toglie."""
        for _ in range(4):
            self.mostra(foto)
            time.sleep(0.15)
            w, h, d = self.adb.grezza(True)
            i = (6 * w + 6) * 4
            if all(abs(a - c) < 50 for a, c in zip(d[i:i + 3], (0x1E, 0xE3, 0xA7))):
                self._manda(b"V")
                self.mostra(foto)
                return
        raise OSError("disegnata ma non si vede")


class Diretta:
    """segui() mostra le foto finché Andrea smette, vivo() dice di no o la linea cade. Restituisce "finita", "caduta", "errore" o "nonriesco"."""

    def __init__(self, url, apri, vista, vivo, visto=lambda: None):
        self.u, self.apri, self.vista, self.vivo, self.visto = urllib.parse.urlsplit(url), apri, vista, vivo, visto
        self.nuova, self.finita, self.mostrate, self.ultima, self.errore = None, "", 0, 0, ""      # nuova: (numero, foto)
        self._c, self._presa, self._buona, self._mai = threading.Condition(), 0, time.monotonic(), True      # l'ultima arrivata, quando, e se non ne è mai arrivata nessuna

    def _prende(self):
        """Chiede una foto dopo l'altra, dicendo l'ultima mostrata: da lì Andrea sa quanto ritardo c'è."""
        sicuro = ssl.create_default_context()
        sicuro.load_verify_locations(certifi.where())    # Windows non ha sempre tutti i certificati
        c = None
        while not self.finita:
            try:
                if c is None:
                    c = http.client.HTTPSConnection(self.u.netloc, timeout=12, context=sicuro) if self.u.scheme == "https" else http.client.HTTPConnection(self.u.netloc, timeout=12)
                c.request("GET", f"{self.u.path}?n={self._presa}&v={self.ultima}", headers={"User-Agent": "Mozilla/5.0"})
                r = c.getresponse()
                b = r.read(FOTO + 1)
                if r.status == 200 and len(b) <= FOTO:
                    d = self.apri(b)
                    if d is None or d[8:11] != b"\xff\xd8\xff":
                        raise ValueError("foto non valida")
                    n = struct.unpack(">Q", d[:8])[0]
                    with self._c:
                        self._buona, self._mai = time.monotonic(), False
                        if n > self._presa:              # arrivata dopo una più nuova: si salta
                            self._presa, self.nuova = n, (n, d[8:])
                            self._c.notify_all()
                    continue
                if r.status == 204:                      # c'è, ma la webcam in questo momento non manda niente
                    self._buona, self._mai = time.monotonic(), False
                    continue
                if r.status in (404, 410) and not self._mai:
                    return self._fine("finita")
                raise OSError(f"risposta {r.status}")
            except (OSError, ValueError, http.client.HTTPException) as e:
                self.errore = f"{type(e).__name__}: {e}"[:120]
                if c:
                    c.close()
                c = None
                if time.monotonic() - self._buona > (35 if self._mai else 12):      # all'inizio l'indirizzo è nuovo: a volte serve qualche secondo perché si trovi
                    return self._fine("nonriesco" if self._mai else "caduta")
                time.sleep(1)
        if c:
            c.close()

    def _fine(self, come):
        with self._c:
            self.finita = self.finita or come
            self._c.notify_all()

    def segui(self):
        self._buona = time.monotonic()
        for _ in range(2):
            threading.Thread(target=self._prende, daemon=True).start()
        try:
            if self._aspetta() is None:
                return self.finita or "finita"
            with self.vista as v:
                primo = True
                while not self.finita and self.vivo():
                    f = self._aspetta(2)
                    if f is None:
                        if not self.finita:
                            v.viva()
                        continue
                    if primo:
                        v.controlla(f[1])
                        primo = False
                        self.visto()
                    else:
                        v.mostra(f[1])
                    self.ultima, self.mostrate = f[0], self.mostrate + 1
        except (OSError, ValueError) as e:
            self.errore = f"{type(e).__name__}: {e}"[:160]
            self._fine("errore")
        self._fine("finita")
        return self.finita

    def _aspetta(self, quanto=None):
        fine = quanto and time.monotonic() + quanto
        with self._c:
            while self.nuova is None and not self.finita and self.vivo() and not (fine and time.monotonic() > fine):
                self._c.wait(0.5)
            f, self.nuova = self.nuova, None
            return f
