"""DOKU: scene e colori per tutte le luci. Apre la finestra e la collega al motore."""
import ctypes
import json
import sys
import time
import webbrowser

import numpy as np
import webview

import aggiorna
import bolt
import cs2
import gta6
import finestra
import giri
import mappa
import msi
import musica
import permesso
import posta
import ram
import telefono
import tuya
from motore import APP, FILE, PACCO, QUI, Motore, _exe, aspetto as motore_aspetto, pulisci


class Api:
    """Quello che la pagina può chiedere. (Gli attributi con _ non sono visibili alla pagina.)"""

    def __init__(self, motore):
        self._m, self._win = motore, None
        self._agg, self._riapri = aggiorna.Aggiorna(APP, FILE.parent, lambda: motore.imp["aggiorna"]), False
        self._guida = []
        self._tel = telefono.Telefono(motore.imp["telefono"], self._comando, self._riassunto, self._tel_ricorda)

    def stato(self):
        return self._m.stato()

    def versione(self):
        return {"questa": self._agg.versione, "pronta": self._agg.pronta, "scarica": self._agg.scarica}

    def aggiorna_cerca(self):
        if not self._agg.versione:
            return "Questa è una versione di prova: non si aggiorna."
        return self._agg.cerca()

    def rapporto(self):
        ok = ram.copia(ram.rapporto(self._m.stato(), self._agg.versione, self._guida, [*self._m.schermo.righe(), *([self._m.posta.riga()] if self._m.imp["posta"]["vista"] else [])],
                                  [f"  {l.nome} (versione {l.striscia.versione or '?'}): {l.striscia.stato or 'collegata'}{', colori fermi' if l.striscia.calma else ''}" for l in self._m.tu.values()] + [f"  ultima ricerca: {tuya._esito}"], [self._m.gta.riga()]))
        if ok:
            ram.apri_discord()
        return ok

    def pezzi(self):
        return ram.pezzi()

    def manca_pawnio(self):
        return ram.manca_pawnio()

    def apri_pawnio(self):
        webbrowser.open("https://pawnio.eu")

    def togli_ram(self):
        self._m.togli_ram()
        return self._m.stato()

    def guida_da_fare(self):
        """"tutto" la prima volta, "gpu" se c'è una scheda MSI che nessuno ha ancora visto lampeggiare, altrimenti niente."""
        i = self._m.imp
        return "tutto" if not i["guida"] else "gpu" if i["msi"] is None and msi.scheda() else ""

    def gpu_modo(self, n):
        """Il modo di comandare la scheda MSI (0, 1, 2) da provare adesso."""
        if msi.scheda():
            msi.scheda().cambia(n)

    def gpu_esito(self, n):
        """n = il modo che funziona, -1 = nessuno."""
        self._m.imp["msi"] = max(-1, min(msi.MODI - 1, int(n)))
        self._m.salva()

    def guida_fatta(self, risposte):
        """risposte: righe tipo "MSI RTX 5070: non lampeggia", finiscono nel rapporto."""
        self._guida = [str(x)[:120] for x in risposte][:40]
        self._m.imp["guida"] = True
        if self._m.imp["msi"] is None and msi.scheda():  # finestra chiusa a metà: non lo richiede a ogni avvio
            self._m.imp["msi"] = -1
        self._m.salva()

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

    def premio(self, fatto=False):
        """Lo scherzo di Natale: una volta sola. Restituisce se va ancora mostrato."""
        if fatto:
            self._m.imp["premio"] = True
            self._m.salva()
        return not self._m.imp["premio"]

    def premio_apri(self):
        webbrowser.open("https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    def novita_viste(self):
        self._m.imp["novita"] = len(self.novita(True))
        self._m.salva()

    def cambi(self):
        return self._agg.cambi()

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

    def mappa(self):
        return mappa.da_mostrare(self._m.imp["mappa"], self._m.mappa_pezzi())

    def mappa_metti(self, id, d):
        self._m.mappa_metti(id, d)

    def mappa_usa(self, attiva=None, angolo=None, ordina=False):
        self._m.mappa_usa(attiva, angolo, ordina)

    def mappa_livelli(self, livelli=None, ordine=None):
        self._m.mappa_livelli(livelli, ordine)

    def lampeggia(self, id, si=True, da=0, n=0):
        for l in self._m.luci():
            if l.id == id:
                l.parte = (int(da), int(n)) if n else None
                l.lampo = time.monotonic() + (6 if l.lenta else 2.4) if si else 0.0
                l.quando = 0.0

    # ---------- Mouse Fnatic BOLT ----------
    def mouse(self):
        """None se non c'è, altrimenti se si può rimettere com'era."""
        if not bolt.trova():
            return None
        s = self._m.segui
        return {"cambiato": bool(self._m.imp["mouse"]), "segue": bool(s and not s.guasto), "stato": s.stato if s else ""}

    def mouse_segui(self):
        """Il mouse segue scene, Musica e CS2, senza salvare niente. Restituisce l'errore, o niente."""
        self._m.mouse_segui(True)
        s = self._m.segui
        s.provato.wait(6)
        if s.guasto:
            self._m.mouse_segui(False)
        return s.stato or None

    def mouse_metti(self, effetto, rgb, veloce):
        """Scrive nella memoria del mouse: solo quando l'utente preme il pulsante. Restituisce l'errore, o niente."""
        return self._mouse(lambda: bolt.metti(effetto, rgb, veloce, self._m.imp["mouse"], self._mouse_ricorda))

    def mouse_rimetti(self):
        return self._mouse(lambda: self._mouse_ricorda(bolt.rimetti(self._m.imp["mouse"])))

    def mouse_leggi(self):
        """Profilo in uso e DPI dei quattro profili, o {"errore"}."""
        return self._mouse_sensore(lambda: None)

    def mouse_profilo(self, p):
        return self._mouse_sensore(lambda: bolt.cambia_profilo(p))

    def mouse_dpi(self, p, dpi):
        """Salva i DPI di un profilo nella memoria del mouse. dpi None = quelli che aveva prima di DOKU."""
        return self._mouse_sensore(lambda: bolt.metti_dpi(p, dpi, self._m.imp["mouse_dpi"], self._mouse_ricorda_dpi))

    def _mouse_sensore(self, fai):
        def tutto():
            fai()
            return bolt.leggi()
        try:
            return {**self._m.mouse_da_solo(tutto), "cambiati": [int(p) for p in self._m.imp["mouse_dpi"]]}
        except bolt.Guaio as e:
            return {"errore": str(e)}

    def _mouse_ricorda_dpi(self, prima):
        self._m.imp["mouse_dpi"] = prima
        self._m.salva()

    def _mouse(self, fai):
        if self._m.segui:                                # tiene il mouse occupato, e la luce salvata non si vedrebbe
            self._m.mouse_segui(False)
        try:
            fai()
        except bolt.Guaio as e:
            return str(e)

    def _mouse_ricorda(self, prima):
        self._m.imp["mouse"] = prima
        self._m.salva()

    # ---------- strisce Tuya: la chiave entra e non torna mai indietro ----------
    def tuya_lista(self):
        return [{"id": k, "nome": l.nome, "stato": l.striscia.stato, "calma": l.striscia.calma} for k, l in self._m.tu.items()]

    def tuya_cerca(self):
        try:
            v, muti = tuya.cerca_tutto([l.striscia.ip for l in self._m.tu.values()])
            return {"trovate": [*({"id": k, **d} for k, d in v.items() if k not in self._m.tu), *({"id": "", "ip": ip, "versione": ""} for ip in muti)]}
        except tuya.Guaio as e:
            return {"errore": str(e)}

    def tuya_aggiungi(self, id, chiave, nome, ip, versione):
        chiave = str(chiave).strip()
        if len(chiave) != 16 or not chiave.isascii():
            return "La chiave è lunga 16 caratteri: ricontrolla di averla copiata tutta."
        id = str(id).strip()
        if not 15 <= len(id) <= 30 or not id.isalnum():
            return "Il Device ID non è giusto: sono circa 20 lettere e numeri, senza spazi."
        return self._m.tuya_aggiungi(id, chiave, str(nome).strip()[:40] or "Striscia Tuya", str(ip), str(versione))

    def tuya_togli(self, id):
        self._m.tuya_togli(id)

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

    def aspetto(self, dati):
        self._m.imp["aspetto"] = motore_aspetto(dati, self._m.imp["aspetto"])
        self._m.salva()

    # ---------- Steam ----------
    def steam_usa(self, si):
        """Il tema di Steam che segue DOKU. Restituisce l'errore, o niente."""
        return self._m.steam.usa(bool(si))

    def steam_millennium(self):
        webbrowser.open("https://steambrew.app")

    # ---------- CS2 ----------
    def cs2_effetti(self):
        return cs2.anteprime()

    def cs2_vivo(self):
        """I colori di adesso, per la striscia in alto (solo mentre comanda un gioco)."""
        m = self._m
        gioca = m.gioca()
        titolo, testo = getattr(m, m.gioco).titoli()
        col = m.tutto(np.linspace(0, 1, 64), time.time())
        return {"titolo": titolo, "testo": testo, "col": np.clip(col, 0, 255).astype(int).ravel().tolist(),
                "comanda": gioca, "gta": m.gta.stato()}

    # ---------- Musica ----------
    def musica_effetti(self):
        return musica.anteprime(self._m.imp["musica"])

    def musica_imposta(self, dati):
        """Cambia solo quello che arriva: {"bassi": 1.4} o {"attiva": True}."""
        m = self._m
        with m.lock:
            m.imp["musica"].update(musica.pulisci({**m.imp["musica"], **dati}))      # sempre lo stesso dizionario: lo legge chi ascolta
            if dati.get("attiva"):
                m.imp["acceso"] = True
        m.schermo.scena_cambiata()
        m.salva()

    def musica_vivo(self):
        """Colori e livelli di adesso, per la striscia in alto e gli indicatori."""
        m = self._m
        titolo, testo = m.musica.titoli()
        return {"titolo": titolo, "testo": testo, "col": np.clip(m.tutto(np.linspace(0, 1, 64), time.time()), 0, 255).astype(int).ravel().tolist(),
                "livelli": [round(float(x), 3) for x in m.musica.an.liv], "uscite": m.musica.uscite, "comanda": m.gioca()}

    # ---------- Schermo del dissipatore ----------
    def schermo_vista(self):
        return self._m.schermo.vista()

    def schermo_film(self, nome, da):
        return self._m.schermo.film_pezzo(nome, da)

    def schermo_imposta(self, dati):
        self._m.schermo.imposta(dati)
        self._m.salva()

    def schermo_giri(self):
        s = self._m.schermo
        return s.giri.stato(s.imp)

    # ---------- telefono ----------
    def telefono(self):
        return self._tel.stato()

    def telefono_abbina(self):
        self._tel.abbina()
        return self._tel.stato()

    def telefono_smetti(self):
        self._tel.smetti()
        return self._tel.stato()

    def telefono_scollega(self):
        self._tel.scollega()
        return self._tel.stato()

    def _tel_ricorda(self, segreto):
        self._m.imp["telefono"] = segreto
        self._m.salva()

    def _comando(self, cosa, v):
        """Tutto e solo quello che si può fare dal telefono."""
        m = self._m
        if cosa == "scena" and isinstance(v, dict):
            m.scena(v)
        elif cosa == "mia":                              # una scena salvata, per nome: con i livelli sarebbe troppo lunga da spedire
            for s in [s for s in m.imp["mie"] if s["nome"] == v][:1]:
                m.scena(s)
        elif cosa == "accendi":
            self.accendi(v)
        elif cosa == "luminosita":
            self.luminosita(v)
        elif cosa == "velocita":
            m.scena({**m.imp["scena"], "velocita": v})
        elif cosa == "musica" and isinstance(v, dict):
            self.musica_imposta({k: x for k, x in v.items() if k in ("attiva", "effetto", "sensibilita", "colori")})
        elif cosa == "schermo" and isinstance(v, dict):
            self.schermo_imposta({k: x for k, x in v.items() if k in ("attivo", "sfondo", "luce", "profilo", "cs2")})
        elif cosa == "luce" and isinstance(v, dict) and v.get("id") in [l.id for l in m.luci()]:
            m.regola(v["id"], {k: x for k, x in v.items() if k in ("attiva", "luminosita")})
        elif cosa == "sincronizza":
            m.sincronizza()
        elif cosa == "cs2":
            self.cs2_imposta("attivo", v)
        elif cosa == "gta":
            self.gta_imposta("attivo", bool(v))

    def _riassunto(self, quanto):
        """Quello che il telefono fa vedere. quanto = quante scene salvate, luci e sfondi: da fuori casa lo spazio è poco."""
        m = self._m
        with m.lock:
            i, s = m.imp, m.schermo
            sc, g = i["scena"], s.giri.stato(s.imp)
            corta = lambda x: {"nome": x["nome"], "effetto": x["effetto"], "colori": x["colori"], "velocita": round(x["velocita"], 3), "forza": round(x["forza"], 3)}
            v = {"acceso": i["acceso"], "luminosita": round(i["luminosita"], 3), "scena": corta(sc), "mie": [corta(x) for x in i["mie"][:quanto]],
                 "musica": {k: i["musica"][k] for k in ("attiva", "effetto", "sensibilita", "colori")}, "gioco": m.gioca(), "cs2": i["cs2"]["attivo"], "gta": i["gta"]["attivo"],
                 "luci": [{"id": l.id, "nome": l.nome, "attiva": i["dispositivi"].get(l.id, {}).get("attiva", True), "luminosita": round(i["dispositivi"].get(l.id, {}).get("luminosita", 1.0), 2)} for l in m.luci()[:max(quanto, 12)]],
                 "schermo": {"trovato": s.trovato, "attivo": s.imp["attivo"], "luce": s.imp["luce"], "sfondo": s.imp["sfondo"], "profilo": s.imp["profilo"], "cs2": s.imp["cs2"], "fabbrica": len(s.stato()["fabbrica"]),
                             "miei": [{"file": x["file"], "nome": x["nome"]} for x in s.imp["miei"][:quanto]]},
                 "giri": {k: g.get(k) for k in ("pronto", "profili", "pompa", "ventole", "cpu")}, "versione": self._agg.versione, "app": telefono.APP}
            if sc["effetto"] == "mio" and quanto >= 40:
                v["scena"]["livelli"] = sc["livelli"]
            return v

    # ---------- messaggi da andryx ----------
    def posta_accendi(self, si):
        """Accende o spegne i messaggi. Spegnere butta via il codice: chi l'aveva non può più mandarne."""
        p = self._m.imp["posta"]
        p.update(attiva=bool(si), codice=posta.codice_nuovo() if si else "")
        self._m.posta.cambia(p["codice"])
        self._m.salva()

    def posta_copia(self):
        """Il codice va negli appunti e si apre Discord. La pagina non lo vede mai."""
        ok = bool(self._m.imp["posta"]["codice"]) and ram.copia(self._m.imp["posta"]["codice"])
        if ok:
            ram.apri_discord()
        return ok

    def schermo_giri_attiva(self):
        """Chiede il permesso, poi mette i giri nelle scritte rimaste vuote. Restituisce "" o cosa non è andato."""
        s = self._m.schermo
        rinnova = s.giri.pronto                          # leggeva già: cambia solo il lettore, le scritte restano come le ha messe
        if ram.manca_pawnio():
            return "Manca PawnIO, il componente che legge la scheda madre. Accendi prima la RAM dal controllo guidato."
        if not s.giri.attiva():
            return "Windows non ha dato il permesso. Riprova e scegli Sì."
        if rinnova:
            return ""
        scritte = list(s.imp["scritte"])
        for v in giri.VOCI:
            if v not in scritte and "" in scritte:
                scritte[scritte.index("")] = v
        self.schermo_imposta({"scritte": scritte})
        return ""

    def schermo_riavvia(self):
        return self._m.schermo.riavvia()

    def schermo_mini(self):
        return self._m.schermo.mini()

    def schermo_carica(self, pezzo, primo):
        return self._m.schermo.carica(pezzo, primo)

    def schermo_aggiungi(self, nome, tipo, mini, pulito=False):
        errore = self._m.schermo.aggiungi(nome, tipo, mini, pulito)
        self._m.salva()
        return errore

    def schermo_neon(self):
        return self._m.schermo.neon_manca()

    def schermo_neon_fatto(self, chiave):
        return self._m.schermo.neon_fatto(chiave)

    def schermo_elimina(self, file):
        self._m.schermo.elimina(file)
        self._m.salva()

    def cs2_collega(self, si):
        self._m.cs2.collega() if si else self._m.cs2.scollega()
        return self._m.stato()

    def cs2_imposta(self, k, si):
        if k in ("attivo", "morbido"):
            self._m.imp["cs2"][k] = bool(si)
            self._m.salva()

    # ---------- GTA VI ----------
    def gta_effetti(self):
        return gta6.anteprime()

    def gta_imposta(self, k, v):
        g = self._m.imp["gta"]
        if k in ("attivo", "morbido"):
            g[k] = bool(v)
        elif k == "dove" and v in range(-1, 9):
            g[k] = v
        self._m.salva()
        self._m.gta.attiva()

    def gta_prova(self, id):
        self._m.imp["acceso"] = True
        self._m.cs2.finta_ferma()
        self._m.gta.prova(id)

    def gta_tutti(self, si):
        if si:
            self._m.imp["acceso"] = True
            self._m.cs2.finta_ferma()
        self._m.gta.prova_tutti(bool(si))

    def cs2_prova(self, id):
        self._m.imp["acceso"] = True
        self._m.gta.prova_tutti(False)
        self._m.cs2.prova(id)

    def cs2_finta(self, si):
        if si:
            self._m.imp["acceso"] = True
            self._m.gta.prova_tutti(False)
        self._m.cs2.finta_avvia() if si else self._m.cs2.finta_ferma()

    def finestra(self, cosa):
        finestra.comando(self._win, cosa)


def main():
    if "--prova" in sys.argv:                            # la versione nuova parte su questo PC? (lo chiede aggiorna.py)
        finestra.prepara()
        import hid  # noqa: F401  (lo schermo del dissipatore)
        import tinytuya.scanner  # noqa: F401  (le strisce Tuya)
        import soundcard  # noqa: F401  (la modalità Musica: se manca un pezzo, meglio saperlo prima di installare)
        sys.exit(0 if (QUI / "ui" / "index.html").is_file() else 1)
    if "--ram-installa" in sys.argv:                     # da amministratore, chiamato da permesso.py
        sys.exit(0 if permesso.installa(sys.argv[-1], _exe().parent) else 1)
    if "--ram-togli" in sys.argv:
        sys.exit(0 if permesso.disinstalla() else 1)
    if "--giri-installa" in sys.argv:
        sys.exit(0 if permesso.giri_installa(sys.argv[-1], APP) else 1)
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
