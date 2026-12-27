"""Solo per sviluppo: un Fnatic BOLT finto, fatto secondo quello che si legge in Fnatic OP."""
import types

import bolt


class Mouse:
    def __init__(self, pid=bolt.RICEVITORE):
        self.pid, self.versione, self.profilo, self.muto, self.sordo, self.scritture, self.altri = pid, (1, 82, 0), 1, False, False, [], []
        self.luci = {p: [2, 1, 5, 255, 163, 0] for p in range(4)}
        self.dpi = {p: [d & 255, d >> 8, d & 255, d >> 8, 1, 0, 2, 4, 232, 3] for p, d in enumerate((400, 800, 1600, 3200))}
        self.coda, self.viste, self.salva_tutto = [], [], False      # salva_tutto: un mouse che salva anche le anteprime

    def enumerate(self, marca=0, prodotto=0):
        if self.pid is None:
            return []
        return [{"product_id": self.pid, "usage_page": u, "usage": 1, "path": bytes([i])} for i, u in enumerate((0x000C, 0xFF00, 0x00FF))]

    def open_path(self, p):
        assert p == b"\x02", "aperto il collegamento sbagliato"

    def close(self):
        pass

    def read(self, n, attesa=0):
        return self.coda.pop(0) if self.coda else []

    def write(self, b):
        assert len(b) == 65 and b[0] == 0
        c, d = b[1], list(b[2:])
        if c == bolt.SCRIVI:
            self.scritture.append(d[:9] if d[1] == bolt.LUCE else d[:12])
            if d[1] == bolt.SENSORE and not self.sordo:
                self.dpi[d[0]] = d[2:12]
            elif not self.sordo:
                self.luci[d[0]] = d[2:2 + 1 + bolt.VALORI[d[2]]]
            return 65
        if c == bolt.ANTEPRIMA:
            self.viste.append(d[:6])
            if self.salva_tutto and d[0] == 4:
                self.luci[self.profilo] = d[2:6]
            return 65
        if c == bolt.CAMBIA:
            if not self.sordo:
                self.profilo = d[0]
            return 65
        if c not in (bolt.LEGGI, bolt.PROFILO, bolt.VERSIONE):
            self.altri.append(c)
        if not self.muto:
            r = {bolt.PROFILO: [self.profilo], bolt.VERSIONE: list(self.versione), bolt.LEGGI: [d[0], d[1], *(self.dpi if d[1] == bolt.SENSORE else self.luci).get(d[0], [])]}[c]
            self.coda += [[2, 9, 9], ([c, *r] + [0] * 64)[:64]]      # prima un avviso che non c'entra
        return 65


def monta(pid=bolt.RICEVITORE):
    m = Mouse(pid)
    bolt.hid = types.SimpleNamespace(enumerate=m.enumerate, device=lambda: m)
    return m
