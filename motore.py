"""Il motore: tiene la scena accesa, calcola i colori 30 volte al secondo e li manda alle luci."""
import ctypes
import json
import os
import secrets
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
from openrgb import OpenRGBClient
from openrgb.orgb import Device
from openrgb.utils import DeviceType, PacketType, RGBColor, ZoneType

import cs2
import diretta
import gta6
import mappa
import govee
import bolt
import msi
import musica
import posta
import schermo
import permesso as perm
import programmi
import ram
import steam
import tuya
import livelli
from effetti import disegna, tavolozza

QUI = Path(__file__).resolve().parent
# nel pacchetto (PyInstaller) OpenRGB sta accanto a DOKU.exe e le impostazioni nel profilo dell'utente
PACCO = getattr(sys, "frozen", False)
APP = Path(sys.executable).parent if PACCO else QUI
FILE = (Path(os.environ["LOCALAPPDATA"]) / "DOKU" if PACCO else QUI) / "impostazioni.json"
PORTA = 6742
FPS = 30
NASCOSTO = 0x08000000        # CREATE_NO_WINDOW
ARG_OPENRGB = ["--server", "--noautoconnect"]        # senza finestra: non si può chiudere per sbaglio
# Le schede video MSI con controller ITE9 (RTX 4060 e successive): ogni colore costa 7 scritture da 20 ms e la scheda
# riparte da ferma. A 30 al secondo non fa in tempo ad accendersi: le mando un colore solo, al massimo uno al secondo, e solo se cambia.
LENTISSIMO = 1
LENTI = (DeviceType.DRAM, DeviceType.KEYBOARD)     # e i monitor, riconosciuti dal nome: con 30 aggiornamenti al secondo si intasano o si sfasano
BASE = {"acceso": True, "luminosita": 0.8, "alla_chiusura": "spegni", "dispositivi": {}, "mie": [],
        "entrata": True, "aspetto": {"menu": "alto", "stile": "insegna"}, "aggiorna": True, "novita": None, "premio": False, "posta": {}, "telefono": "", "guida": False, "msi": None, "mouse": {}, "mouse_giusto": False, "mouse_dpi": {}, "mappa": mappa.BASE, "mouse_segue": False, "tuya": {}, "musica": musica.BASE, "schermo": schermo.BASE, "steam": {"attivo": False, "prima": ""}, "cs2": {"attivo": True, "morbido": False, "token": ""}, "gta": {"attivo": False, "morbido": False, "dove": -1},
        "scena": {"nome": "Veleno", "effetto": "lava", "colori": [[255, 10, 30], [122, 0, 255], [255, 42, 0]],
                  "velocita": 1.0, "forza": 1.0}}
EFFETTI = {"fissa", "sfumatura", "respiro", "onda", "aurora", "arcobaleno", "wave", "scia", "supercar", "centro", "scintille",
           "battito", "fuoco", "pioggia", "cadenti", "temporale", "lava", "riempi", "scontro", "mio"}
ASPETTI = {"menu": ("alto", "sinistra", "destra"), "stile": ("insegna", "luce")}


def pulisci(s):
    """Una scena valida qualunque cosa arrivi (finestra o file)."""
    num = lambda x, a, b, d: min(b, max(a, float(x))) if isinstance(x, (int, float)) else d
    col = [[int(num(v, 0, 255, 0)) for v in c[:3]] for c in (s.get("colori") or []) if isinstance(c, list) and len(c) >= 3][:5]
    suoi = {}
    if s.get("effetto") == "mio":                        # creato dall'utente: i colori sono quelli dei suoi livelli
        suoi = {"livelli": livelli.pulisci(s.get("livelli"))}
        col = livelli.colori(suoi["livelli"])
    return {**suoi, "nome": str(s.get("nome") or "La tua luce")[:40],
            "effetto": s.get("effetto") if s.get("effetto") in EFFETTI else "fissa",
            "colori": col or [[255, 10, 30]],
            "velocita": num(s.get("velocita"), 0.2, 3.0, 1.0), "forza": num(s.get("forza"), 0.02, 1.0, 1.0)}


def aspetto(d, base=BASE["aspetto"]):
    """Dove sta il menu e com'è fatta la finestra."""
    d = d if isinstance(d, dict) else {}
    return {k: d[k] if d.get(k) in v else base[k] for k, v in ASPETTI.items()}


def posizioni(dev):
    """Dove sta ogni LED di un dispositivo OpenRGB: (x 0..1, y 0..1, quanto è alto rispetto alla larghezza).
    Le righe si conoscono solo per tastiere e simili; il resto è una fila sola, a metà altezza."""
    pos, ypos, alto = [], [], 0.0
    singoli = [z for z in dev.zones if z.type == ZoneType.SINGLE and len(z.leds)]
    for z in dev.zones:
        n = len(z.leds)
        if not n:
            continue
        p, y = [i / max(n - 1, 1) for i in range(n)] if n > 1 else [0.5], [0.5] * n
        if z.type == ZoneType.SINGLE and len(singoli) > 1:
            p = [singoli.index(z) / (len(singoli) - 1)] * n
        elif z.type == ZoneType.MATRIX and z.matrix_map:
            largo = max(len(r) for r in z.matrix_map)
            col = {led: x / max(largo - 1, 1) for r in z.matrix_map for x, led in enumerate(r) if led is not None}
            p = [col.get(i, p[i]) for i in range(n)]
            righe = {led: j / max(len(z.matrix_map) - 1, 1) for j, r in enumerate(z.matrix_map) for led in r if led is not None}
            if len(z.matrix_map) > 1:
                y, alto = [righe.get(i, 0.5) for i in range(n)], max(alto, (len(z.matrix_map) - 1) / max(largo - 1, 1))
        pos.extend(p)
        ypos.extend(y)
    return np.asarray(pos, float), np.asarray(ypos, float), alto


def parti(dev):
    """Le prese di una scheda madre, ognuna con le sue ventole o strisce. Vuoto se è una luce sola."""
    v, da, visti = [], 0, {}
    for z in dev.zones:
        n = len(z.leds)
        if n and z.type == ZoneType.SINGLE and v and v[-1][3]:
            v[-1][2] += n
        elif n:
            nome = "LED della scheda" if z.type == ZoneType.SINGLE else z.name.strip() or "Presa"
            visti[nome] = k = visti.get(nome, 0) + 1
            v.append([f"{nome} ({k})" if k > 1 else nome, da, n, z.type == ZoneType.SINGLE])
        da += n
    return [tuple(x[:3]) for x in v] if len(v) > 1 and prese(dev) else []


def _exe():
    for p in (APP / "OpenRGB", Path(r"C:\Program Files\OpenRGB")):
        trovato = next(p.rglob("OpenRGB.exe"), None) if p.is_dir() else None
        if trovato:
            return trovato
    return None


# la libreria butta via quanti LED può avere ogni zona: li tengo, servono per riconoscere le prese ARGB
_crea = Device.__init__


def _crea_dev(self, data, *a, **k):
    self.limiti = [(z.leds_min, z.leds_max) for z in data.zones]
    _crea(self, data, *a, **k)


Device.__init__ = _crea_dev


def prese(dev):
    """Le prese per strisce e ventole: OpenRGB non sa quanti LED ci sono attaccati, lo dice l'utente."""
    return [{"i": i, "nome": z.name, "led": len(z.leds), "max": mx} for i, (z, (mn, mx)) in enumerate(zip(dev.zones, dev.limiti)) if mx > mn]


class Luce:
    """Una luce (di OpenRGB o Govee), con le regolazioni che ha scelto l'utente."""

    def __init__(self, id, nome, tipo, pos, manda, fps=FPS, prese=(), ram=False, pezzo=""):
        self.id, self.nome, self.tipo, self.pos, self.manda, self.fps = id, nome, tipo, pos, manda, fps
        self.prese, self.ram, self.lenta = list(prese), ram, fps == LENTISSIMO
        self.soglia = 14                                 # solo le lente: quanto deve cambiare il colore per rimandarlo
        self.pezzo = pezzo                               # "gpu", "ram", "madre" o niente: serve al controllo guidato
        self.modi = 1                                    # in quanti modi si può comandare (solo le MSI: più di uno)
        self.ultimo, self.quando, self.lampo, self.nata = None, 0.0, 0.0, time.monotonic()
        self.y, self.alto, self._verso = None, 0.0, (None, None)      # solo se i LED stanno su più righe
        self.scheda, self.eff = None, None               # la scheda MSI che sa muovere da sola i suoi LED, e l'effetto che sta facendo
        self.parti = []                                  # [(nome, primo LED, quanti)] se ha più prese: sulla mappa stanno in posti diversi
        self.parte = None                                # lampeggia solo questa: (primo LED, quanti)
        self.insieme = False                             # l'onda di "Sincronizza le luci" si vede anche con l'animazione spenta


    def verso(self, angolo):
        """La posizione 0..1 di ogni LED lungo la direzione scelta. 0° = verso destra, 90° = verso il basso, 180° = verso sinistra.
        Su una fila sola conta quanto la fila è allineata con la direzione: a 90° tutti i LED hanno lo stesso colore."""
        if self._verso[0] != angolo:
            c, s = np.cos(np.radians(angolo)), np.sin(np.radians(angolo))
            if self.y is None:
                u = 0.5 + (self.pos - 0.5) * c
            else:
                u = 0.5 + ((self.pos - 0.5) * c + (self.y - 0.5) * self.alto * s) / (abs(c) + self.alto * abs(s))
            self._verso = (angolo, np.clip(u, 0, 1))
        return self._verso[1]


def angolo(d):
    """L'angolo scelto per una luce. (Prima della versione 8 c'era solo "Inverti verso".)"""
    return d.get("angolo", 180 if d.get("inverti") else 0)


# Con le scene che si muovono la scheda video fa l'onda da sola, coi colori della scena: DOKU le può dare solo un colore alla volta per tutti i suoi LED
MOSSE = {"onda": "onda", "arcobaleno": "onda", "wave": "onda", "aurora": "onda", "lava": "onda", "centro": "onda", "scia": "meteora", "cadenti": "meteora", "supercar": "ronda"}
PUNTI = {"effetto": "doku", "colori": [[255, 10, 30], [122, 0, 255], [0, 200, 255]], "veloce": True, "contrario": False}


def punti(d, nuovi=None):
    """Cosa fanno i punti luce della scheda video: "doku" = seguono DOKU, "insieme" = un colore solo a tempo con le altre luci, "fisso" = un colore scelto, oppure un effetto della scheda."""
    p = {**PUNTI, **(d.get("punti") or {}), **(nuovi or {})}
    try:
        colori = [[max(0, min(255, int(v))) for v in c[:3]] for c in p["colori"]][:3]
    except (TypeError, ValueError):
        colori = []
    return {"effetto": p["effetto"] if p["effetto"] in ("doku", "insieme", "fisso", *msi.EFFETTI) else "doku",
            "colori": colori if len(colori) == 3 and all(len(c) == 3 for c in colori) else PUNTI["colori"],
            "veloce": bool(p["veloce"]), "contrario": bool(p["contrario"])}


class Motore:
    def __init__(self):
        self.imp = json.loads(json.dumps(BASE))
        self.prima_volta = not FILE.exists()             # DOKU appena installato: niente novità da mostrare
        try:
            self.imp.update({k: v for k, v in json.loads(FILE.read_text("utf-8")).items() if k in BASE})
        except (OSError, ValueError, AttributeError):
            pass
        self.imp["scena"] = pulisci(self.imp["scena"])
        self.imp["aspetto"] = aspetto(self.imp["aspetto"])
        self.imp["cs2"] = {**BASE["cs2"], **self.imp["cs2"]}
        self.imp["tuya"] = tuya.pulisci(self.imp["tuya"])
        self.imp["mappa"], self._proiezione = mappa.pulisci(self.imp["mappa"]), (None, {}, {})
        self.imp["mouse_dpi"] = bolt.pulisci_dpi(self.imp["mouse_dpi"])
        if not self.imp["mouse_giusto"]:                 # fino alla versione 34 la luce di prima era letta spostata di un posto: rimetterla la rovinerebbe
            self.imp["mouse"], self.imp["mouse_giusto"] = {}, True
        self.imp["mouse"] = bolt.pulisci(self.imp["mouse"])   # la luce che aveva il mouse Fnatic prima di DOKU
        self.imp["musica"] = musica.pulisci(self.imp["musica"])
        self.musica, self.peso_m = musica.Musica(self.imp["musica"]), 0.0     # peso_m: 0 = scena, 1 = musica
        self.imp["schermo"] = schermo.pulisci(self.imp["schermo"])
        self.schermo = schermo.Schermo(self.imp["schermo"], schermo.Adb(APP / "adb" / "adb.exe", FILE.parent / "adb"), FILE.parent / "schermo", QUI / "film", QUI / "info" / "doku_info.jar")
        self.imp["posta"] = posta.pulisci(self.imp["posta"])      # il codice dei messaggi: non esce mai da stato()
        self.posta = posta.Posta(self.imp["posta"]["codice"], self.schermo.messaggio, lambda: self.schermo.trovato, self._posta_vista, PACCO, lambda: self.schermo.misure,
                                 lambda: diretta.Vista(self.schermo.adb, QUI / "info" / "doku_vista.jar") if self.schermo.collegato else None)
        g = self.imp["gta"] if isinstance(self.imp["gta"], dict) else {}
        self.imp["gta"] = {"attivo": g.get("attivo") is True, "morbido": g.get("morbido") is True, "dove": g["dove"] if g.get("dove") in range(-1, 9) else -1}
        nuovo = not self.imp["cs2"]["token"]
        if nuovo:                                        # la parola d'ordine tra il gioco e DOKU, diversa su ogni PC
            self.imp["cs2"]["token"] = secrets.token_hex(12)
        self.imp["mie"] = [pulisci(s) for s in self.imp["mie"]]
        self.lock = threading.RLock()
        self.inizio, self.prima = time.time(), None      # prima = (scena, inizio, quando è cambiata): serve alla dissolvenza
        self.livello = 0.0                               # 0 spento .. 1 acceso, sale e scende piano
        self.orgb, self.gv, self.tu = {}, {}, {}
        self.client = self.proc = None
        self.cercando, self.admin, self.avviso, self.disturbi = False, False, "", []
        self.ram_auto = perm.pronto()                    # la RAM parte da sola?
        if msi.scheda():
            msi.scheda().cambia(max(0, self.imp["msi"] or 0))
        self.vivo, self._salva_t, self.cadute, self.rifai = True, None, [], False
        self.cs2, self.peso = cs2.Cs2(self.imp["cs2"]["token"]), 0.0      # peso: 0 = scena, 1 = il gioco
        self.gta = gta6.Gta6(self.imp["gta"])
        self.gioco = "cs2"                               # quale dei due comanda, o ha comandato per ultimo
        self.schermo.cs2 = lambda: self.cs2.per_schermo() or self.gta.per_schermo()
        self.schermo.scena = lambda: musica.per_schermo(self.imp["musica"]) if self.imp["musica"]["attiva"] and self.imp["acceso"] else self.imp["scena"]
        if nuovo:
            self._scrivi()
        self.giro = threading.Thread(target=self._giro, daemon=True)
        self.giro.start()
        for id in self.imp["tuya"]:
            self._tuya_avvia(id)
        self.imp["steam"] = steam.pulisci(self.imp["steam"])
        self.steam = steam.Steam(QUI, self.imp["steam"], self._per_steam, self.salva)
        self.segui = None                                # il mouse Fnatic che va a tempo con le luci
        if self.imp["mouse_segue"] is True:
            self.mouse_segui(True)
        self.cerca()

    # ---------- impostazioni ----------
    def _posta_vista(self):
        """È arrivato il primo messaggio: da adesso la finestra ha il pulsante per spegnerli."""
        if not self.imp["posta"]["vista"]:
            self.imp["posta"]["vista"] = True
            self.salva()

    def _per_steam(self):
        with self.lock:
            return self.imp["scena"], self.imp["musica"], self.inizio, self.imp["acceso"]

    def salva(self):
        """Scrive su disco poco dopo l'ultima modifica, non a ogni passo di un cursore."""
        with self.lock:
            if self._salva_t:
                self._salva_t.cancel()
            self._salva_t = threading.Timer(0.6, self._scrivi)
            self._salva_t.daemon = True
            self._salva_t.start()

    def _scrivi(self):
        with self.lock:
            testo = json.dumps(self.imp, ensure_ascii=False, indent=1)
            try:
                FILE.parent.mkdir(parents=True, exist_ok=True)
                tmp = FILE.with_suffix(".tmp")
                tmp.write_text(testo, "utf-8")
                tmp.replace(FILE)
            except OSError:
                self.avviso = "Non riesco a salvare le impostazioni: controlla che la cartella di DOKU sia scrivibile."

    def scena(self, s):
        with self.lock:
            ora = time.time()
            nuova, vecchia = pulisci(s), self.imp["scena"]
            stesso = all(nuova[k] == vecchia[k] for k in ("effetto", "velocita"))
            self.prima = (vecchia, self.inizio, ora)
            if not stesso:
                self.inizio = ora
            self.imp["scena"], self.imp["acceso"], self.imp["musica"]["attiva"] = nuova, True, False
        self.schermo.scena_cambiata()
        self.salva()

    def regola(self, id, dati):
        with self.lock:
            d = self.imp["dispositivi"].setdefault(id, {})
            if "luminosita" in dati:
                d["luminosita"] = min(1.0, max(0.05, float(dati["luminosita"])))
            if "attiva" in dati:
                d["attiva"] = bool(dati["attiva"])
            if "angolo" in dati:
                d["angolo"] = int(dati["angolo"]) % 360
                d.pop("inverti", None)
            if isinstance(dati.get("punti"), dict):
                d["punti"] = punti(d, dati["punti"])
        self.salva()

    def mappa_metti(self, id, d):
        with self.lock:
            m, p = self.imp["mappa"], mappa._posto(d)
            if not p:
                return
            prima = not m["posti"]
            self.imp["mappa"] = {**m, "attiva": m["attiva"] or prima, "posti": {**m["posti"], str(id): p}}      # la prima volta si accende da sola
        self.salva()

    def mappa_usa(self, attiva=None, angolo=None, ordina=False):
        with self.lock:
            m = self.imp["mappa"]
            self.imp["mappa"] = {**m, "attiva": m["attiva"] if attiva is None else bool(attiva), "angolo": m["angolo"] if angolo is None else int(angolo) % 360,
                                 "posti": {k: p for k, p in m["posti"].items() if m["livelli"].get(k, {}).get("blocca")} if ordina else m["posti"]}      # quelli bloccati restano dove sono
        self.salva()

    def mappa_livelli(self, livelli=None, ordine=None):
        """Lucchetti e occhi ({pezzo: {"blocca", "nascosto"}}) e chi sta davanti. Cambia solo il disegno, mai le luci."""
        with self.lock:
            m = self.imp["mappa"]
            v = {**m["livelli"], **livelli} if isinstance(livelli, dict) else m["livelli"]
            self.imp["mappa"] = mappa.pulisci({**m, "livelli": v, "ordine": m["ordine"] if ordine is None else ordine})
        self.salva()

    def mappa_pezzi(self):
        with self.lock:
            return mappa.pezzi(self.luci(), bool(self.segui))

    def _mappa(self):
        """({luce: posizione dei LED sulla mappa}, {luce: pezzo}), vuoti se la mappa è spenta."""
        m = self.imp["mappa"]
        if not m["attiva"]:
            return {}, {}
        luci = self.luci()
        chiave = (m, *((l, len(l.pos)) for l in luci), bool(self.segui))
        if self._proiezione[0] != chiave:
            v = mappa.pezzi(luci, bool(self.segui))
            self._proiezione = (chiave, mappa.proietta(m, v), {p["luce"]: p for p in v})
        return self._proiezione[1:]

    # ---------- luci ----------
    def luci(self):
        return [*self.orgb.values(), *self.gv.values(), *(l for l in self.tu.values() if l.striscia.pronta)]

    def cerca(self, permesso=False):
        with self.lock:
            if self.cercando:
                return
            self.cercando, self.avviso = True, ""
        threading.Thread(target=self._cerca, args=(permesso,), daemon=True).start()

    def _cerca(self, permesso):
        try:
            self._cerca_govee()
            self._cerca_disturbi()
            self._cerca_openrgb(permesso)
        except Exception as e:
            self.avviso = f"La ricerca si è interrotta ({type(e).__name__}). Premi Cerca di nuovo."
        finally:
            self.cercando = False
        if self.rifai and self.vivo:                     # è caduto proprio mentre cercavo
            self.rifai = False
            self.cerca()

    def _cerca_disturbi(self):
        try:
            self.disturbi = list(programmi.aperti(self._miei()))
        except OSError:
            pass

    # ---------- strisce Tuya ----------
    def _tuya_avvia(self, id):
        d = self.imp["tuya"][id]
        try:
            chiave = tuya.decifra(d["chiave"])
        except (OSError, ValueError):                    # impostazioni copiate da un altro PC
            chiave = ""
        s = tuya.Striscia(id, chiave, d["ip"], d["versione"], self._tuya_trovata)
        l = Luce(id, d["nome"], "Wi-Fi", np.array([0.5]), s.colors, 4)
        l.striscia, l.lenta, l.soglia = s, True, 3       # un colore solo per tutta la striscia
        if not chiave:
            s.ko, s.stato = True, "La chiave salvata non si legge su questo PC: togli la striscia e aggiungila di nuovo."
        self.tu = {**self.tu, id: l}
        if chiave:
            s.start()
        return s

    def _tuya_trovata(self, s):
        if s.id in self.imp["tuya"]:
            self.imp["tuya"][s.id].update(ip=s.ip, versione=s.versione)
            self.salva()

    def tuya_aggiungi(self, id, chiave, nome, ip, versione):
        """Restituisce l'errore, o niente. Se la chiave non va, la striscia non resta salvata."""
        self.tuya_togli(id)
        self.imp["tuya"][id] = {"nome": nome, "ip": ip, "versione": versione, "chiave": tuya.cifra(chiave)}
        s = self._tuya_avvia(id)
        s.provata.wait(40)
        if s.pronta:
            self.salva()
            return None
        self.tuya_togli(id)
        return s.stato.replace(" Riprovo da solo.", "")

    def tuya_togli(self, id):
        l = self.tu.get(id)
        self.tu = {k: v for k, v in self.tu.items() if k != id}
        if l:
            l.striscia.ferma()
        self.imp["tuya"].pop(id, None)
        self.salva()

    def _cerca_govee(self):
        trovate = govee.cerca()
        if trovate is None:
            self.avviso = "Un altro programma sta già comandando le Govee. Chiudilo e premi Cerca di nuovo."
            return
        for ip, modello in sorted(trovate.items()):
            if ip not in self.gv:
                g = govee.GoveeLan(ip)
                g.start()
                uguali = sum(l.nome.startswith(f"Govee {modello}") for l in self.gv.values())
                nome = f"Govee {modello}" + (f" ({uguali + 1})" if uguali else "")
                self.gv = {**self.gv, ip: Luce(ip, nome, "Wi-Fi", np.linspace(0, 1, 10), g.colors)}
                self.gv[ip].govee = g

    def _collega(self):
        try:
            # protocollo 3: dal 4 la libreria chiede i plugin, e OpenRGB senza finestra non risponde (10 s persi)
            return OpenRGBClient("127.0.0.1", PORTA, "DOKU", 3)
        except Exception:
            return None

    def _cerca_openrgb(self, permesso):
        exe = _exe()
        c = None if permesso else self._collega()
        if c is None:
            if exe is None:
                self.avviso = "Manca OpenRGB, il componente che comanda le luci del PC. Senza funzionano solo le luci Wi-Fi."
                return
            avvio = time.time()
            if permesso:                                 # si chiede una volta sola: poi ci pensa l'attività di Windows
                self._stacca()
                self._ferma_openrgb()
                if not perm.chiedi():
                    self.avviso = "Permesso non dato: la RAM resta fuori, le altre luci funzionano."
                self.ram_auto = perm.pronto()
                avvio = time.time()
            self.admin = self.ram_auto and perm.avvia() and self._partito()
            if not self.admin:
                # OpenRGB chiede sempre di girare come amministratore: qui lo apro da utente normale,
                # che basta per i dispositivi USB (il permesso serve solo per la RAM e per alcune schede madri)
                self.proc = subprocess.Popen([str(exe), *ARG_OPENRGB], cwd=exe.parent,
                                             env={**os.environ, "__COMPAT_LAYER": "RunAsInvoker"},
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                             creationflags=NASCOSTO)
            self._aspetta_rilevamento(avvio)
        # se OpenRGB era già aperto può stare ancora cercando: guardo finché l'elenco non si ferma
        fine, uguali, visti = time.monotonic() + 40, 0, -1
        while self.vivo and not self.rifai and time.monotonic() < fine and (uguali < 2 or "Detection completed" not in ram.registro()):
            c = c or self._collega()
            if c is not None:
                n = len(c.devices)
                if n != visti:
                    visti, uguali = n, 0
                    self._usa(c)
                else:
                    uguali += 1
                    c.disconnect()
                c = None
            time.sleep(1.5)
        if self.rifai:
            return
        self.admin = self.admin or any(l.ram for l in self.orgb.values())      # la RAM si vede solo da amministratore
        threading.Thread(target=self._ritardatari, args=(visti,), daemon=True).start()
        if self.admin and not any(l.ram for l in self.orgb.values()):
            self.avviso = ram.perche(ram.moduli(), ram.manca_pawnio(), ram.registro())
        if visti < 0:
            self.avviso = "OpenRGB, che comanda le luci del PC, non risponde. Premi Cerca di nuovo; se non basta, riavvia il PC."

    @staticmethod
    def _partito():
        """L'attività di Windows ha davvero aperto OpenRGB? (Se no, meglio subito quello normale che aspettare.)"""
        for _ in range(12):
            if programmi.aperti().get("Un altro OpenRGB"):
                return True
            time.sleep(0.5)
        return False

    def _ritardatari(self, visti):
        """Per tre minuti guarda se compare qualcos'altro: un mouse che si sveglia, una scheda lenta a rispondere."""
        for _ in range(18):
            time.sleep(10)
            if not self.vivo or self.cercando or not self.client:
                return
            c = self._collega()
            if c is None:
                return
            if len(c.devices) != visti:
                visti = len(c.devices)
                self._usa(c)
            else:
                c.disconnect()

    def togli_ram(self):
        """Toglie l'avvio automatico della RAM (chiede il permesso a Windows)."""
        self._stacca()
        perm.togli()
        self.ram_auto = perm.pronto()
        self.admin = False
        self.cerca()

    def _aspetta_rilevamento(self, avvio):
        """Collegarsi mentre OpenRGB cerca i dispositivi blocca tutti e due per 10 secondi: aspetto
        che nel suo registro compaia "Detection completed" (o al massimo 40 secondi: un mouse senza fili addormentato lo rallenta)."""
        cartella, fine = Path(os.environ["APPDATA"]) / "OpenRGB" / "logs", time.monotonic() + 40
        while self.vivo and time.monotonic() < fine:
            time.sleep(0.4)
            if self.proc and self.proc.poll() is not None:
                return
            try:
                nuovi = [f for f in cartella.glob("OpenRGB_*.log") if f.stat().st_mtime >= avvio]
                if any("Detection completed" in f.read_text("utf-8", errors="replace") for f in nuovi
                       if f.stat().st_ctime >= avvio - 1):
                    return
            except OSError:
                pass

    def presa(self, id, i, n):
        """L'utente ha detto quanti LED ci sono su una presa."""
        with self.lock:
            l = self.orgb.get(id)
            p = next((p for p in l.prese if p["i"] == i), None) if l else None
            if p is None:
                return
            self.imp["dispositivi"].setdefault(id, {}).setdefault("prese", {})[str(i)] = max(0, min(int(n), p["max"]))
        self.salva()
        c = self._collega()
        if c:
            self._usa(c)

    def _misura_prese(self, client):
        """Applica i LED per presa scelti dall'utente. True = qualcosa è cambiato, l'elenco va riletto."""
        cambiato = False
        for nome, dev in self._nomi(client):
            for p in prese(dev):
                n = self.imp["dispositivi"].get(nome, {}).get("prese", {}).get(str(p["i"]))
                if n is not None and n != p["led"]:
                    c = client.comms
                    c.send_header(dev.device_id, PacketType.RGBCONTROLLER_RESIZEZONE, 8)
                    c.send_data(struct.pack("ii", p["i"], n))
                    cambiato = True
        return cambiato

    @staticmethod
    def _nomi(client):
        """I dispositivi con un nome diverso per ognuno. Le luci in rete le comando io, non OpenRGB."""
        visti = {}
        for dev in client.devices:
            if (dev.metadata.location or "").startswith("IP:") or not (len(dev.leds) or prese(dev)):
                continue
            nome = dev.name.strip()
            visti[nome] = k = visti.get(nome, 0) + 1
            yield (f"{nome} ({k})" if k > 1 else nome), dev

    def _usa(self, client):
        """Passa a questa connessione e rifà l'elenco delle luci del PC."""
        if self._misura_prese(client):
            time.sleep(0.6)
            nuovo = self._collega()
            if nuovo:
                client.disconnect()
                client = nuovo
        nuove = {}
        for nome, dev in self._nomi(client):
            gpu = msi.scheda() if dev.type == DeviceType.GPU and "MSI GPU V2" in (dev.metadata.description or "") else None
            if gpu:                                      # questa la comando io: vedi msi.py
                manda = gpu.manda
            else:
                try:
                    dev.set_mode("direct")
                except Exception:
                    pass
                manda = lambda rgb, d=dev: d.set_colors([RGBColor(*c) for c in rgb], fast=True)
            x, y, alto = posizioni(dev)
            nuove[nome] = Luce(nome, nome, "PC", x, manda,
                               LENTISSIMO if dev.type == DeviceType.GPU and nome.upper().startswith("MSI") else
                               15 if dev.type in LENTI or "monitor" in nome.lower() else FPS, prese(dev), dev.type == DeviceType.DRAM,
                               {DeviceType.GPU: "gpu", DeviceType.DRAM: "ram", DeviceType.MOTHERBOARD: "madre"}.get(dev.type, ""))
            if alto:
                nuove[nome].y, nuove[nome].alto = y, alto
            nuove[nome].parti = parti(dev)
            nuove[nome].modi, nuove[nome].scheda = msi.MODI if gpu else 1, gpu
        with self.lock:                                  # mai a metà di un fotogramma
            vecchio, self.client, self.orgb = self.client, client, nuove
        if vecchio:
            try:
                vecchio.disconnect()
            except Exception:
                pass

    def _stacca(self):
        c, self.client, self.orgb = self.client, None, {}
        if c:
            try:
                c.disconnect()
            except Exception:
                pass

    def _ferma_openrgb(self):
        if self.proc and self.proc.poll() is None:       # solo quello che ho aperto io
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                pass
        self.proc = None

    def _miei(self):
        """I processi di OpenRGB aperti da DOKU. None = l'ho aperto col permesso di amministratore, il pid non lo so."""
        return None if self.admin else {self.proc.pid} if self.proc else set()

    def programmi(self):
        """Gli altri programmi aperti che controllano i LED."""
        self._cerca_disturbi()
        return [{"nome": n, "nota": programmi.PROGRAMMI[n][0]} for n in self.disturbi]

    def chiudi_programmi(self, nomi):
        """Chiude quelli scelti e riprende il comando delle luci. Restituisce quelli che non si sono chiusi."""
        rimasti = programmi.chiudi(set(nomi), self._miei())
        self._cerca_disturbi()
        self.sincronizza()
        return rimasti

    def sincronizza(self):
        """Riprende il comando di tutte le luci e le fa ripartire insieme, dallo stesso istante."""
        self.imp["acceso"] = True
        if not self.cercando:
            c = self._collega()
            if c:
                self._usa(c)                             # rilegge l'elenco e rimette ogni luce in modalità diretta
            else:
                self.cerca()
        with self.lock:
            m = time.monotonic()
            for l in self.luci():
                l.nata, l.insieme, l.quando, l.ultimo, l.eff = m, True, 0.0, None, None
            for l in self.gv.values():
                l.govee._rearm = [m]                     # rientra nello streaming, se l'app Govee l'aveva fatta uscire
            for l in self.tu.values():
                l.striscia.riparti()                     # se l'app Tuya l'aveva messa su un'altra modalità
            self.inizio, self.prima = time.time(), None
        self.salva()
        threading.Thread(target=self._cerca_govee, daemon=True).start()      # quelle accese dopo DOKU

    # ---------- disegno ----------
    def colori(self, pos, ora):
        s = self.imp["scena"]
        col = disegna(s["effetto"], tavolozza(s), s["velocita"], pos, ora - self.inizio) * s["forza"]
        if self.prima:
            v, inizio, quando = self.prima
            f = (ora - quando) / 0.45
            if f >= 1:
                self.prima = None
            else:
                f = max(0.0, f)
                f = f * f * (3 - 2 * f)
                col = disegna(v["effetto"], tavolozza(v), v["velocita"], pos, ora - inizio) * v["forza"] * (1 - f) + col * f
        return col

    def mouse_segui(self, si):
        """Il mouse Fnatic segue le luci, o smette. Restituisce l'errore, o niente."""
        if self.segui:
            self.segui.fermare()
            self.segui = None
        self.imp["mouse_segue"] = bool(si)
        self.salva()
        if si:
            self.segui = bolt.Segui(self._mouse_colore)
            self.segui.start()

    def mouse_da_solo(self, fai):
        """Mentre segue le luci il mouse è occupato: smette un momento, fa, e riprende."""
        s = self.segui
        if s:
            s.fermare()
        try:
            return fai()
        finally:
            if s and self.segui is s and not s.guasto:
                self.segui = bolt.Segui(self._mouse_colore)
                self.segui.start()

    def _mouse_colore(self):
        with self.lock:
            return [int(x) for x in self._tinta(self.uno(time.time(), self._mappa()[0].get("mouse")), self.livello * self.imp["luminosita"])[0]]

    def uno(self, ora, dove=None):
        """Il colore per una luce con un punto solo (le schede video MSI). Dalla scena prende il centro, così le onde ci passano sopra
        a tempo con le altre luci: la media di un'onda resta quasi ferma. Musica e CS2 invece li riassume tutti."""
        largo = np.linspace(0, 1, 9)
        c = 0.5 if dove is None else min(0.9, max(0.1, float(np.mean(dove))))      # sulla mappa: il punto dove sta
        return self.tutto(largo, ora, np.linspace(c - 0.1, c + 0.1, 9)).mean(axis=0, keepdims=True)

    def mossa(self, p):
        """L'effetto che la scheda video deve muovere da sola: (effetto, tre colori, veloce, contrario), o None se comanda DOKU."""
        if p["effetto"] in msi.EFFETTI:
            return p["effetto"], np.array(p["colori"], float), 1.0, p["veloce"], p["contrario"]
        s = self.imp["scena"]
        if p["effetto"] != "doku" or self.peso > 0 or self.peso_m > 0 or s["effetto"] not in (*MOSSE, "mio"):
            return None
        if s["effetto"] == "mio":
            m = livelli.mossa(s["livelli"], s["velocita"])
            return m and (m[0], self._tre(m[1], m[0]), s["forza"], *m[2:])
        c = np.array([[255, 0, 0], [0, 255, 0], [0, 0, 255]] if s["effetto"] in ("arcobaleno", "wave") else s["colori"], float)
        return MOSSE[s["effetto"]], self._tre(c, MOSSE[s["effetto"]]), s["forza"], s["velocita"] >= 1, False

    @staticmethod
    def _tre(c, nome):
        """I tre colori che la scheda sa tenere."""
        c = np.asarray(c, float)
        if len(c) == 1 and nome == "onda":
            c = np.concatenate([c, c * 0.35])
        return c[np.linspace(0, len(c) - 1, 3).round().astype(int)] if len(c) > 2 else np.array([c[0], c[-1], (c[0] + c[-1]) / 2])

    def colore_calmo(self):
        """Per le strisce che non reggono le animazioni: il primo colore della scena o della musica. In CS2 la squadra, e il rosso con la bomba."""
        if self.gioca() and self.gioco == "cs2":
            s = self.cs2.situazione()
            c = cs2.ROSSO if s["bomba"] is not None else cs2.SQUADRA.get(s["squadra"], cs2.SQUADRA[""])[0]
            return np.array([c], float)
        if self.imp["musica"]["attiva"] and not self.gioca():
            return np.array(musica.per_schermo(self.imp["musica"])["colori"][:1], float)
        s = self.imp["scena"]
        return np.array(s["colori"][:1], float) * s["forza"]

    def tutto(self, pos, ora, scena=None):
        """La scena, la musica oppure il gioco (che vince su tutti), con una dissolvenza tra l'uno e l'altro."""
        col = self.colori(pos if scena is None else scena, ora) if self.peso < 1 and self.peso_m < 1 else 0.0
        if self.peso_m > 0 and self.peso < 1:
            col = col * (1 - self.peso_m) + self.musica.colori(pos) * self.peso_m
        if self.peso > 0:
            col = col * (1 - self.peso) + getattr(self, self.gioco).colori(pos, self.imp[self.gioco]["morbido"]) * self.peso
        return col

    def gioca(self):
        """Comanda un gioco? Se comandano tutti e due (una prova) resta quello di adesso."""
        su = [g for g in ("cs2", "gta") if getattr(self, g).comanda(self.imp[g]["attivo"])]
        if su and self.gioco not in su:
            self.gioco = su[0]
        return bool(su)

    @staticmethod
    def entrata(col, pos, e):
        """Quando una luce si collega: il rosso si apre dal centro e dietro compare la scena (1,6 secondi)."""
        d = np.abs(pos - 0.5) * 2
        fronte, dietro = e / 0.7, (e - 0.55) / 0.8
        rosso = np.clip((fronte - d) / 0.2, 0, 1)[:, None] * np.array([255.0, 10, 30])
        scena = np.clip((dietro * 1.25 - d) / 0.25, 0, 1)[:, None]
        return rosso * (1 - scena) + col * scena

    @staticmethod
    def _tinta(col, k):
        """Sui LED i colori escono slavati: rendo la tinta più satura senza toccare la luminosità."""
        c = np.clip(col, 0, 255) / 255.0
        v = c.max(axis=1, keepdims=True)
        t = np.divide(c, v, out=np.zeros_like(c), where=v > 0) ** 1.8
        return np.clip((t * v * 255 * k).round(), 0, 255).astype(int)

    def _giro(self):
        prossimo = time.monotonic()
        while self.vivo:
            prossimo = max(prossimo + 1 / FPS, time.monotonic())
            try:
                self._fotogramma()
            except Exception as e:
                self.avviso = f"Un fotogramma non è riuscito ({type(e).__name__}: {e})"
            time.sleep(max(0.0, prossimo - time.monotonic()))

    def _fotogramma(self):
        ora, m = time.time(), time.monotonic()
        meta = 1.0 if self.imp["acceso"] else 0.0
        self.livello += np.clip(meta - self.livello, -0.1, 0.1)
        self.peso = min(1.0, max(0.0, self.peso + (0.12 if self.gioca() else -0.06)))
        suona = self.imp["acceso"] and self.imp["musica"]["attiva"]
        self.musica.aggiorna(suona)
        self.peso_m = min(1.0, max(0.0, self.peso_m + (0.08 if suona else -0.08)))
        with self.lock:
            dove, suoi = self._mappa()
            for l in self.luci():
                if not len(l.pos) or m - l.quando < (0 if l.scheda else 1 / l.fps) - 0.005:
                    continue
                d = self.imp["dispositivi"].get(l.id, {})
                p = punti(d) if l.scheda else PUNTI
                mossa = self.mossa(p) if l.scheda else None
                if mossa and l.id in suoi and p["effetto"] == "doku" and mossa[0] == "onda":
                    mossa = (*mossa[:4], mossa[4] != mappa.contraria(self.imp["mappa"], suoi[l.id]))
                if mossa and self.imp["acceso"] and d.get("attiva", True) and m >= l.lampo:
                    forza = max(1, round(100 * self.imp["luminosita"] * d.get("luminosita", 1.0) * mossa[2]))
                    e = (mossa[0], self._tinta(mossa[1], 1.0).astype(int).tolist(), forza, *mossa[3:])
                    if e != l.eff and m - l.quando > 0.995:      # ogni volta riparte da capo
                        l.scheda.effetto(*e)
                        l.eff, l.ultimo, l.quando = e, None, m
                    continue
                l.eff = None
                if l.lenta:
                    if m < l.lampo:                      # acceso un secondo, spento un secondo
                        c = np.full(3, 255 * int((l.lampo - m) % 2 < 1))
                    else:
                        k = self.livello * self.imp["luminosita"] * d.get("luminosita", 1.0) * d.get("attiva", True)
                        tinta = np.array(p["colori"][:1], float) if p["effetto"] == "fisso" else self.colore_calmo() if getattr(getattr(l, "striscia", None), "calma", False) else self.uno(ora + (l.scheda.ritardo if l.scheda else 0), dove.get(l.id))
                        c = self._tinta(tinta, k)[0]
                    rgb = np.tile(c.astype(int), (len(l.pos), 1))
                    v = l.ultimo and np.frombuffer(l.ultimo, rgb.dtype)[:3]
                    if l.ultimo and np.abs(c - v).max() < ((8 if self.peso > 0 else 1) if l.scheda or not c.any() else l.soglia):
                        continue
                elif m < l.lampo:                        # "Quale è?": tre bagliori bianchi
                    b = 0.5 - 0.5 * np.cos((l.lampo - m) * 2 * np.pi / 0.8)
                    rgb = np.full((len(l.pos), 3), int(255 * b))
                    if l.parte:
                        rgb[:l.parte[0]] = rgb[sum(l.parte):] = 0
                else:
                    pos = dove[l.id] if l.id in dove else l.verso(angolo(d))
                    k = self.livello * self.imp["luminosita"] * d.get("luminosita", 1.0) * d.get("attiva", True)
                    col = self.tutto(pos, ora)
                    if m - l.nata < 1.6 and (self.imp["entrata"] or l.insieme):
                        col = self.entrata(col, pos, m - l.nata)
                    rgb = self._tinta(col, k)
                chiave = rgb.tobytes()
                if chiave == l.ultimo and m - l.quando < (0.3 if l.tipo == "Wi-Fi" else 1.0):
                    continue
                l.ultimo, l.quando = chiave, m
                try:
                    l.manda(rgb.tolist())
                except Exception:
                    if l.tipo == "PC":
                        self._caduto()
                        break

    def _caduto(self):
        """OpenRGB si è chiuso: lo riapro da solo, ma non più di 3 volte in 5 minuti."""
        self._stacca()
        m = time.monotonic()
        self.cadute = [t for t in self.cadute if m - t < 300] + [m]
        if len(self.cadute) <= 3:
            if self.cercando:
                self.rifai = True
            else:
                self.cerca()
        else:
            self.avviso = "Il collegamento con le luci del PC continua a cadere. Premi Cerca di nuovo."

    def chiudi(self):
        if not self.vivo:
            return
        if self.imp["alla_chiusura"] == "spegni":
            era, self.imp["acceso"] = self.imp["acceso"], False
            time.sleep(0.6)
            self.imp["acceso"] = era                     # alla prossima apertura riparte com'era
        if self.segui:
            self.segui.fermare()                         # il mouse torna alla luce che ha salvata
        self.vivo = False
        self.steam.ferma()
        self.giro.join(1)
        self.posta.ferma()
        self.schermo.chiudi()
        if self.imp["alla_chiusura"] == "spegni":        # le lentissime potrebbero non aver ancora ricevuto il nero
            for l in self.luci():
                if l.lenta:
                    try:
                        l.manda([[0, 0, 0]] * len(l.pos))
                        time.sleep(0.5)
                    except Exception:
                        pass
        if self._salva_t:
            self._salva_t.cancel()
        self._scrivi()
        for l in self.gv.values():
            l.govee.stop()
        for l in self.tu.values():
            l.striscia.ferma(self.imp["alla_chiusura"] == "spegni")
        self._stacca()
        self._ferma_openrgb()
        if self.ram_auto:
            perm.ferma()

    def stato(self):
        with self.lock:
            i = self.imp
            return {"acceso": i["acceso"], "luminosita": i["luminosita"], "scena": i["scena"], "inizio": self.inizio,
                    "mie": i["mie"], "alla_chiusura": i["alla_chiusura"], "cercando": self.cercando, "avviso": self.avviso,
                    "entrata": i["entrata"], "aspetto": i["aspetto"], "mappa": i["mappa"]["attiva"], "aggiorna": i["aggiorna"], "gioco": self.gioca(), "gta": self.gta.stato(), "cs2": {**self.cs2.stato(i["cs2"]["attivo"]), "attivo": i["cs2"]["attivo"], "morbido": i["cs2"]["morbido"]},
                    "musica": {**i["musica"], "uscite": self.musica.uscite}, "schermo": self.schermo.stato(), "steam": self.steam.stato(), "posta": {**self.posta.stato(), "vista": i["posta"]["vista"]}, "disturbi": self.disturbi, "admin": self.admin, "ram_auto": self.ram_auto, "ram": any(l.ram for l in self.orgb.values()),
                    "luci": [{"id": l.id, "nome": l.nome, "tipo": l.tipo, "led": len(l.pos), "prese": l.prese, "pezzo": l.pezzo, "modi": l.modi,
                              "attiva": True, "luminosita": 1.0, "righe": l.y is not None, "punti": punti(i["dispositivi"].get(l.id, {})) if l.scheda else None,
                              **{k: v for k, v in i["dispositivi"].get(l.id, {}).items() if k not in ("prese", "inverti", "punti")}, "angolo": angolo(i["dispositivi"].get(l.id, {}))} for l in self.luci()]}
