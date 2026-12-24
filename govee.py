"""Govee in rete locale (LAN Control), senza passare da OpenRGB.

OpenRGB non conosce H6046/H618C e le tratta come un LED solo. Qui uso il
protocollo "razer" del LAN API Govee (quello di Razer Chroma/DreamView):
si mandano N colori e il dispositivo li stende su tutti i suoi segmenti, con
la sfumatura fatta da lui. Pacchetto: BB 00 <len> B0 <sfumatura> <n> RGB*n <xor>,
in base64, dentro {"msg":{"cmd":"razer","data":{"pt":...}}} sulla porta UDP 4003.
"""
import base64
import json
import socket
import threading
import time

PORT = 4003
# Il programma disegna a 30 fps: le Govee ricevono ogni fotogramma, a ritmo
# regolare. (Un limite a 20 con fotogrammi a 30 dava intervalli alterni
# 33/66 ms, ed era quello lo scatto.) Il margine evita solo doppi invii.
MIN_GAP = 1 / 45
# "Entra in modalità streaming" fa resettare la Govee per un istante: si vede come un
# lampo bianco. Se la Govee esce dallo streaming resta ferma sulla sua scena, quindi:
# dopo ogni pausa lo rimando subito (IDLE_REARM), e per sicurezza ogni 5 minuti, ma
# solo in un momento in cui la luce è quasi spenta, dove il reset non si vede; se in
# altri 5 minuti un momento buio non arriva (es. Cinema, sempre accesa bassa), lo mando
# lo stesso. Prima era ogni ~20 s: con la luce sempre accesa il lampo si vedeva ogni 23 s.
KEEPALIVE = 300.0       # ripeto il comando al massimo ogni 5 minuti...
KEEPALIVE_WAIT = 300.0  # ...aspettando fino ad altri 5 minuti un momento buio
IDLE_REARM = 2.0      # dopo una pausa senza colori la Govee esce dallo streaming: lo ri-attivo
DARK = 25             # sotto questo valore (0-255) la luce conta come "quasi spenta"
RESEND_AFTER_ON = 0.06  # dopo il reset rimando il colore: il primo può andare perso
REARM_AFTER_START = (1.0, 3.0, 10.0)
REFRESH = 0.4         # ogni quanto ripeto il colore anche se non è cambiato
# Quando la Govee esce dallo streaming (accesa dall'app Govee o dal pulsante, una scena
# scelta nell'app, OpenRGB che la scopre in rete) ignora i colori finché non la riattivo.
# Per accorgermene subito le chiedo lo stato ogni STATUS_EVERY secondi: in streaming
# risponde accesa, luminosità 100 e colore nero; se risponde altro è uscita. Con la scena
# dell'app risponde uguale, quindi conta soprattutto il passaggio da spenta ad accesa.
# (La domanda non la fa lampeggiare, al contrario del comando di streaming.)
STATUS_EVERY = 2.0
STATUS_PORT = 4002    # le Govee rispondono sempre su questa porta
# Se lo stato resta uguale (la Govee continua a dire il colore dell'app anche mentre
# prende i nostri colori) non la riavvio a ripetizione: ogni riavvio è un reset visibile
# e rompe gli effetti. Riparto solo se lo stato cambia, e al massimo ogni RESTART_GAP s.
RESTART_GAP = 30.0
_ON = base64.b64encode(bytes([0xBB, 0x00, 0x01, 0xB1, 0x01, 0x0A])).decode()
_OFF = base64.b64encode(bytes([0xBB, 0x00, 0x01, 0xB1, 0x00, 0x0B])).decode()


def _log(*_):
    pass


def _frame(colors, gradient=True):
    n = len(colors)
    pkt = bytearray([0xBB, 0x00, 2 + 3 * n, 0xB0, 1 if gradient else 0, n])
    for r, g, b in colors:
        pkt += bytes((int(r), int(g), int(b)))
    x = 0
    for byte in pkt:
        x ^= byte
    pkt.append(x)
    return base64.b64encode(bytes(pkt)).decode()


class _Status:
    """Un'unica porta 4002 per tutte le Govee: manda le domande e smista le risposte per IP."""
    _lock = threading.Lock()
    _inst = None

    def __init__(self):
        self.replies = {}           # ip -> (quando, data)
        self.found = {}             # ip -> modello
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("", STATUS_PORT))
        threading.Thread(target=self._listen, daemon=True).start()

    @classmethod
    def get(cls):
        with cls._lock:
            if cls._inst is None:
                try:
                    cls._inst = cls()
                except OSError:      # porta occupata: niente controllo, resta il keepalive
                    cls._inst = False
            return cls._inst or None

    def _listen(self):
        while True:
            try:
                d, (ip, _) = self.sock.recvfrom(2048)
                m = json.loads(d).get("msg", {})
                if m.get("cmd") == "scan" and (m.get("data") or {}).get("ip"):
                    self.found[m["data"]["ip"]] = m["data"].get("sku") or "Govee"
                if m.get("cmd") == "devStatus":
                    self.replies[ip] = (time.monotonic(), m.get("data") or {})
            except (OSError, ValueError, AttributeError):
                time.sleep(0.2)

    def ask(self, ip):
        try:
            self.sock.sendto(b'{"msg":{"cmd":"devStatus","data":{}}}', (ip, 4003))
        except OSError:
            pass


class GoveeLan:
    """protocol: "stream" = più colori sfumati (razer), "color" = un colore solo
    per tutta la luce col comando base "colorwc", per i modelli che non
    accettano lo streaming."""

    def __init__(self, ip, gradient=True, protocol="stream"):
        self.ip = ip
        self.gradient = gradient
        self.protocol = protocol
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._last = None
        self._sent_at = 0.0
        self._on_at = 0.0
        self._resend_at = None
        self._asked_at = 0.0
        self._seen = 0.0            # l'ultima risposta allo stato già guardata

    def _send(self, cmd, data):
        msg = json.dumps({"msg": {"cmd": cmd, "data": data}}).encode()
        try:
            self.sock.sendto(msg, (self.ip, PORT))
        except OSError:
            pass

    def start(self):
        self._send("turn", {"value": 1})
        self._send("brightness", {"value": 100})  # la luminosità la gestisce il programma
        if self.protocol == "stream":
            # priorità al programma: cancello la scena/colore scelti nell'app Govee (o
            # DreamView, musica...). Così la luce non ci torna sopra e lo stato che risponde
            # torna "nero", che è come riconosco che sta prendendo i nostri colori.
            self._send("colorwc", {"color": {"r": 0, "g": 0, "b": 0}, "colorTemInKelvin": 0})
        if self.protocol == "stream":
            self._send("razer", {"pt": _ON})
        self._on_at = time.monotonic()
        self._resend_at = self._on_at + RESEND_AFTER_ON
        # subito dopo "turn" la Govee a volte torna alla scena dell'app e ignora lo streaming
        # (succedeva a ogni avvio del programma): lo richiedo dopo 1, 3 e 10 secondi
        self._rearm = [self._on_at + d for d in REARM_AFTER_START]

    def colors(self, rgb):
        now = time.monotonic()
        if self.protocol == "color":
            return self._color(rgb, now)
        force = False
        since_on = now - self._on_at
        dark = max((max(c) for c in rgb), default=0) < DARK
        idle = self._sent_at and now - self._sent_at > IDLE_REARM
        due = since_on > KEEPALIVE and (dark or since_on > KEEPALIVE + KEEPALIVE_WAIT)
        if self._left_stream(now):
            self.start()             # riaccendo e rientro nello streaming subito
            force = True
            idle = due = False
        if self.protocol == "stream" and getattr(self, "_rearm", None) and now >= self._rearm[0]:
            self._rearm.pop(0)
            self._send("razer", {"pt": _ON})
            self._resend_at = now + RESEND_AFTER_ON
        if idle or due:
            _log(self.ip, "riattivo lo streaming (" + ("pausa senza colori" if idle else "controllo ogni 5 min") + ")", {})
            self._send("razer", {"pt": _ON})
            self._on_at = now
            self._resend_at = now + RESEND_AFTER_ON
            force = True
        elif self._resend_at is not None and now >= self._resend_at:
            self._resend_at = None
            force = True
        if not force and now - self._sent_at < MIN_GAP:
            return
        key = tuple(map(tuple, rgb))
        # Un pacchetto UDP perso non deve lasciare la striscia del colore sbagliato:
        # anche se il colore non cambia lo ripeto spesso.
        if not force and key == self._last and now - self._sent_at < REFRESH:
            return
        self._last, self._sent_at = key, now
        self._send("razer", {"pt": _frame(rgb, self.gradient)})

    def _left_stream(self, now):
        st = _Status.get()
        if st is None:
            return False
        if now - self._asked_at > STATUS_EVERY:
            self._asked_at = now
            st.ask(self.ip)
        at, d = st.replies.get(self.ip, (0.0, None))
        if d is None or at <= self._seen or at < self._on_at + 0.5:   # risposta vecchia o di prima del riavvio
            return False
        self._seen = at
        was_off, self._was_off = getattr(self, "_was_off", False), d.get("onOff") == 0
        if was_off and d.get("onOff") == 1:
            _log(self.ip, "riaccesa", d)
            return True              # riaccesa dall'app o dal pulsante: riparte dalla sua scena
        c = d.get("color") or {}
        out = (d.get("onOff") == 1 and (d.get("brightness") != 100 or any(c.get(k) for k in "rgb")
                                         or d.get("colorTemInKelvin")))
        if not out:
            self._out_sig = None
            return False
        sig = json.dumps(d, sort_keys=True)
        if sig == getattr(self, "_out_sig", None) and now - getattr(self, "_out_at", 0.0) < RESTART_GAP:
            return False             # stesso stato di prima: già riavviata, non insisto
        self._out_sig, self._out_at = sig, now
        _log(self.ip, "uscita dallo streaming", d)
        return True

    def _color(self, rgb, now):
        # Il comando base è più lento da applicare: 10 al secondo bastano.
        if now - self._sent_at < 0.1:
            return
        r, g, b = (int(v) for v in max(rgb, key=lambda c: sum(c)))  # il punto più acceso
        key = (r, g, b)
        if key == self._last and now - self._sent_at < REFRESH * 2:
            return
        self._last, self._sent_at = key, now
        self._send("colorwc", {"color": {"r": r, "g": g, "b": b}, "colorTemInKelvin": 0})

    def stop(self):
        if self.protocol == "color":
            return
        self._send("razer", {"pt": _OFF})


def cerca(secondi=2.0):
    """Le Govee in rete con il "Controllo LAN" acceso: {ip: modello}. None = porta occupata da un altro programma."""
    st = _Status.get()
    if st is None:
        return None
    msg = b'{"msg":{"cmd":"scan","data":{"account_topic":"reserve"}}}'
    ips = {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    for _ in range(2):
        for ip in ips:
            try:
                st.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
                st.sock.sendto(msg, ("239.255.255.250", 4001))
            except OSError:
                pass
        time.sleep(secondi / 2)
    return dict(st.found)
