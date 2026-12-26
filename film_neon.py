"""Solo per sviluppo: lo sfondo DOKU al neon per il dissipatore, un video per ogni scena pronta, in film/neon/*.mp4.
  python film_neon.py luce Sfondo.mp4        dal video di Andrea ricava ui/neon.mp4: sopra quanto colore c'è in ogni punto, sotto quanto bianco
  python film_neon.py                        colora con le scene di ui/index.html        python film_neon.py --foto prova.png    uno per scena, in un foglio
I colori sono quelli di effetti.py: il video si muove come le luci. Per le scene fatte dall'utente lo stesso lavoro lo fa ui/index.html (neonFai)."""
import hashlib
import json
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

import effetti
import musica

QUI = Path(__file__).resolve().parent
LUCE = QUI / "ui" / "neon.mp4"
W, H, FPS, T, MISTO = 1920, 926, 30, 14, 0.9             # gli ultimi istanti si sciolgono nei primi: ricomincia senza stacco
FONDO = 30                                               # il grigio dietro al neon nel video originale


def scrivi(dove, w, h, crf, colore=True):
    return subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-",
                             "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264", "-preset", "slow", "-crf", str(crf), "-maxrate", "4M", "-bufsize", "4M",
                             "-profile:v", "high", "-level", "4.0", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                             "-threads", "3", "-movflags", "+faststart", "-an", str(dove)], stdin=subprocess.PIPE)


def luce(origine):
    v = cv2.VideoCapture(str(origine))
    n, m, tutti = T * FPS, int(MISTO * FPS), []
    salta = round(v.get(cv2.CAP_PROP_FPS) / FPS)
    while len(tutti) < n + m:
        ok, x = v.read()
        assert ok, len(tutti)
        for _ in range(salta - 1):
            v.grab()
        x = cv2.GaussianBlur(x[77:77 + H].astype(np.float32), (0, 0), 0.6)
        b, r = np.minimum(x[..., 0], x[..., 1]), x[..., 2]
        a, w = np.clip((r - b) / 150, 0, 1), np.clip((b - FONDO - 6) / (235 - FONDO), 0, 1)
        tutti.append((np.vstack([a, w]) * 255).astype(np.uint8))
    p = scrivi(LUCE, W, H * 2, 24)
    for i in range(n):
        f = tutti[i].astype(np.float32)
        if i < m:
            f = f * (i / m) + tutti[n + i].astype(np.float32) * (1 - i / m)
        p.stdin.write(np.repeat(f.astype(np.uint8)[..., None], 3, 2).tobytes())
    p.stdin.close()
    assert p.wait() == 0
    print(LUCE.stat().st_size)


def scene():
    t = (QUI / "ui" / "index.html").read_text("utf-8")
    for nome, fx, col, resto in re.findall(r'sc\("([^"]+)", "[^"]*", "(\w+)", "([0-9a-f ]+)"([^)]*)\)', t):
        n = [float(x) for x in resto.split(",") if x.strip()] + [1, 1]
        yield nome, fx, [[int(c[i:i + 2], 16) for i in (0, 2, 4)] for c in col.split()], n[0], n[1] if len(n) > 3 else 1


def tutte():
    """Le scene, più quella della modalità Musica coi colori di partenza."""
    m = musica.per_schermo(musica.BASE)
    return [*scene(), ("Musica", m["effetto"], m["colori"], m["velocita"], 1)]


def campo(fx, col, v, t, n=240):
    """I colori delle luci da sinistra a destra, mai del tutto spenti: il segno si deve sempre leggere."""
    pos = np.linspace(0, 1, n)
    def uno(q):
        return np.clip(effetti.disegna(fx, col, v, pos, q), 0, 255)
    c = uno(t) if t >= MISTO else uno(t) * (t / MISTO) + uno(t + T) * (1 - t / MISTO)
    if fx in ("wave", "arcobaleno"):
        return c
    sotto = effetti._fila(np.asarray(col, float), pos)   # dove la scena è buia restano, bassi, i suoi colori in fila
    return c + sotto * 0.42 * (1 - c.max(1, keepdims=True) / 255)


def colora(f, c):
    a, w = f[:H, :, 1:2].astype(np.float32) / 255, f[H:, :, 1:2].astype(np.float32) / 255
    r = cv2.resize(c[None].astype(np.float32), (W, 1), interpolation=cv2.INTER_LINEAR)
    return np.clip(6 + r * a + (r * 0.45 + r.max(2, keepdims=True) * 0.55) * w * 0.9, 0, 255).astype(np.uint8)


def nome_file(nome):
    return re.sub(r"\W", "", nome.lower())


def chiave(fx, col, v):
    """Come Schermo.chiave: la stessa scena, qualunque nome abbia."""
    return hashlib.sha1(json.dumps([fx, col, f"{v:.2f}"], separators=(",", ":")).encode()).hexdigest()[:10]


def fai(s):
    cv2.setNumThreads(2)
    nome, fx, col, v, lum = s
    dove = QUI / "film" / "neon" / f"{nome_file(nome)}.mp4"
    dove.parent.mkdir(parents=True, exist_ok=True)
    p, q = scrivi(dove, W, H, 28), cv2.VideoCapture(str(LUCE))
    for i in range(T * FPS):
        p.stdin.write((colora(q.read()[1], campo(fx, col, v, i / FPS)) * max(0.35, lum)).astype(np.uint8).tobytes())
    p.stdin.close()
    assert p.wait() == 0
    return chiave(fx, col, v), dove.name, dove.stat().st_size


if __name__ == "__main__":
    if sys.argv[1:2] == ["luce"]:
        luce(sys.argv[2])
    elif sys.argv[1:2] == ["--foto"]:
        q, fogli = cv2.VideoCapture(str(LUCE)), []
        q.set(cv2.CAP_PROP_POS_FRAMES, 150)
        f = q.read()[1]
        for nome, fx, col, v, lum in tutte():
            fogli.append(cv2.resize(colora(f, campo(fx, col, v, 5)), (480, 232), interpolation=cv2.INTER_AREA))
        fogli += [np.zeros_like(fogli[0])] * (-len(fogli) % 4)
        cv2.imwrite(sys.argv[2], np.vstack([np.hstack(fogli[i:i + 4]) for i in range(0, len(fogli), 4)])[:, :, ::-1])
    elif sys.argv[1:2] == ["elenco"]:
        fatti = {}
        for nome, fx, col, v, _ in tutte():
            fatti.setdefault(chiave(fx, col, v), f"{nome_file(nome)}.mp4")
        (QUI / "film" / "neon" / "scene.json").write_text(json.dumps(fatti, indent=1), "utf-8")
    else:
        with ProcessPoolExecutor(4) as e:
            fatti = {}
            for k, file, peso in e.map(fai, tutte()):
                fatti.setdefault(k, file)
                print(file, peso, flush=True)
        (QUI / "film" / "neon" / "scene.json").write_text(json.dumps(fatti, indent=1), "utf-8")
