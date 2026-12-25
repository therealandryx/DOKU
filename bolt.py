"""Il mouse Fnatic BOLT: un LED solo, nella rotella. Comandi letti nel programma ufficiale (Fnatic OP 2.0.31); mai provati su un mouse vero da Andrea.
SCRIVI salva nella memoria del mouse, che regge un numero limitato di scritture: quindi MAI a tempo con le scene, solo quando l'utente preme
il pulsante, come il Salva di Fnatic OP. Per seguire le scene c'è ANTEPRIMA (classe Segui), che mostra un colore senza salvarlo: Fnatic OP ce l'ha ma
non la usa, quindi all'inizio si controlla che la memoria non cambi. Nessun altro comando: quelli che iniziano con 0xA5 avviano l'aggiornamento del mouse. Se la lettura non torna come previsto non si scrive niente."""
import threading
import time

import hid

MARCA, CAVO, RICEVITORE = 0x2F0E, 0x0204, 0x0203
PROFILO, VERSIONE, LEGGI, SCRIVI, ANTEPRIMA = 0x01, 0x03, 0x07, 0x08, 0x09
LUCE = 0x01
# Le animazioni le muove il mouse da solo, quindi si scrivono una volta: (numero, 1 = colore scelto, 2 = arcobaleno).
# Fuori la luce al clic: cliccando in fretta lampeggerebbe più di 3 volte al secondo.
ANIMAZIONI = {"respiro": (2, 1), "battito": (4, 1), "arcobaleno": (3, 2)}
VELOCI = (9, 5)                                          # lenta, normale (di fabbrica). Più basso = più veloce: sotto 5 mai, non si sa quanti lampi fa
VALORI = {1: 3, 2: 5, 3: 5, 4: 5, 5: 7}                  # quanti valori ha ogni effetto: fissa, respiro, dissolvenza, battito, al clic
MINIMO = {CAVO: (1, 6, 7), RICEVITORE: (0, 81, 2)}       # sotto queste versioni anche Fnatic OP si rifiuta e chiede di aggiornare
PAUSA = 3                                                # secondi tra un salvataggio e l'altro
BLOCCO = threading.Lock()
_ultima = -PAUSA
_esito = "mai usato"
_mandati = 0                                             # colori mandati seguendo DOKU, per il rapporto
_risposte = {}                                           # per il rapporto: le ultime, come le dà il mouse


class Guaio(Exception):
    """Il testo è per l'utente."""


def trova():
    """I collegamenti del mouse che accettano comandi, prima il cavo. Non apre niente."""
    v = [d for d in hid.enumerate(MARCA) if d["product_id"] in MINIMO and d["usage_page"] == 0x00FF and d["usage"] == 1]
    return sorted(v, key=lambda d: d["product_id"] != CAVO)


def _chiedi(h, comando, *dati):
    while h.read(64, 1):                                 # risposte vecchie
        pass
    if h.write(bytes([0, comando, *dati]).ljust(65, b"\0")) < 0:
        raise Guaio("Il mouse non accetta comandi. Chiudi Fnatic OP e riprova.")
    fine = time.monotonic() + 1
    while time.monotonic() < fine:
        r = h.read(64, 200)
        if r and r[0] == comando:
            _risposte[comando] = bytes(r[:12]).hex(" ")
            return r[1:]
    raise Guaio("Il mouse non risponde: muovilo per svegliarlo e riprova.")


def _luce(h, profilo):
    r = _chiedi(h, LEGGI, profilo, LUCE)[1:]
    if len(r) < 8 or r[0] not in VALORI:
        raise Guaio("Il mouse risponde in un modo che non conosco, quindi non ho cambiato niente. Manda il rapporto ad Andrea.")
    return list(r[:1 + VALORI[r[0]]])


def _con_mouse(fai):
    global _esito
    with BLOCCO:
        try:
            v = trova()
            if not v:
                raise Guaio("Non trovo più il mouse: controlla che sia collegato.")
            h = hid.device()
            try:
                h.open_path(v[0]["path"])
            except OSError:
                raise Guaio("Il mouse è occupato da un altro programma. Chiudi Fnatic OP e riprova.") from None
            try:
                ver = tuple(_chiedi(h, VERSIONE)[:3])
                if ver < MINIMO[v[0]["product_id"]]:
                    raise Guaio("Il mouse va aggiornato: apri Fnatic OP, fai l'aggiornamento, poi chiudilo e riprova.")
                fuori = fai(h)
            finally:
                h.close()
            _esito = f"ok, versione {'.'.join(map(str, ver))}"
            return fuori
        except (Guaio, OSError, ValueError) as e:
            _esito = str(e)
            raise e if isinstance(e, Guaio) else Guaio("Il mouse si è staccato: riprova.") from None


def _salva(h, profilo, luce):
    """Scrive solo se serve, poi rilegge. Una scrittura sola: niente tentativi a raffica nella memoria del mouse."""
    global _ultima
    if _luce(h, profilo) == luce:
        return
    if time.monotonic() - _ultima < PAUSA:
        raise Guaio("Aspetta qualche secondo prima di cambiare ancora colore al mouse.")
    _ultima = time.monotonic()
    if h.write(bytes([0, SCRIVI, profilo, LUCE, *luce]).ljust(65, b"\0")) < 0:
        raise Guaio("Il mouse non ha preso il colore: riprova.")
    time.sleep(0.15)
    if _luce(h, profilo) != luce:
        raise Guaio("Il mouse non ha preso il colore. Manda il rapporto ad Andrea.")


def metti(effetto, rgb, veloce, prima, ricorda):
    """Mette un colore fermo ("fisso") o un'animazione. Prima di scrivere passa a ricorda() com'era ogni profilo toccato, {profilo: luce}: serve a rimetti()."""
    rgb = [max(0, min(255, int(x))) for x in rgb]
    if len(rgb) != 3:
        raise ValueError(rgb)
    if effetto in ANIMAZIONI:
        numero, tinta = ANIMAZIONI[effetto]
        luce = [numero, tinta, VELOCI[bool(veloce)], *rgb]
    else:
        luce = [1, *rgb]

    def fai(h):
        p = _chiedi(h, PROFILO)[0]
        if p > 3:
            raise Guaio("Il mouse risponde in un modo che non conosco, quindi non ho cambiato niente. Manda il rapporto ad Andrea.")
        com_era = _luce(h, p)
        if str(p) not in prima:
            ricorda({**prima, str(p): com_era})
        _salva(h, p, luce)
    _con_mouse(fai)


def rimetti(prima):
    """Rimette un profilo com'era. Restituisce quelli ancora da rimettere: uno per volta, per non scrivere a raffica."""
    def fai(h):
        p = str(_chiedi(h, PROFILO)[0])
        if p not in prima:
            raise Guaio("Questo profilo del mouse non l'ho mai cambiato. Passa a quello dove avevi messo il colore e riprova.")
        _salva(h, int(p), prima[p])
        return {k: v for k, v in prima.items() if k != p}
    return _con_mouse(fai)


class Segui(threading.Thread):
    """Il mouse segue DOKU: colore() dà il colore del momento. Finché gira tiene il mouse aperto: fermare() prima di metti() e rimetti()."""
    RITMO = 0.2                                          # al massimo 5 colori al secondo

    def __init__(self, colore):
        super().__init__(daemon=True)
        self.colore, self.stato, self.guasto = colore, "", False
        self._basta, self.provato = threading.Event(), threading.Event()      # provato: il primo tentativo è finito, bene o male

    def run(self):
        while not self._basta.is_set() and not self.guasto:
            try:
                _con_mouse(self._giro)
            except Guaio as e:
                self.stato = str(e)
            self.provato.set()
            self._basta.wait(5)

    def fermare(self):
        self._basta.set()
        if self.is_alive():
            self.join(4)

    def _mostra(self, h, *dati):
        if h.write(bytes([0, ANTEPRIMA, *dati]).ljust(65, b"\0")) < 0:
            raise Guaio("Il mouse si è staccato: riprovo da solo.")

    def _giro(self, h):
        global _mandati
        p = _chiedi(h, PROFILO)[0]
        if p > 3:
            raise Guaio("Il mouse risponde in un modo che non conosco, quindi non ho cambiato niente. Manda il rapporto ad Andrea.")
        prima = {i: _luce(h, i) for i in range(4)}
        try:
            c = self.colore()
            if prima[p] == [1, *c]:                      # deve essere diverso da quello salvato, altrimenti il controllo non vede niente
                c = [c[0] ^ 1, *c[1:]]
            self._mostra(h, 4, 1, 1, *c)
            time.sleep(0.15)
            if any(_luce(h, i) != v for i, v in prima.items()):
                self.guasto = True
                time.sleep(PAUSA)
                for i, v in prima.items():
                    if _luce(h, i) != v:
                        h.write(bytes([0, SCRIVI, i, LUCE, *v]).ljust(65, b"\0"))
                        time.sleep(0.15)
                raise Guaio("Questo mouse non sa seguire le luci senza consumarsi la memoria. L'ho rimesso com'era: usa le altre animazioni.")
            self.stato, quando = "", time.monotonic()
            self.provato.set()
            while not self._basta.wait(self.RITMO):
                n, m = self.colore(), time.monotonic()
                while h.read(64, 1):                     # avvisi del mouse
                    pass
                if max(abs(a - b) for a, b in zip(n, c)) >= (4 if m - quando < 1 else 1) or m - quando > 5:      # ogni 5 s lo ripeto: se si è addormentato l'ha perso
                    self._mostra(h, 4, 1, 1, *n)
                    c, quando, _mandati = n, m, _mandati + 1
        finally:
            try:
                self._mostra(h, 0xFF, 1)                 # fine dell'anteprima: torna la luce salvata
            except (Guaio, OSError, ValueError):
                pass


def pulisci(prima):
    """Quello che si legge dal file delle impostazioni: solo valori che il mouse aveva davvero."""
    byte = lambda x: isinstance(x, int) and 0 <= x <= 255
    return {k: v for k, v in (prima.items() if isinstance(prima, dict) else ())
            if k in "0123" and len(k) == 1 and isinstance(v, list) and v and all(map(byte, v)) and len(v) == 1 + VALORI.get(v[0], 99)}


def righe():
    v = trova()
    return [f"  {'cavo' if d['product_id'] == CAVO else 'ricevitore'}" for d in v] + [f"  ultimo comando: {_esito}", f"  colori mandati a tempo: {_mandati}", *(f"  risposta {x}" for x in _risposte.values())] if v else []
