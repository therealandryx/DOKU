"""I giri (RPM) di pompa e ventole del dissipatore. Il ROG RYUO IV non conosce i propri: lo schermo mostra il numero che gli manda il PC.
Li misura la scheda madre, e li legge lettore/Giri.cs: un programmino a parte, da amministratore, che scrive giri.txt in Programmi."""
import os
import threading
import time

import permesso

FILE = permesso.CASA / "Giri" / "giri.txt"
POMPA, VENTOLE = "Fan Speed Pompa", "Fan Speed Ventole"      # sullo schermo si legge quello che viene dopo "Fan Speed "
VOCI = {POMPA: "pompa", VENTOLE: "ventole"}
AUTO = {"pompa": (6, 5), "ventole": (1,)}                # le prese AIO_PUMP e CPU_FAN sulle ASUS con questi chip


def interpreta(t):
    """(giri delle 7 prese o None, cosa non va)."""
    p = t.split()
    if t.startswith("ok ") and t.endswith("\n") and len(p) == 3:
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
        self._via = time.monotonic()
        if self.pronto:
            threading.Thread(target=permesso.giri_avvia, daemon=True).start()

    def attiva(self):
        """Chiede il permesso a Windows. Vero se da ora si leggono."""
        self.pronto = bool(permesso.giri_chiedi() and permesso.giri_pronto())
        self._via = time.monotonic()
        return self.pronto and permesso.giri_avvia()

    def prese(self):
        """I giri delle 7 prese della scheda madre, None se adesso non si sanno."""
        if not self.pronto:
            return None
        try:
            if time.time() - os.stat(FILE).st_mtime < 6:
                v, e = interpreta(FILE.read_text("utf-8"))
                if v or e != "lettura rovinata":         # rovinata = la sta scrivendo adesso: vale quella di prima
                    self._v, self.errore, self._quando = v, e, time.monotonic()
            else:
                self.errore = "lettore fermo"
        except OSError:
            self.errore = "lettore non partito"
        if time.monotonic() - self._quando > 6:
            self._v = None
        return self._v

    def leggi(self, scelte):
        """{"pompa": giri, "ventole": giri}: solo quelli che si sanno. scelte: numero della presa, -1 = da solo."""
        v, r = self.prese(), {}
        for k, auto in AUTO.items() if v else ():
            i = scelte.get(k, -1)
            r[k] = v[i] if i >= 0 else next((v[a] for a in auto if v[a]), v[auto[0]])
        return r

    def stato(self, scelte):
        r = self.leggi(scelte)
        return {"pronto": self.pronto, "prese": self._v if r else None, **r,
                "errore": "" if r or not self.pronto or time.monotonic() - self._via < 12 else self.errore}
