"""Solo per sviluppo: disegna le animazioni di CS2 per lo schermo del dissipatore, in film/*.mp4.
  python film_cs2.py                tutte        python film_cs2.py ct --foto 1.5 prova.png    un fotogramma
Il logo è quello di ui/logo.svg. Niente testo: le scritte le mette lo schermo sopra al video.
Limiti: H.264 al massimo largo 1920; nessun lampeggio oltre 3 al secondo; ogni video ricomincia senza stacco."""
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

QUI = Path(__file__).resolve().parent
W, H, FPS = 1920, 926, 30
w, h = W // 2, H // 2                                    # fumo e aloni si calcolano a metà
DUE = 2 * np.pi
ROSSO, ORO, GHIACCIO = (255, 24, 44), (255, 186, 50), (190, 225, 255)
#        secondi, fumo, luce, logo
FILM = {"ct": (8, (14, 62, 190), (90, 170, 255), ROSSO), "t": (8, (190, 74, 10), (255, 160, 60), ROSSO),
        "bomba": (40, (150, 8, 14), (255, 60, 50), ROSSO), "vinto": (6, (150, 96, 10), ORO, ORO),
        "perso": (6, (52, 10, 18), (150, 40, 50), (150, 14, 28)), "morto": (8, (46, 52, 66), (140, 150, 170), (120, 16, 28)),
        "ace": (5, (170, 100, 0), (255, 215, 110), ORO)}


def rumore(seme, pw, ph, morbido=1.7):
    """Nuvole che si ripetono senza bordo ogni pw x ph punti."""
    r = np.random.default_rng(seme)
    fy, fx = np.fft.fftfreq(ph)[:, None] * ph, np.fft.fftfreq(pw)[None] * pw
    f = np.hypot(fx, fy)
    f[0, 0] = 1
    n = np.fft.ifft2(np.fft.fft2(r.standard_normal((ph, pw))) / f ** morbido).real
    n = (n - n.min()) / (n.max() - n.min())
    return np.tile(n, (h // ph + 2, w // pw + 2)).astype(np.float32)


def segno(alto):
    d = re.search(r' d="([^"]+)"', (QUI / "ui" / "logo.svg").read_text("utf-8"))[1]
    m = np.zeros((alto * 4, alto * 4), np.uint8)
    giri = [np.array([[float(a) for a in p.split()] for p in re.split("L", g.strip(" Zz"))]) for g in d.split("M")[1:]]
    cv2.fillPoly(m, [np.round(g / 1000 * alto * 4 * 16).astype(np.int32) for g in giri], 255, cv2.LINE_AA, 4)
    return cv2.resize(m, (alto, alto), interpolation=cv2.INTER_AREA).astype(np.float32) / 255


class Pittore:
    def __init__(self, nome):
        self.nome = nome
        self.T, self.fumo, self.luce, self.logo = FILM[nome]
        r = self.r = np.random.default_rng(7)
        self.n1, self.n2, self.p = rumore(1, 480, 463), rumore(2, 320, 463, 1.5), (480, 320)
        self.s = segno(570)
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        self.dx, self.dy = (x - w / 2) / h, (y - h / 2) / h
        self.d, self.a = np.hypot(self.dx, self.dy), np.arctan2(self.dy, self.dx)
        self.vign = np.clip(1.15 - 0.62 * (self.dx / 1.05) ** 2 - 0.9 * self.dy ** 2, 0.12, 1)[..., None]
        n = 150
        self.br = np.c_[r.random(n), r.random(n), r.integers(1, 4, n), r.random(n), r.uniform(0.6, 2.4, n)]      # braci: x, y, giri, fase, grandezza
        self.tr = [(r.uniform(0.12, 0.88), r.choice([-1, 1]), r.uniform(0.02, 0.07)) for _ in range(12)]        # traccianti

    def aggiungi(self, c, m, col, k=1.0):
        c += m[..., None] * np.array(col, np.float32) * k

    def battito(self, t):
        """Fase dei battiti della bomba: da 1 a 2 al secondo."""
        return t + t * t / (2 * self.T)

    def fotogramma(self, t):
        q, T, nome = t / T_(self), self.T, self.nome
        giro = DUE * q
        # fumo: due strati che scorrono di un numero intero di ripetizioni
        def strato(n, passo, giri, su):
            M = np.float32([[1, 0, -(q * giri % 1) * passo], [0, 1, -su * np.sin(giro) * 14 - 20]])
            return cv2.warpAffine(n, M, (w, h), borderMode=cv2.BORDER_WRAP)
        fa = max(1, round(T / 8))
        f = strato(self.n1, self.p[0], -fa, 1) * strato(self.n2, self.p[1], fa, -1)
        f = np.clip((f - 0.16) * 3.0, 0, 1.3) ** 1.3
        c = np.zeros((h, w, 3), np.float32)
        self.aggiungi(c, f, self.fumo, 0.95)
        self.aggiungi(c, np.exp(-(self.d / 0.42) ** 2) * (0.35 + 0.65 * f), self.luce, 0.34 + 0.05 * np.sin(giro))
        F = np.zeros((h, w), np.float32)                 # tutto quello che brilla, nel colore della luce
        X = np.zeros((h, w), np.float32)                 # quello che brilla di bianco
        P = np.zeros((H, W), np.uint8)                   # linee nitide
        cx, cy, luce_logo, scala = W / 2 + 10 * np.sin(giro), H / 2 + 6 * np.sin(2 * giro), 1.0 + 0.07 * np.sin(2 * giro), 1.0

        # raggi (vittoria)
        if nome in ("vinto", "ace"):
            ra = np.clip(np.sin(self.a * 9 + giro * 2) * 1.6, 0, 1) * np.exp(-self.d * 1.5)
            self.aggiungi(c, ra, self.luce, 0.42)
        # mirino che gira
        R = 345
        if nome in ("ct", "t", "bomba", "ace"):
            for r1, spess, archi, verso, apri in ((R, 3, 4, 1, 62), (R + 34, 2, 12, -1, 12), (R - 26, 2, 3, -2, 24)):
                for i in range(archi):
                    a = 360 / archi * (i + verso * q * fa)
                    cv2.ellipse(P, (int(cx * 16), int(cy * 16)), (r1 * 16, r1 * 16), 0, a, a + apri, 150, spess, cv2.LINE_AA, 4)
            for i in range(4):
                a = i * np.pi / 2
                u = np.array([np.cos(a), np.sin(a)])
                p1, p2 = [((np.array([cx, cy]) + u * k) * 16).astype(int) for k in (R + 52, R + 130)]
                cv2.line(P, p1.tolist(), p2.tolist(), 190, 3, cv2.LINE_AA, 4)
        # traccianti che attraversano il fumo
        if nome in ("ct", "t"):
            for i, (y, v, pend) in enumerate(self.tr):
                e = (t - i * T / len(self.tr)) % T
                if e < 0.5:
                    p = e / 0.5 * 1.5 - 0.25
                    x1, x0 = p, p - 0.22
                    if v < 0:
                        x1, x0 = 1 - x1, 1 - x0
                    cv2.line(P, (int(x0 * W), int((y + pend * (x0 - .5)) * H)), (int(x1 * W), int((y + pend * (x1 - .5)) * H)), 255, 3, cv2.LINE_AA)
        # bomba: l'anello è il tempo che resta, le onde sono i bip
        if nome == "bomba":
            g = t / T
            ph = self.battito(t) % 1
            e = np.exp(-ph * 3.2) * min(1, ph / 0.2)
            F += np.exp(-((self.d - 0.3 - ph * 0.75) / 0.03) ** 2) * (1 - ph) ** 1.5 * 0.95 * min(1, ph / 0.22)
            self.aggiungi(c, np.exp(-(self.d / 0.5) ** 2), self.luce, 0.32 * e)
            luce_logo = 0.72 + 0.45 * e
            cv2.ellipse(P, (int(cx * 16), int(cy * 16)), ((R + 78) * 16, (R + 78) * 16), 0, -90, -90 + 360 * (1 - g), 255, 13, cv2.LINE_AA, 4)
            cx += 5 * g * np.sin(t * 9)
        # ace: cinque onde, una per nemico
        if nome == "ace":
            for i in range(5):
                e = (t - i * 0.42) / 1.1
                if 0 < e < 1:
                    F += np.exp(-((self.d - e * 1.15) / 0.035) ** 2) * (1 - e) * 0.7 * min(1, e / 0.3)
            luce_logo = 1.05 + 0.15 * np.sin(giro)
        if nome == "morto":                              # il neon che non si riaccende: due tremolii lenti
            luce_logo = 0.5 + 0.28 * np.sin(giro) ** 2 * (0.6 + 0.4 * np.sin(giro * 5))
        if nome == "perso":
            luce_logo = 0.75 + 0.12 * np.sin(giro)
        # braci: salgono, oppure cadono come cenere
        giu = -1 if nome in ("perso", "morto") else 1
        for x, y, k, fase, gr in self.br[: 150 if nome in ("vinto", "ace", "bomba") else 90]:
            yy = (y - giu * q * k * max(1, T // 10)) % 1
            xx = (x + 0.02 * np.sin(DUE * (q * k * fa + fase))) * w
            v = np.sin(np.pi * yy) * (0.55 + 0.45 * np.sin(DUE * (q * 3 * fa + fase)))
            cv2.circle(X if gr > 2.1 else F, (int(xx * 16), int(yy * h * 16)), int(gr * 16), float(max(0, v)), -1, cv2.LINE_AA, 4)

        # il logo: tubo al neon, con alone e riflesso
        a = int(570 * scala)
        L = np.zeros((H, W), np.float32)
        M = np.float32([[scala, 0, cx - a / 2], [0, scala, cy - a / 2]])
        cv2.warpAffine(self.s, M, (W, H), L, cv2.INTER_LINEAR)
        l2 = cv2.resize(L, (w, h), interpolation=cv2.INTER_AREA)
        c *= (1 - 0.55 * cv2.GaussianBlur(l2, (0, 0), 7))[..., None]              # stacca il logo dal fumo
        for s_, k in ((5, 0.75), (18, 0.6), (60, 0.95)):
            self.aggiungi(c, cv2.GaussianBlur(l2, (0, 0), s_), self.logo, k * luce_logo)
        p2 = cv2.resize(P, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        self.aggiungi(c, F + 1.6 * cv2.GaussianBlur(F + p2, (0, 0), 6) + 0.8 * cv2.GaussianBlur(p2, (0, 0), 2), self.luce, 0.9)
        self.aggiungi(c, X + 1.2 * cv2.GaussianBlur(X, (0, 0), 5), GHIACCIO if nome == "ct" else (255, 225, 180))
        c *= self.vign
        c = cv2.resize(c, (W, H), interpolation=cv2.INTER_CUBIC)
        self.aggiungi(c, P.astype(np.float32) / 255, self.luce, 0.85)
        dentro = cv2.GaussianBlur(L, (0, 0), 5) * L                               # più chiaro al centro del tubo
        c = 255 * (1 - np.exp(-np.clip(c, 0, None) / 190)) * 1.12                  # le luci forti si ammorbidiscono invece di bruciare
        nucleo = np.array(self.logo, np.float32) * min(1.0, 0.25 + 0.75 * luce_logo) + np.clip(dentro[..., None] - 0.72, 0, 1) * 170 * luce_logo
        c = c * (1 - L[..., None]) + nucleo * L[..., None]
        c += (np.random.default_rng(int(t * FPS)).random((H, W, 1), np.float32) - 0.5) * 2      # grana: niente strisce nei colori scuri
        return np.clip(c, 0, 255).astype(np.uint8)


def T_(p):
    return p.T


def pezzo(a):
    nome, i0, i1, dove = a
    cv2.setNumThreads(2)
    p = Pittore(nome)
    x = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264", "-preset", "slow", "-crf", "26", "-maxrate", "4M", "-bufsize", "4M",
                          "-profile:v", "high", "-level", "4.0", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                          "-threads", "2", "-an", str(dove)], stdin=subprocess.PIPE)
    for i in range(i0, i1):
        x.stdin.write(p.fotogramma(i / FPS).tobytes())
    x.stdin.close()
    assert x.wait() == 0


def tutti(nomi):
    """Ogni animazione a pezzi di 5 secondi al massimo, disegnati insieme e poi uniti."""
    (QUI / "film").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as t, ProcessPoolExecutor(7) as e:
        lista = [(n, i, min(i + 150, FILM[n][0] * FPS), Path(t) / f"{n}_{i:04}.mp4") for n in nomi for i in range(0, FILM[n][0] * FPS, 150)]
        list(e.map(pezzo, lista))
        for n in nomi:
            (Path(t) / "l.txt").write_text("".join(f"file '{x[3].as_posix()}'\n" for x in lista if x[0] == n))
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(Path(t) / "l.txt"), "-c", "copy", "-movflags", "+faststart",
                            str(QUI / "film" / f"{n}.mp4")], check=True)
            print(n, (QUI / "film" / f"{n}.mp4").stat().st_size, flush=True)


if __name__ == "__main__":
    if "--foto" in sys.argv:
        cv2.imwrite(sys.argv[4], Pittore(sys.argv[1]).fotogramma(float(sys.argv[3]))[:, :, ::-1])
    else:
        tutti(sys.argv[1:] or list(FILM))
