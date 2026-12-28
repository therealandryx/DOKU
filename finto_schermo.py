"""Solo per sviluppo: un RYUO IV finto (USB e adb), severo come quello vero."""
import io
import json
import socket
import struct
import tempfile
import threading
import time
from pathlib import Path

import schermo


class Usb:
    """Controlla ogni messaggio. Senza notizie per 10 secondi torna allo standby, come quello vero."""
    def __init__(self):
        self.dati = None
        self.visti, self.config, self.luce, self.ultimo, self.aperti, self.sbagliati, self.coda = [], None, 85, 0.0, 0, [], []
        self.acceso, self.sordo = time.monotonic() - 9999, 0.0                    # sordo: appena riacceso, fino a quando perde i comandi
        self.lasciati = {}                               # {video: quando ha smesso di vedersi}

    def open(self):
        self.aperti += 1
        return self

    def write(self, b):
        try:
            assert len(b) == 1025 and b[0] == 0 and b[1] == 0x5A
            v = list(schermo.risposte(b[1:]))
            assert len(v) == 1
            testa, dati = v[0].split("\r\n\r\n", 1)
            riga, *campi = testa.split("\r\n")
            m, r, uno = riga.split(" ")
            c = dict(x.split("=") for x in campi)
            assert m == "POST" and uno == "1" and len(campi) >= 2 and int(c["ContentLength"]) == len(dati.encode())
            assert r in ("conn", "config", "preset", "all", "brightness", "disconn"), r
            d = json.loads(dati) if dati else None
        except Exception as e:
            self.sbagliati.append(repr(e))
            return -1
        self.visti.append((time.monotonic(), r, d))
        self.coda.append(schermo.messaggio(1, r, {}))
        if time.monotonic() < self.sordo:
            return len(b)
        self.ultimo = time.monotonic()
        if r == "config":
            for x in (self.config or {}).get("media", []):
                self.lasciati[x] = time.monotonic()
            self.config = d["waterBlockScreen"]["id"]
            self.luce = d["waterBlockScreen"]["brightness"]
            self.partito = time.monotonic()
        elif r == "all":
            self.dati = d
        elif r == "preset":
            self.config = {**self.config, **d}
        elif r == "brightness":
            self.luce = d["value"]
        elif r == "disconn":
            self.config = None
        if r == "conn":
            self.coda.append(schermo.messaggio(1, "x", {"version": {"firmware": "V1.0.10"}}))
        return len(b)

    def read(self, n):
        return list(self.coda.pop(0)) if self.coda else []

    def close(self):
        self.aperti -= 1


class AdbFinto:
    def __init__(self, usb, porta=0):
        self.usb, self.file, self.comandi = usb, {"altro.png": b"x"}, []
        self.video = {}
        self.ciechi = 0                                  # quante volte lo schermo non trova un messaggio e resta com'era
        self.info, self.info_rotta = None, ""            # il programmino delle info: le sei caselle, o come deve fallire
        self.posti = [(120 + i % 3 * 700, 200 + i // 3 * 420) for i in range(6)]       # quelli veri non li so
        self.s = socket.create_server(("127.0.0.1", porta))
        self.porta = self.s.getsockname()[1]
        threading.Thread(target=self._giro, daemon=True).start()

    def _giro(self):
        while True:
            threading.Thread(target=self._uno, args=(self.s.accept()[0],), daemon=True).start()

    def immagine(self):
        from PIL import Image, ImageDraw, ImageFont
        u = self.usb
        viva = u.config and time.monotonic() - u.ultimo < 10
        im = Image.new("RGB", (2240, 1080), "#1a0508" if viva else "#101014")
        f = self.file.get(u.config["media"][0]) if viva else None
        if f and "posta" in u.config["media"][0] and sum(1 for _, r, d in u.visti if r == "config" and "posta" in d["waterBlockScreen"]["id"]["media"][0]) <= self.ciechi:
            f = None
        if f and f[:2] == b"\xff\xd8":
            im = Image.open(io.BytesIO(f)).convert("RGB")
        elif f and f[4:8] == b"ftyp":
            im = self._fotogramma(u.config["media"][0], f, time.monotonic() - u.partito)
        d, grande, piccolo = ImageDraw.Draw(im), ImageFont.truetype("bahnschrift.ttf", 130), ImageFont.truetype("bahnschrift.ttf", 60)
        if viva:
            for i, x in enumerate(u.config["sysinfoDisplay"]):
                if x:
                    p = self.posti[i]
                    d.text(p, x[10:] if x.startswith("Fan Speed ") else x, u.config["settings"]["titleColor"], piccolo)
                    v = u.config["settings"]["contentColor"]
                    if not (len(v) == 9 and v[1:3] == "00"):                 # #AARRGGBB trasparente
                        fan = {"Fan Speed " + q["name"]: q["value"] for q in (u.dati or {}).get("fans", [])}
                        d.text((p[0], p[1] + 80), f"{fan.get(x, '?')}RPM" if x.startswith("Fan") else "42", v, grande)
        else:
            d.text((800, 480), "STANDBY", "#666", grande)
        if self.info and self.info_rotta != "invisibile":
            self._info(d, ImageFont)
        return im

    def _info(self, d, ImageFont):
        """Più o meno come le disegna info/Info.java."""
        for i, c in enumerate(self.info["c"]):
            if len(c) < 3:
                continue
            nome, valore = ImageFont.truetype("impact.ttf", 54), ImageFont.truetype("impact.ttf", 150)
            y, tot = 85 + i % 3 * 335, sum(d.textlength(q[6:], valore) for q in c[2:])
            d.text((100 if i < 3 else 2140 - d.textlength(c[0], nome), y - 20), c[0], "#ddd", nome)
            x = 100 if i < 3 else 2140 - tot
            for q in c[2:]:
                d.text((x, y + 40), q[6:], "#" + q[:6], valore)
                x += d.textlength(q[6:], valore)
        if self.info["segno"]:
            d.rectangle((0, 0, 23, 23), "#1ee3a7")

    def _programmino(self, s):
        if self.info_rotta == "errore":
            s.sendall(b"Error: could not find class")
            return
        self.info = {"c": [], "segno": True}
        try:
            b = b""
            while p := s.recv(65536):
                primo, b = not b and not self.info["c"], b + p
                *righe, b = b.split(b"\n")
                for r in righe:
                    r = r.decode()
                    if r[0] == "C":
                        self.info["c"] = [x.split("\x1f") for x in r[1:].split("\t")]
                        assert len(self.info["c"]) == 6
                    elif r[0] == "V":
                        self.info["segno"] = False
                    else:
                        assert r == "P"
                if primo:
                    s.sendall(b"pronto\n")
        finally:
            self.info = None

    def _fotogramma(self, nome, dati, t):
        import cv2
        from PIL import Image
        if nome not in self.video:
            p = Path(tempfile.mkdtemp()) / "v.mp4"
            p.write_bytes(dati)
            self.video[nome] = cv2.VideoCapture(str(p))
        v = self.video[nome]
        n = max(1, int(v.get(cv2.CAP_PROP_FRAME_COUNT)))
        v.set(cv2.CAP_PROP_POS_FRAMES, int(t * 30) % n)
        ok, x = v.read()
        return Image.fromarray(x[:, :, ::-1]).resize((2240, 1080)) if ok else Image.new("RGB", (2240, 1080))

    def png(self):
        b, im = io.BytesIO(), self.immagine()
        im.save(b, "PNG", compress_level=1)
        return b.getvalue()

    def _uno(self, s):
        t, qui = schermo.Adb._tanti, False
        with s:
            try:
                while True:
                    c = t(s, int(t(s, 4), 16)).decode()
                    self.comandi.append(c)
                    if c == "host:devices-l":
                        r = b"TELEFONO device product:pixel model:Pixel device:pixel transport_id:1\nABC device product:cm16 model:cm16 device:cm16 transport_id:2\n"
                        s.sendall(b"OKAY%04x" % len(r) + r)
                        return
                    if c.startswith("host:transport:"):
                        assert c.endswith(":ABC"), "dispositivo sbagliato"
                        qui = True
                        s.sendall(b"OKAY")
                    elif c == "exec:screencap -p" and qui:
                        s.sendall(b"OKAY" + self.png())
                        return
                    elif c == "exec:screencap" and qui:
                        s.sendall(b"OKAY" + struct.pack("<IIII", 2240, 1080, 1, 0))
                        s.sendall(self.immagine().convert("RGBA").tobytes())
                        return
                    elif c.startswith("exec:CLASSPATH=/data/local/tmp/doku_info_") and qui:
                        assert "/data/local/tmp/" + c.split("/")[4].split()[0] in self.file and " Info 2240 1080 " in c
                        s.sendall(b"OKAY")
                        self._programmino(s)
                        return
                    elif c.startswith(("exec:stat -c '%s %n' /sdcard/pcMedia/doku_cs2*", "exec:stat -c '%s %n' /sdcard/pcMedia/doku_neon*")) and qui:
                        s.sendall(b"OKAY" + "".join(f"{len(b)} /sdcard/pcMedia/{n}\n" for n, b in list(self.file.items()) if n.startswith(c.split("/pcMedia/")[1].split("*")[0])).encode())
                        return
                    elif c.startswith("exec:stat -c '%s %n' /sdcard/pcMedia/doku_") and qui:
                        n = c.split("/pcMedia/")[1].split()[0]
                        s.sendall(b"OKAY" + (f"{len(self.file[n])} /sdcard/pcMedia/{n}\n".encode() if n in self.file else b""))
                        return
                    elif c == "reboot:" and qui:
                        s.sendall(b"OKAY")
                        u = self.usb
                        u.config, u.presente, u.acceso, u.sordo = None, False, time.monotonic(), time.monotonic() + 18
                        threading.Timer(6, lambda: setattr(u, "presente", True)).start()
                        return
                    elif c.startswith("exec:dumpsys SurfaceFlinger --list") and qui:
                        s.sendall(b"OKAY" + (b"4\n" if self.info and self.info_rotta != "sparite" else b"0\n"))
                        return
                    elif c == "exec:cat /proc/uptime" and qui:
                        s.sendall(b"OKAY" + f"{time.monotonic() - self.usb.acceso:.2f} 1.0\n".encode())
                        return
                    elif c.startswith("exec:echo acceso da ") and qui:
                        s.sendall(b"OKAY" + b"acceso da 9 1\ndiario:\nserialNumber=ABC123XYZ config doku_neon0123456789.mp4 M7ZZ12345678\n")
                        return
                    elif c == "exec:ls /sdcard/pcMedia/" and qui:
                        s.sendall(b"OKAY" + "\n".join(self.file).encode())
                        return
                    elif c.startswith("exec:rm -f /sdcard/pcMedia/doku_") and qui:
                        n, u = c.split("/pcMedia/")[1].split()[0], self.usb
                        if n in (u.config or {}).get("media", []) or time.monotonic() - u.lasciati.get(n, -99) < 3:
                            u.sbagliati.append(f"cancellato mentre si vede: {n}")
                        self.file.pop(c.rsplit("/", 1)[1], None)
                        s.sendall(b"OKAY")
                        return
                    elif c == "sync:" and qui:
                        s.sendall(b"OKAY")
                        assert t(s, 4) == b"SEND"
                        dove, b = t(s, struct.unpack("<I", t(s, 4))[0]).decode(), b""
                        while t2 := t(s, 4):
                            n = struct.unpack("<I", t(s, 4))[0]
                            if t2 == b"DONE":
                                break
                            assert t2 == b"DATA" and n <= 65536
                            b += t(s, n)
                        self.file[dove.rsplit(",", 1)[0].removeprefix("/sdcard/pcMedia/")] = b
                        s.sendall(b"OKAY" + struct.pack("<I", 0))
                    else:
                        s.sendall(b"FAIL0002no")
                        return
            except (OSError, AssertionError, ValueError):
                return


class PermessoFinto:
    """Al posto di permesso.py e del lettore dei giri: scrive giri.txt come lettore/Giri.cs."""
    def __init__(self, dato=False):
        self.dato, self.risposta, self.testo, self.partito, self.vecchio = dato, True, "ok D802 640,1210,0,815,0,0,{pompa} 0 59.6\n", False, False
        self.file = Path(tempfile.mkdtemp()) / "giri.txt"

    def giri_pronto(self):
        return self.dato

    def giri_chiedi(self):
        self.dato = self.dato or self.risposta
        self.vecchio = self.vecchio and not self.risposta
        return self.risposta

    def giri_vecchio(self):
        return self.vecchio

    def giri_avvia(self):
        if not self.partito:
            self.partito = True
            threading.Thread(target=self._scrive, daemon=True).start()
        return True

    def _scrive(self):
        while self.partito:
            self.file.write_text(self.testo.replace("{pompa}", str(2800 + int(time.time()) % 60)), "utf-8")
            time.sleep(0.5)


def monta():
    """Sostituisce la ricerca USB vera. Restituisce (usb, adb)."""
    u = Usb()
    a = AdbFinto(u)
    u.presente = True
    schermo._cerca = lambda: b"finto" if u.presente else None
    schermo._apri = lambda p: u.open()
    crea = schermo.Adb.__init__
    schermo.Adb.__init__ = lambda self, exe, casa, porta=0: crea(self, exe, casa, a.porta)
    return u, a
