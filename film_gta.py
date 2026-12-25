"""Solo per sviluppo: le animazioni di GTA VI per il dissipatore, in film/gta*.mp4. Tramonto disegnato da zero: niente immagini del gioco.
  python film_gta.py                tutte        python film_gta.py --foto prova.png    un fotogramma di ognuna, in un foglio"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from film_neon import FPS, H, W, scrivi

QUI = Path(__file__).resolve().parent
T, DUE = 8, 2 * np.pi
#         cielo: alto, mezzo, orizzonte; sole: alto, basso; mare, palme
FILM = {"gtajason": ([(8, 16, 70), (20, 90, 190), (255, 150, 70)], [(255, 225, 130), (255, 110, 60)], (10, 60, 120)),
        "gtalucia": ([(46, 10, 84), (190, 40, 150), (255, 130, 110)], [(255, 225, 150), (255, 50, 140)], (90, 20, 110)),
        "gtasirene": ([(6, 6, 22), (16, 14, 48), (46, 26, 70)], [(120, 90, 130), (80, 40, 90)], (12, 12, 40)),
        "gtanascosto": ([(8, 3, 10), (40, 6, 18), (96, 14, 26)], [(150, 40, 40), (90, 10, 24)], (30, 6, 16)),
        "gtagiu": ([(20, 20, 22), (52, 52, 56), (104, 102, 102)], [(150, 148, 146), (96, 94, 94)], (36, 36, 40))}
ORIZZONTE = 0.68


def sfuma(u, colori):
    c = np.array(colori, np.float32)
    return np.stack([np.interp(u, np.linspace(0, 1, len(c)), c[:, i]) for i in range(3)], -1).astype(np.float32)


def palma(m, x, base, alta, q, fase, pende):
    """Tronco curvo e nove foglie che oscillano al vento."""
    vento = np.sin(DUE * (q + fase))
    p = np.linspace(0, 1, 24)
    tx, ty = x + (pende * p ** 1.8 + 0.012 * vento * p ** 2) * alta, base - alta * p
    for i in range(23):
        cv2.line(m, (int(tx[i] * 16), int(ty[i] * 16)), (int(tx[i + 1] * 16), int(ty[i + 1] * 16)), 255, max(3, int(alta * (0.032 - 0.016 * p[i]))), cv2.LINE_AA, 4)
    for j in range(11):
        a = -np.pi / 2 + (j - 5) * 0.47 + 0.05 * np.sin(DUE * (q * 2 + fase + j * 0.13))
        L = alta * (0.40 + 0.05 * (j % 3))
        s = np.linspace(0, 1, 16)
        fx, fy = tx[-1] + np.cos(a) * L * s, ty[-1] + np.sin(a) * L * s * 0.75 + L * 0.72 * s ** 2.1
        cv2.polylines(m, [np.round(np.c_[fx, fy] * 16).astype(np.int32)], False, 255, max(2, int(alta * 0.007)), cv2.LINE_AA, 4)
        for k in np.linspace(0.06, 1, 46):               # le foglioline, pendenti e più corte verso la punta
            x0, y0 = np.interp(k, s, fx), np.interp(k, s, fy)
            g = L * 0.30 * np.sin(np.pi * min(1, k * 0.86 + 0.14)) ** 0.7 + 4
            for v in (-1, 1):
                b = a * 0.35 + np.pi / 2 * 0.72 + v * (0.62 - 0.35 * k) + 0.04 * np.sin(DUE * (q * 2 + k * 2 + fase))
                x1, y1 = x0 + np.cos(b) * g * 0.8, y0 + np.sin(b) * g
                cv2.fillPoly(m, [np.round(np.array([[x0 - 3.4, y0], [x1, y1], [x0 + 3.4, y0]]) * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)


class Pittore:
    def __init__(self, nome):
        self.nome = nome
        self.cielo, self.sole, self.mare = FILM[nome]
        self.y, self.x = np.mgrid[0:H, 0:W].astype(np.float32)
        r = self.r = np.random.default_rng(5)
        self.stelle = np.c_[r.random(120) * W, r.random(120) ** 1.5 * H * 0.5, r.random(120), r.uniform(0.8, 2, 120)]
        self.case = []
        x = 0
        while x < W:                                      # la città lontana sull'orizzonte
            l = r.integers(26, 74)
            a = int(r.uniform(18, 60) + 95 * np.exp(-((x - W * 0.5) / 330) ** 2 * 0 - ((abs(x - W / 2) - 560) / 210) ** 2) * r.uniform(0.5, 1))
            self.case.append((x, l, a, r.random((a // 13 + 1, l // 11 + 1))))
            x += l + r.integers(0, 6)

    def fotogramma(self, t):
        q, nome, oy = t / T, self.nome, int(H * ORIZZONTE)
        c = sfuma(np.clip(self.y[:, 0] / oy, 0, 1) ** 1.25, self.cielo)[:, None] * np.ones((1, W, 1), np.float32)
        notte = nome in ("gtasirene", "gtanascosto")
        for x, y, f, g in self.stelle:
            v = (0.4 + 0.6 * np.sin(DUE * (q * 2 + f)) ** 2) * (150 if notte else 70)
            cv2.circle(c, (int(x), int(y)), int(round(g)), (v, v, v * 1.0), -1, cv2.LINE_AA)
        # nuvole: strisce lunghe che scorrono piano
        for i in range(7):
            yy, a = oy * (0.30 + 0.095 * i), 0.5 + 0.5 * np.sin((self.x / W * (1 + i % 3) + q * (1 if i % 2 else -1) + i * 0.31) * DUE)
            c += (np.exp(-((self.y - yy - 8 * np.sin(self.x / 170 + i)) / (5 + i)) ** 2) * a ** 3)[..., None] * np.array(self.sole[i % 2], np.float32) * 0.22
        # sole a strisce
        R, sx, sy = 238, W / 2, oy - 92
        d = np.hypot(self.x - sx, self.y - sy)
        c += np.exp(-(d / (R * 1.9)) ** 2)[..., None] * np.array(self.sole[1], np.float32) * (0.5 + 0.05 * np.sin(DUE * q))
        u = (self.y - sy + R) / (2 * R)
        righe = ((u * 9 - q * 2) % 1) > np.clip((u - 0.26) * 1.25, 0, 0.62)
        m = np.clip(R - d + 0.5, 0, 1) * cv2.GaussianBlur(np.where(righe | (u < 0.26), 1, 0).astype(np.float32), (0, 0), 0.9)
        c = c * (1 - m[..., None]) + sfuma(np.clip(u[:, 0] * 1.25, 0, 1), self.sole)[:, None] * 1.9 * m[..., None]
        # città
        for x, l, a, fin in self.case:
            c[oy - a:oy, x:x + l] = c[oy - a:oy, x:x + l] * 0.12 + np.array(self.cielo[0], np.float32) * 0.45
            if nome != "gtagiu":
                for i, j in zip(*np.where(fin > 0.66)):
                    if a - i * 13 > 12 and j * 11 + 9 < l:
                        c[oy - a + 6 + i * 13:oy - a + 11 + i * 13, x + 5 + j * 11:x + 9 + j * 11] = np.array([255, 205, 130]) * (0.55 if fin[i, j] < 0.95 else 0.35 + 0.35 * np.sin(DUE * (q + fin[i, j] * 9)) ** 2)
        if nome == "gtasirene":                           # il bagliore delle volanti: rosso da una parte, blu dall'altra, un giro ogni 2 secondi
            s = 0.5 + 0.5 * np.sin(DUE * q * 4)
            for lato, col, k in ((0.10, (255, 20, 30), s), (0.90, (30, 70, 255), 1 - s)):
                c += np.exp(-(((self.x / W - lato) / 0.34) ** 2 + ((self.y - oy) / (H * 0.5)) ** 2))[..., None] * np.array(col, np.float32) * (0.12 + 0.95 * k)
        if nome == "gtanascosto":                         # il faro dell'elicottero che cerca
            fx = W * (0.5 + 0.40 * np.sin(DUE * q))
            hx, hy, l = W * (0.5 + 0.12 * np.sin(DUE * q + 0.7)), 36, np.clip((self.y - 36) / (oy + 90 - 36), 0, 1)
            c += (np.exp(-((self.x - (hx + (fx - hx) * l)) / (10 + 120 * l)) ** 2) * (self.y > hy) * (self.y < oy + 120) * (0.75 - 0.4 * l))[..., None] * np.array([90, 130, 255], np.float32)
        # mare: il cielo riflesso, mosso
        h2 = H - oy
        yy = np.arange(h2, dtype=np.float32)[:, None]
        prof = yy / h2
        mx = self.x[:h2] + (3 + 26 * prof) * np.sin(yy * (0.55 - 0.32 * prof) + DUE * q * 3 + np.sin(self.x[:h2] / 90 + DUE * q) * 1.2)
        rif = cv2.remap(c, mx.astype(np.float32), np.clip(oy - 2 - yy * 1.9 - 3 * np.sin(yy * 0.7 - DUE * q * 4), 0, oy - 1) * np.ones((1, W), np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        c[oy:] = rif * (0.72 - 0.4 * prof[..., None]) + np.array(self.mare, np.float32) * (0.25 + 0.4 * prof[..., None])
        c[oy - 1:oy + 2] += np.array(self.sole[0], np.float32) * 0.35
        # palme davanti
        m = np.zeros((H, W), np.uint8)
        for x, a, f, p in ((120, 720, 0.0, 0.16), (330, 520, 0.3, -0.10), (1800, 760, 0.55, -0.15), (1600, 500, 0.8, 0.12)):
            palma(m, x, H + 20, a, q, f, p)
        m = (m.astype(np.float32) / 255)[..., None]
        bordo = np.array(self.cielo[0], np.float32) * 0.22
        c = c * (1 - m) + bordo * m
        v = np.clip(1.12 - 0.42 * ((self.x / W - 0.5) * 2) ** 2 - 0.25 * ((self.y / H - 0.5) * 2) ** 2, 0.3, 1)[..., None]
        c = 255 * (1 - np.exp(-np.clip(c, 0, None) * v / 170)) * 1.12
        c += (np.random.default_rng(int(t * FPS)).random((H, W, 1), np.float32) - 0.5) * 2
        return np.clip(c, 0, 255).astype(np.uint8)


def fai(nome):
    cv2.setNumThreads(2)
    p, x = Pittore(nome), scrivi(QUI / "film" / f"{nome}.mp4", W, H, 27)
    for i in range(T * FPS):
        x.stdin.write(p.fotogramma(i / FPS).tobytes())
    x.stdin.close()
    assert x.wait() == 0
    return nome, (QUI / "film" / f"{nome}.mp4").stat().st_size


if __name__ == "__main__":
    if sys.argv[1:2] == ["--foto"]:
        cv2.imwrite(sys.argv[2], np.vstack([cv2.resize(Pittore(n).fotogramma(1.5), (960, 463), interpolation=cv2.INTER_AREA) for n in list(FILM)[:3]])[:, :, ::-1])
    else:
        with ProcessPoolExecutor(4) as e:
            for x in e.map(fai, FILM):
                print(*x, flush=True)
