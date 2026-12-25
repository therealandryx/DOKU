"""Solo per sviluppo: una striscia Tuya finta (protocollo 3.3) su 127.0.0.1:6668."""
import binascii
import json
import socket
import struct
import threading

from tinytuya.core.crypto_helper import AESCipher

ID, CHIAVE = "bf00finta00striscia00", "chiavefinta12345"


class Striscia:
    def __init__(self, dps=None, musica=True):
        self.dps = dps or {"20": False, "21": "scene", "22": 1000, "24": "000003e803e8"}
        self.musica, self.colori, self.scritti, self.viva, self.conn, self.collegamenti = musica, [], [], True, None, 0
        self.s = socket.create_server(("127.0.0.1", 6668))
        threading.Thread(target=self._gira, daemon=True).start()

    def _gira(self):
        while self.viva:
            try:
                self.conn, _ = self.s.accept()
                self.collegamenti += 1
                self._parla(self.conn)
            except OSError:
                pass

    def _parla(self, c):
        aes, buf = AESCipher(CHIAVE.encode()), b""
        while True:
            d = c.recv(4096)
            if not d:
                return
            buf += d
            while len(buf) >= 16 and len(buf) >= 16 + struct.unpack(">I", buf[12:16])[0]:
                _, seq, cmd, n = struct.unpack(">IIII", buf[:16])
                p, buf = buf[16:16 + n - 8], buf[16 + n:]
                p, ris = p[15:] if p[:3] == b"3.3" else p, b""
                if cmd == 7:
                    try:
                        nuovi = json.loads(aes.decrypt(p, use_base64=False))["dps"]
                    except Exception:
                        continue
                    self.scritti.append(nuovi)
                    if "28" in nuovi:
                        self.colori.append(nuovi["28"])
                    self.dps.update({k: v for k, v in nuovi.items() if k != "28" and not (v == "music" and not self.musica)})
                elif cmd == 10:
                    ris = aes.encrypt(json.dumps({"devId": ID, "dps": self.dps}).encode(), use_base64=False)
                m = struct.pack(">IIIII", 0x55AA, seq, cmd, len(ris) + 12, 0) + ris
                c.sendall(m + struct.pack(">II", binascii.crc32(m) & 0xFFFFFFFF, 0xAA55))

    def cade(self):
        self.conn.close()

    def chiudi(self):
        self.viva = False
        self.s.close()
        if self.conn:
            self.conn.close()
