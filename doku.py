"""DOKU: scene e colori per tutte le luci. Apre la finestra e la collega al motore."""
import ctypes
import json
import sys
import time

import numpy as np
import webview

import aggiorna
import cs2
import finestra
import ram
from motore import APP, FILE, PACCO, QUI, Motore, pulisci


class Api:
    """Quello che la pagina può chiedere. (Gli attributi con _ non sono visibili alla pagina.)"""

    def __init__(self, motore):
        self._m, self._win = motore, None
        self._agg, self._riapri = aggiorna.Aggiorna(APP, FILE.parent, lambda: motore.imp["aggiorna"]), False

    def stato(self):
        return self._m.stato()

    def versione(self):
        return {"questa": self._agg.versione, "pronta": self._agg.pronta}

    def rapporto(self):
        return ram.copia(ram.rapporto(self._m.stato(), self._agg.versione))

    def novita(self, tutte=False):
        """Le novità non ancora viste (o tutte), dalla più recente. novita.json: una voce per aggiornamento, in cima l'ultima."""
        voci = json.loads((QUI / "novita.json").read_text("utf-8"))
        viste = self._m.imp["novita"]
        if viste is None:                                # si conta quante ne ha già viste
            viste = len(voci) if self._m.prima_volta else len(voci) - 1
        if viste != self._m.imp["novita"]:
            self._m.imp["novita"] = viste
            self._m.salva()
        return voci if tutte else voci[:max(0, len(voci) - viste)]

    def novita_viste(self):
        self._m.imp["novita"] = len(self.novita(True))
        self._m.salva()

    def aggiorna_auto(self, si):
        self._m.imp["aggiorna"] = bool(si)
        self._m.salva()

    def aggiorna_ora(self):
        self._riapri = True
        self._win.destroy()

    def scena(self, s):
        self._m.scena(s)
        return self._m.stato()

    def accendi(self, si):
        self._m.imp["acceso"] = bool(si)
        self._m.salva()

    def luminosita(self, v):
        self._m.imp["luminosita"] = min(1.0, max(0.05, float(v)))
        self._m.salva()

    def regola(self, id, dati):
        self._m.regola(id, dati)

    def lampeggia(self, id):
        for l in self._m.luci():
            if l.id == id:
                l.lampo = time.monotonic() + (6 if l.lenta else 2.4)
                l.quando = 0.0

    def presa(self, id, i, n):
        self._m.presa(id, int(i), int(n))
        return self._m.stato()

    def cerca(self, permesso=False):
        self._m.cerca(bool(permesso))

    def programmi(self):
        return self._m.programmi()

    def chiudi_programmi(self, nomi):
        rimasti = self._m.chiudi_programmi(nomi)
        return {"rimasti": rimasti, "stato": self._m.stato()}

    def sincronizza(self):
        self._m.sincronizza()
        return self._m.stato()

    def salva_mia(self, s):
        s, m = pulisci(s), self._m
        with m.lock:
            m.imp["mie"] = [s] + [x for x in m.imp["mie"] if x["nome"].lower() != s["nome"].lower()]
        m.scena(s)
        return m.stato()

    def elimina_mia(self, nome):
        m = self._m
        with m.lock:
            m.imp["mie"] = [x for x in m.imp["mie"] if x["nome"] != nome]
        m.salva()
        return m.stato()

    def alla_chiusura(self, v):
        self._m.imp["alla_chiusura"] = "lascia" if v == "lascia" else "spegni"
        self._m.salva()

    def entrata(self, si):
        self._m.imp["entrata"] = bool(si)
        self._m.salva()

    # ---------- CS2 ----------
    def cs2_effetti(self):
        return cs2.anteprime()

    def cs2_vivo(self):
        """I colori di adesso, per la striscia in alto (solo mentre comanda CS2)."""
        m = self._m
        titolo, testo = m.cs2.titoli()
        col = m.tutto(np.linspace(0, 1, 64), time.time())
        return {"titolo": titolo, "testo": testo, "col": np.clip(col, 0, 255).astype(int).ravel().tolist(),
                "comanda": m.cs2.comanda(m.imp["cs2"]["attivo"])}

    def cs2_collega(self, si):
        self._m.cs2.collega() if si else self._m.cs2.scollega()
        return self._m.stato()

    def cs2_imposta(self, k, si):
        if k in ("attivo", "morbido"):
            self._m.imp["cs2"][k] = bool(si)
            self._m.salva()

    def cs2_prova(self, id):
        self._m.imp["acceso"] = True
        self._m.cs2.prova(id)

    def cs2_finta(self, si):
        if si:
            self._m.imp["acceso"] = True
        self._m.cs2.finta_avvia() if si else self._m.cs2.finta_ferma()

    def finestra(self, cosa):
        finestra.comando(self._win, cosa)


def main():
    if "--prova" in sys.argv:                            # la versione nuova parte su questo PC? (lo chiede aggiorna.py)
        finestra.prepara()
        sys.exit(0 if (QUI / "ui" / "index.html").is_file() else 1)
    if "--installa" in sys.argv:
        return aggiorna.installa(*sys.argv[2:5])
    k, u = ctypes.windll.kernel32, ctypes.windll.user32
    k.CreateMutexW(None, False, "DOKU-luci")
    if k.GetLastError() == 183:                          # è già aperto: porto davanti quello
        h = u.FindWindowW(None, "DOKU")
        u.ShowWindow(h, 9)
        u.SetForegroundWindow(h)
        return
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("doku.luci")
    motore = Motore()
    api = Api(motore)
    if PACCO:
        api._agg.avvia()
    win = api._win = webview.create_window("DOKU", str(QUI / "ui" / "index.html"), js_api=api, width=1120, height=800,
                                           min_size=(760, 600), background_color="#0c1212")
    try:
        finestra.prepara()
        win.events.before_show += lambda: finestra.togli_barra(win)
        webview.start(icon=str(QUI / "icona.ico"), debug="--debug" in sys.argv)
    except Exception as e:
        u.MessageBoxW(None, "DOKU non riesce ad aprire la finestra.\n\nElimina la cartella DOKU, poi tasto destro sullo zip, Proprietà, "
                      f"spunta \"Annulla blocco\", OK, ed estrailo di nuovo.\nSe non basta, manda questo messaggio ad Andrea:\n\n{e}", "DOKU", 0x10)
    finally:
        motore.chiudi()
        if motore.imp["aggiorna"] or api._riapri:
            api._agg.installa(api._riapri)


if __name__ == "__main__":
    main()
