"""Le schede video MSI RTX 40 e 50 (controller ITE9): DOKU le comanda da solo, attraverso il driver NVIDIA.
OpenRGB le mette in elenco solo dal modello, senza controllare che rispondano, e non dice se un comando è fallito.
Qui si scrive solo all'indirizzo 0x68 e solo nei registri che usa anche OpenRGB, mai in quello che salva nella scheda (0x3F):
riavviando il PC torna tutto com'era. Non servono permessi di amministratore."""
import ctypes
import threading
import time
from ctypes import c_int32 as S32, c_ubyte as U8, c_uint32 as U32, c_void_p as P

INDIRIZZO = 0x68
IGNOTO, MODO, R, G, B, FORZA, VELOCITA, CONTROLLO = 0x2E, 0x22, 0x30, 0x31, 0x32, 0x36, 0x38, 0x46
FERMO, FISSO = 0x1C, 0x13
COLORI = (0x27, 0x28, 0x29)  # i tre colori degli effetti: un blocco di 3 byte ciascuno, blu verde rosso
# Gli effetti della scheda, che muove da sola i suoi LED: (numero, quanti colori). Restano fuori quelli che lampeggiano (Flashing, Lightning...):
# non si può misurare quanti lampi fanno al secondo. Per lo stesso motivo non si offre la velocità massima.
EFFETTI = {"onda": (0x08, 3), "sfuma": (0x07, 3), "meteora": (0x16, 1), "ronda": (0x05, 1)}
VELOCI = (4, 2)              # lenta, normale
MODI = 3                     # quanti modi diversi di dare i comandi: se uno non accende la scheda si prova il successivo
RITMO = (0.2, 0.5, 0.5)     # secondi tra un colore e l'altro, per ogni modo. A 5 al secondo il chip segue, a 10 si blocca (misurato: OpenRGB, segnalazione 5857).
                             # I modi 1 e 2 spengono i LED per un attimo a ogni colore: più di 2 al secondo sarebbero lampi
PAUSA = 0.02                # la scheda perde i comandi troppo vicini


class _I2C(ctypes.Structure):                            # NV_I2C_INFO_V3
    _fields_ = [("version", U32), ("display_mask", U32), ("is_ddc", U8), ("dev", U8), ("reg", ctypes.POINTER(U8)), ("reg_n", U32),
                ("data", ctypes.POINTER(U8)), ("size", U32), ("speed", U32), ("khz", U32), ("port", U8), ("port_set", U32)]


class _Nv:
    def __init__(self):
        cerca = ctypes.CDLL("nvapi64.dll").nvapi_QueryInterface
        cerca.restype, cerca.argtypes = P, [U32]

        def f(id, *arg):
            p = cerca(id)
            if not p:
                raise OSError(f"NvAPI {id:08X}")
            return ctypes.CFUNCTYPE(S32, *arg)(p)
        self._enum = f(0xE5AC921F, ctypes.POINTER(P), ctypes.POINTER(S32))
        self._pci = f(0x2DDFB66E, P, *[ctypes.POINTER(U32)] * 4)
        self._scrivi = f(0x283AC65A, P, ctypes.POINTER(_I2C), ctypes.POINTER(U32))
        self._leggi = f(0x4D7B0709, P, ctypes.POINTER(_I2C), ctypes.POINTER(U32))
        if f(0x0150E828)():
            raise OSError("NvAPI non parte")

    def schede(self):
        """[(scheda, produttore, modello)] di ogni scheda video NVIDIA."""
        h, n = (P * 64)(), S32()
        if self._enum(h, ctypes.byref(n)):
            return []
        fuori = []
        for x in h[:n.value]:
            v = [U32() for _ in range(4)]
            if self._pci(x, *map(ctypes.byref, v)) == 0:
                fuori.append((x, v[1].value & 0xFFFF, v[0].value >> 16))
        return fuori

    def _xfer(self, f, h, dev, reg, val):
        r, d = U8(reg), (U8 * 32)(*(val if isinstance(val, tuple) else (val,)))
        i = _I2C(version=ctypes.sizeof(_I2C) | 3 << 16, dev=dev << 1, reg=ctypes.pointer(r), reg_n=1, data=ctypes.cast(d, ctypes.POINTER(U8)),
                 size=len(val) if isinstance(val, tuple) else 1, speed=0xFFFF, khz=0, port=1, port_set=1)
        return f(h, ctypes.byref(i), ctypes.byref(U32())), d[0]

    def scrivi(self, h, reg, val):
        return self._xfer(self._scrivi, h, INDIRIZZO, reg, val)[0]

    def leggi(self, h, reg):
        return self._xfer(self._leggi, h, INDIRIZZO, reg, 0)


class Scheda:
    """Un colore alla volta. Le scritture sono lente, quindi stanno in un filo a parte che prende sempre l'ultimo colore."""

    def __init__(self, nv, h):
        self.nv, self.h, self.modo = nv, h, 0
        self._voglio, self._sveglia = None, threading.Condition()
        self._pronta, self._ultima, self._inizio, self._ripeti = False, 0.0, 0.0, None
        self.scritture, self.errori, self.codice = 0, 0, 0
        self.prima = ""                                  # i registri com'erano prima del primo comando
        threading.Thread(target=self._giro, daemon=True).start()

    @property
    def ritmo(self):
        return RITMO[self.modo]

    @property
    def ritardo(self):
        """Quanto dopo si vede in media un colore: DOKU chiede alla scena quello che servirà allora."""
        return self.ritmo / 2 + PAUSA * (4 if self.modo == 0 else 9)

    def manda(self, rgb):
        """Si può chiamare a ogni fotogramma: il filo prende sempre l'ultimo, al ritmo che la scheda regge."""
        with self._sveglia:
            self._voglio = tuple(rgb[0])
            self._sveglia.notify()

    def effetto(self, nome, colori, forza, veloce, contrario):
        """Un effetto della scheda. Va mandato solo quando cambia qualcosa: ogni volta riparte da capo."""
        with self._sveglia:
            self._voglio = (nome, colori, max(1, min(100, int(forza))), VELOCI[bool(veloce)], bool(contrario))
            self._sveglia.notify()

    def cambia(self, modo):
        self.modo, self._pronta = int(modo) % MODI, False

    def _w(self, reg, val):
        rc = self.nv.scrivi(self.h, reg, val if isinstance(val, tuple) else int(val))
        self.scritture += 1
        if rc:
            self.errori, self.codice, self._pronta = self.errori + 1, rc, False
        time.sleep(PAUSA)

    def _colore(self, r, g, b):
        """0: come fanno le RTX 50 SUPRIM, senza mai spegnere. 1: passando dal modo fermo. 2: come 1, col registro di controllo a zero invece che a uno."""
        colore = ((R, r), (G, g), (B, b))
        if self.modo == 0:
            if not self._pronta or time.monotonic() - self._ultima > 10:
                self._pronta = True                      # se una scrittura fallisce _w lo rimette a False
                for c in ((IGNOTO, 0), (CONTROLLO, 1), (MODO, FISSO), (FORZA, 100), (VELOCITA, 0)):
                    self._w(*c)
            comandi = (*colore, (MODO, FISSO))           # il colore si vede quando si riscrive il modo
        else:
            comandi = ((CONTROLLO, 1 if self.modo == 1 else 0), (IGNOTO, 0), (FORZA, 100), (VELOCITA, 0), (MODO, FERMO), *colore, (MODO, FISSO))
        for c in comandi:
            self._w(*c)
        self._ultima = time.monotonic()

    def _effetto(self, nome, colori, forza, veloce, contrario):
        """La stessa sequenza di OpenRGB."""
        numero, quanti = EFFETTI[nome]
        self._w(CONTROLLO, 1 | 2 * contrario)
        self._w(IGNOTO, 0)
        self._w(MODO, FERMO)
        if quanti == 1:
            for reg, v in zip((R, G, B), colori[0]):
                self._w(reg, v)
        else:
            for reg, c in zip(COLORI, colori):
                self._w(reg, tuple(int(v) for v in reversed(c)))
        self._w(FORZA, forza)
        self._w(VELOCITA, veloce)
        self._w(MODO, numero)
        self._pronta = False                             # tornando a un colore va ripreparata

    def _giro(self):
        while True:
            with self._sveglia:
                while self._voglio is None:
                    if not self._sveglia.wait(1 if self._ripeti else None) and self._ripeti:
                        self._voglio = self._ripeti      # da un secondo non cambia: lo ripeto una volta, nel caso il chip l'avesse perso
                fermo = self._voglio is self._ripeti
            time.sleep(max(0.0, self._inizio + self.ritmo - time.monotonic()))
            with self._sveglia:                          # intanto può essere arrivato un colore più nuovo
                fermo = fermo and self._voglio is self._ripeti
                c, self._voglio = self._voglio, None
            self._ripeti = None if fermo or isinstance(c[0], str) or self.modo else c
            self._inizio = time.monotonic()
            try:
                self.prima = self.prima or self.registri()
                (self._effetto if isinstance(c[0], str) else self._colore)(*c)
            except OSError:
                self.errori += 1

    def registri(self):
        t = []
        for r in (MODO, IGNOTO, R, G, B, FORZA, VELOCITA, CONTROLLO):
            rc, v = self.nv.leggi(self.h, r)
            t.append(f"{r:02X}={v:02X}" if rc == 0 else f"{r:02X}=err{rc}")
        return " ".join(t)

    def righe(self):
        """Per il rapporto."""
        return [f"  modo {self.modo + 1} di {MODI}, comandi {self.scritture}, falliti {self.errori}" + (f" (codice {self.codice})" if self.errori else ""),
                f"  prima: {self.prima or 'nessun comando mandato'}", f"  ora:   {self.registri()}"]


_scheda, _cercata = None, False


def scheda():
    """La scheda MSI RTX 40/50 di questo PC, o None."""
    global _scheda, _cercata
    if not _cercata:
        _cercata = True
        try:
            nv = _Nv()
            h = next((h for h, prod, mod in nv.schede() if prod == 0x1462 and 0x2600 <= mod <= 0x2FFF), None)
            _scheda = Scheda(nv, h) if h else None
        except (OSError, AttributeError):                # niente driver NVIDIA
            pass
    return _scheda
