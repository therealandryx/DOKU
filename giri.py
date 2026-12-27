"""I giri (RPM) di pompa e ventole del dissipatore. Il ROG RYUO IV non conosce i propri: lo schermo mostra il numero che gli manda il PC.
Li misura la scheda madre, e li legge lettore/Giri.cs: un programmino a parte, da amministratore, che scrive giri.txt in Programmi."""
import mmap
import os
import threading
import time

import permesso

FILE = permesso.CASA / "Giri" / "giri.txt"
POMPA, VENTOLE = "Fan Speed Pompa", "Fan Speed Ventole"      # sullo schermo si legge quello che viene dopo "Fan Speed "
CPU = "CPU Temperature"                                  # la stessa voce dello schermo; il numero lo dà il lettore
VOCI = {POMPA: "pompa", VENTOLE: "ventole"}
MEMORIA = "DOKU-ventole"
TIENI = 20                                               # secondi: per quanto vale l'ultimo numero letto, se le letture dopo non riescono
AUTO = {"pompa": (6, 5), "ventole": (1, 0)}              # AIO_PUMP e CPU_FAN sulle ASUS con questi chip; se CPU_FAN è vuota, CHA_FAN1


def interpreta(t):
    """(giri delle 7 prese o None, cosa non va). In fondo alla riga il lettore scrive anche com'è andata col profilo delle ventole."""
    p = t.split()
    if t.startswith("ok ") and t.endswith("\n") and len(p) in (3, 5):
        try:
            v = [int(x) for x in p[2].split(",")]
        except ValueError:
            return None, "lettura rovinata"
        if len(v) == 7:
            return [x if 0 <= x < 15000 else 0 for x in v], ""
    return None, t[3:].strip()[:120] or "lettura rovinata"


class Giri:
    def __init__(self):
        self.pronto, self.errore, self._v, self._quando = permesso.giri_pronto(), "", None, 0.0
        self._via, self.saltate, self._ultima = time.monotonic(), 0, 0.0      # letture non riuscite, per il rapporto
        self.perche, self.ventole, self._nome, self._riavvio = "", "", None, time.monotonic()
        self.cpu, self._caldo = 0.0, 0.0                 # temperatura del processore, 0 = non si sa
        self.vecchio = self.pronto and permesso.giri_vecchio()        # il lettore installato è di una versione di DOKU di prima
        if self.pronto:
            threading.Thread(target=permesso.giri_avvia, daemon=True).start()

    def attiva(self):
        """Chiede il permesso a Windows. Vero se da ora si leggono."""
        ok = bool(permesso.giri_chiedi())
        self.pronto = permesso.giri_pronto()             # col permesso negato resta quello che c'era
        self.vecchio = self.pronto and permesso.giri_vecchio()
        self._via = time.monotonic()
        return ok and self.pronto and permesso.giri_avvia()

    def scegli(self, profilo, curva):
        """0 Standard, 1 Silenzioso, 2 Turbo, 3 Massima, 4 Personalizzato. Il lettore legge la scelta da questa memoria: chiuso DOKU sparisce, e tornano
        le velocità del BIOS. È scritta due volte: se il lettore la trova a metà, la rilegge."""
        t = str(profilo) + (";" + ";".join(",".join(map(str, curva[k])) for k in ("ventole", "pompa")) if profilo == 4 else "")
        self._nome = self._nome or mmap.mmap(-1, 128, tagname=MEMORIA)
        self._nome[:] = f"{t}|{t}".encode().ljust(128, b"\0")

    def _riavvia(self):
        """Il lettore si è chiuso mentre DOKU è aperto: lo fa ripartire, al massimo ogni 30 secondi."""
        if time.monotonic() - self._riavvio > 30:
            self._riavvio = time.monotonic()
            threading.Thread(target=permesso.giri_avvia, daemon=True).start()

    def prese(self):
        """I giri delle 7 prese della scheda madre, None se adesso non si sanno."""
        if not self.pronto:
            return None
        try:
            quando = os.stat(FILE).st_mtime
            if time.time() - quando < 6:
                t = FILE.read_text("utf-8")
                v, e = interpreta(t)
                if v:
                    p = t.split() + ["", "0"]
                    self.ventole, gradi = p[3], float(p[4]) if len(p) == 7 else 0.0
                    if gradi or time.monotonic() - self._caldo > TIENI:      # una lettura saltata non fa sparire la scritta
                        self.cpu, self._caldo = gradi, time.monotonic()
                    self._v, self.errore, self._quando = v, "", time.monotonic()
                elif e != "lettura rovinata":            # un altro programma stava leggendo la scheda madre: il numero di prima vale ancora un po'
                    if quando != self._ultima:
                        self._ultima, self.saltate, self.perche = quando, self.saltate + 1, e
                    self.errore = e
            else:
                self.errore = "lettore fermo"
                self._riavvia()
        except OSError:
            self.errore = "lettore non partito"
            self._riavvia()
        if time.monotonic() - self._quando > TIENI:
            self._v, self.cpu = None, 0.0
        return self._v

    def leggi(self, scelte):
        """{"pompa": giri, "ventole": giri, "cpu": gradi}: solo quelli che si sanno. scelte: numero della presa, -1 = da solo."""
        v, r = self.prese(), {}
        for k, auto in AUTO.items() if v else ():
            i = scelte.get(k, -1)
            r[k] = v[i] if i >= 0 else next((v[a] for a in auto if v[a]), v[auto[0]])
        if v and self.cpu:
            r["cpu"] = round(self.cpu)
        return r

    def stato(self, scelte):
        r = self.leggi(scelte)
        return {"pronto": self.pronto, "vecchio": self.vecchio, "profili": self.ventole, "prese": self._v if r else None, **r,
                "errore": "" if r or not self.pronto or time.monotonic() - self._via < 12 else self.errore}
