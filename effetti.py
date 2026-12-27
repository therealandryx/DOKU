"""Le animazioni delle scene.

disegna(effetto, colori, v, pos, t) -> un colore per LED (0..255), a piena luce.
  pos: dove sta ogni LED, 0 (sinistra) .. 1 (destra)   v: velocità, 0.2 .. 3
L'anteprima della finestra (ui/index.html, funzione uno) è la copia in JavaScript di queste formule:
se ne cambi una, cambia anche l'altra."""
import math

import numpy as np

import livelli

ARCOBALENO = np.array([[255, 30, 30], [255, 200, 0], [40, 230, 60], [0, 200, 255], [60, 60, 255], [200, 40, 255]], float)


def _giro(cols, u):
    """Colori in fila avanti e indietro (a b c b a ...), sfumati: u = 0..1 è un giro intero."""
    s = np.concatenate([cols, cols[-2:0:-1]]) if len(cols) > 1 else cols
    k = len(s)
    u = (u % 1.0) * k
    i = np.floor(u).astype(int) % k
    f = u - np.floor(u)
    f = f * f * (3 - 2 * f)
    return s[i] * (1 - f)[:, None] + s[(i + 1) % k] * f[:, None]


def _fila(cols, u):
    """Dal primo all'ultimo colore: u = 0..1."""
    k = len(cols) - 1
    if k < 1:
        return np.repeat(cols[:1], len(u), axis=0)
    u = np.clip(u, 0, 1) * k
    i = np.minimum(np.floor(u).astype(int), k - 1)
    f = u - i
    f = f * f * (3 - 2 * f)
    return cols[i] * (1 - f)[:, None] + cols[i + 1] * f[:, None]


def _caso(x):
    """Numero "a caso" ma sempre uguale per lo stesso x, 0..1."""
    h = np.sin(x) * 43758.5453
    return h - np.floor(h)


def tavolozza(s):
    """Quello che disegna() vuole al posto dei colori: per gli effetti creati dall'utente, i livelli."""
    return s["livelli"] if s["effetto"] == "mio" else s["colori"]


def disegna(effetto, colori, v, pos, t):
    if effetto == "mio":
        return livelli.disegna(colori, v, np.asarray(pos, dtype=float), t)
    c = np.asarray(colori, dtype=float)
    pos = np.asarray(pos, dtype=float)
    n, k, tt, due = len(pos), len(c), t * v, 2 * math.pi
    if k == 1 and effetto in ("onda", "respiro", "sfumatura"):   # con un colore solo uso anche la sua versione scura
        c, k = np.concatenate([c, np.trunc(c * 0.35)]), 2
    if effetto == "fissa":
        return c[:1] * (0.85 + 0.15 * np.cos(pos * math.pi))[:, None]
    if effetto == "onda":
        return _giro(c, pos - tt / 22)
    if effetto == "arcobaleno":
        return _giro(ARCOBALENO, pos - tt / 14)
    if effetto == "wave":               # la classica delle tastiere: tutte le tinte piene, sempre nello stesso verso, un giro in 4 secondi
        h = (pos - tt / 4)[:, None] * 6 + np.array([0, 4, 2])
        return np.clip(np.abs(h % 6 - 3) - 1, 0, 1) * 255
    if effetto == "respiro":
        b = 9 / v
        u = np.full(n, t / b * 2 / max(2, 2 * k - 2))
        return _giro(c, u) * (0.7 + 0.3 * (0.5 - 0.5 * math.cos(4 * math.pi * t / b)))
    if effetto == "fuoco":
        x = pos * 9
        h = np.clip(0.5 + 0.5 * (0.42 * np.sin(tt * 0.61 + x * 1.3 + 1.7) + 0.3 * np.sin(tt * 1.37 - x * 2.1 + 0.4)
                                 + 0.18 * np.sin(tt * 2.93 + x * 3.7 + 2.9) + 0.1 * np.sin(tt * 5.11 - x * 5.3 + 4.1)), 0, 1)[:, None]
        fiamma = c[0] * 0.55 + np.array([255, 190, 80]) * 0.45
        q, w = np.minimum(1, h * 2), np.maximum(0, h * 2 - 1)
        out = c[0] * 0.62 * (1 - q) + c[0] * q
        return (out * (1 - w) + fiamma * w) * (0.55 + 0.7 * h ** 1.3)
    if effetto == "sfumatura":          # ferma: i colori in fila da sinistra a destra
        return _fila(c, pos)
    if effetto == "aurora":             # veli che si spostano piano uno sull'altro
        u = 0.5 + 0.28 * np.sin(pos * 5.1 + tt * 0.5) + 0.22 * np.sin(pos * 8.7 - tt * 0.33 + 2)
        b = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(pos * 6.3 - tt * 0.7 + 1.3)) ** 1.5
        return _fila(c, u) * b[:, None]
    if effetto == "scia":               # una cometa per colore, che attraversa la stanza
        out = np.repeat(c[:1] * 0.07, n, axis=0)
        for j in range(k):
            dietro = (tt * 0.16 + j / k - pos) % 1.0
            a = np.maximum(np.exp(-dietro / 0.13), np.exp(-(1 - dietro) / 0.012))[:, None]
            out = out * (1 - a) + c[j] * a
        return out
    if effetto == "supercar":           # avanti e indietro; il secondo colore resta sotto
        ph = (tt * 0.4) % 2.0
        verso = 1 if ph < 1 else -1
        x = ph if ph < 1 else 2 - ph
        x = x * x * (3 - 2 * x)
        dietro = (x - pos) * verso
        a = np.where(dietro >= 0, np.exp(-np.abs(dietro) / 0.12), np.exp(-np.abs(dietro) / 0.025))[:, None]
        fondo = c[1] * 0.25 if k > 1 else c[0] * 0.06
        return fondo * (1 - a) + c[0] * a
    if effetto == "centro":             # onde che partono dal centro e vanno ai lati
        d = np.abs(pos - 0.5) * 2
        b = 0.25 + 0.75 * (0.5 + 0.5 * np.cos(due * (d * 1.4 - tt * 0.5))) ** 2
        return _giro(c, d * 0.7 - tt * 0.2) * b[:, None]
    if effetto == "scintille":          # fondo tenue del primo colore, puntini degli altri
        i = np.arange(n) + np.floor(pos * 997)
        x = tt * 0.7 + (i * 0.618) % 1.0
        slot, ph = np.floor(x), x - np.floor(x)
        acceso = (_caso(i * 12.9898 + slot * 78.233) > 0.72) * np.sin(math.pi * ph) ** 2
        punti = c[1:] if k > 1 else c[:1] * 0.4 + 153
        quale = np.floor(_caso(i * 39.425 + slot * 11.135) * len(punti)).astype(int) % len(punti)
        a = acceso[:, None]
        return c[0] * 0.22 * (1 - a) + punti[quale] * a
    if effetto == "battito":            # due colpi e una pausa; a ogni battito il colore dopo
        x = t * (0.55 + 0.4 * v)        # mai oltre 1,8 battiti al secondo: niente strobo
        ph, j = x % 1.0, int(math.floor(x)) % k
        b = 0.16 + 0.84 * min(1.0, math.exp(-((ph - 0.12) / 0.07) ** 2) + 0.65 * math.exp(-((ph - 0.38) / 0.09) ** 2))
        return np.repeat(c[j:j + 1] * b, n, axis=0)
    altri = c[1:] if k > 1 else c[:1] * 0.4 + 153      # sopra al fondo: gli altri colori, o il primo schiarito
    if effetto == "pioggia":            # gocce: ognuna apre un cerchio che si allarga e svanisce
        out = np.repeat(c[:1] * 0.12, n, axis=0)
        for j in range(6):
            x = tt * 0.45 + j / 6
            s = math.floor(x)
            ph = x - s
            d = np.abs(pos - _caso(j * 12.9898 + s * 78.233))
            a = (np.exp(-((d - ph * 0.22) / 0.03) ** 2) * (1 - ph) ** 1.5)[:, None]
            out = out * (1 - a) + altri[(j + s) % len(altri)] * a
        return out
    if effetto == "cadenti":            # stelle cadenti: ogni tanto una striscia veloce, di qua o di là
        out = np.repeat(c[:1] * 0.1, n, axis=0)
        for j in range(3):
            x = tt * 0.3 + j / 3
            s = math.floor(x)
            q = (x - s) * 2
            if q >= 1:
                continue
            p = pos if _caso(j * 39.425 + s * 11.135) > 0.5 else 1 - pos
            d = q * 1.5 - 0.1 - p
            a = (np.where(d >= 0, np.exp(-np.abs(d) / 0.16), np.exp(-np.abs(d) / 0.012)) * (1 - q ** 3))[:, None]
            out = out * (1 - a) + altri[(j + s) % len(altri)] * a
        return out
    if effetto == "lava":               # bolle grosse e lente che si fondono
        peso, out = np.zeros(n), np.zeros((n, 3))
        for j in range(max(k, 3)):
            w = np.exp(-((pos - 0.5 - 0.5 * math.sin(tt * (0.23 + 0.07 * j) + j * 2.1)) / 0.17) ** 2)
            peso = peso + w
            out = out + c[j % k] * w[:, None]
        return out / np.maximum(peso, 1e-6)[:, None] * (0.12 + 0.88 * np.minimum(1, peso))[:, None]
    if effetto == "temporale":          # nuvole scure e lampi; mai più di due bagliori al secondo
        out = c[0] * (0.1 + 0.12 * (0.5 + 0.5 * np.sin(pos * 5 + tt * 0.4)))[:, None]
        x = t * (0.3 + 0.2 * v)
        s = math.floor(x)
        ph = x - s
        if _caso(s * 78.233 + 3.1) > 0.35:
            b = 0.6 * math.exp(-((ph - 0.06) / 0.025) ** 2) + (math.exp(-(ph - 0.16) / 0.1) if ph >= 0.16 else 0)
            a = (min(1.0, b) * np.exp(-((pos - _caso(s * 12.9898)) / 0.32) ** 2))[:, None]
            out = out * (1 - a) + altri[s % len(altri)] * a
        return out
    if effetto == "riempi":             # ogni colore riempie la stanza sopra a quello di prima
        giro = c if k > 1 else np.concatenate([c, c * 0.12])
        x = tt * 0.25
        j = math.floor(x)
        e = min(1.0, (x - j) / 0.8)
        e = e * e * (3 - 2 * e) * 1.2 - 0.1
        f = np.clip((e - pos) / 0.05 + 0.5, 0, 1)[:, None]
        bordo = (np.exp(-((pos - e) / 0.03) ** 2) * 0.5)[:, None]
        out = giro[j % len(giro)] * (1 - f) + giro[(j + 1) % len(giro)] * f
        return out * (1 - bordo) + 255 * bordo
    if effetto == "scontro":            # due luci partono dai lati, si scontrano al centro ed esplodono
        ph = (tt * 0.4) % 1.0
        sx, dx = c[0], c[1 % k]
        if ph < 0.5:
            h = (ph * 2) ** 2 * 0.5
            out = np.repeat((sx + dx)[None] * 0.03, n, axis=0)
            for col, p in ((sx, pos), (dx, 1 - pos)):
                d = h - p
                a = np.where(d >= 0, np.exp(-np.abs(d) / 0.12), np.exp(-np.abs(d) / 0.015))[:, None]
                out = out * (1 - a) + col * a
            return out
        q = (ph - 0.5) * 2
        d = np.abs(pos - 0.5)
        a = np.minimum(1, np.exp(-((d - q * 0.6) / 0.08) ** 2) * (1 - q) + np.exp(-(d / 0.18) ** 2) * (1 - q) ** 4)[:, None]
        m = np.clip((pos - 0.5) / 0.1 + 0.5, 0, 1)[:, None]
        w = (1 - q) ** 4 * 0.7
        col = (sx * (1 - m) + dx * m) * (1 - w) + 255 * w
        return (sx + dx) * 0.03 * (1 - a) + col * a
    return np.repeat(c[:1], n, axis=0)
