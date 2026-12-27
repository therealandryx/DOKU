"""Gli effetti creati dall'utente: livelli uno sopra l'altro, dal primo (sotto) all'ultimo (sopra).

La finestra li disegna con la copia in JavaScript (ui/index.html, funzione livello): se cambi una formula, cambia anche l'altra.
Niente strobo: qualunque cosa scelga l'utente, un LED non si accende e spegne più di due volte e mezzo al secondo."""
import math

import numpy as np

FORME = ("piena", "fascia", "cometa", "puntini", "nuvole")
MOTI = ("fermo", "destra", "sinistra", "rimbalza", "fuori", "dentro")
RITMI = {"fisso": 0, "respiro": 0.25, "battito": 0.8, "lampo": 0.8}      # quante volte al secondo, a velocità normale
MAX = 5
BASE = {"forma": "fascia", "moto": "destra", "ritmo": "fisso", "colori": [[255, 10, 30]], "velocita": 1.0, "quante": 1,
        "larghezza": 0.4, "morbido": 0.6, "forza": 1.0, "somma": False, "attivo": True}
LIMITI = {"velocita": (0.2, 3.0), "larghezza": (0.02, 1.0), "morbido": (0.0, 1.0), "forza": (0.05, 1.0)}


def pulisci(v):
    """Da uno a cinque livelli validi, qualunque cosa arrivi."""
    fuori = []
    for d in (v if isinstance(v, list) else [])[:MAX]:
        if not isinstance(d, dict):
            continue
        num = lambda k, a, b: min(b, max(a, float(d[k]))) if isinstance(d.get(k), (int, float)) else BASE[k]
        col = [[int(min(255, max(0, x))) if isinstance(x, (int, float)) else 0 for x in c[:3]]
               for c in (d.get("colori") if isinstance(d.get("colori"), list) else []) if isinstance(c, list) and len(c) >= 3][:5]
        fuori.append({"forma": d.get("forma") if d.get("forma") in FORME else BASE["forma"],
                      "moto": d.get("moto") if d.get("moto") in MOTI else "fermo",
                      "ritmo": d.get("ritmo") if d.get("ritmo") in list(RITMI) else "fisso",
                      "colori": col or [[255, 10, 30]], "quante": int(num("quante", 1, 8)),
                      **{k: num(k, *q) for k, q in LIMITI.items()},
                      "somma": d.get("somma") is True, "attivo": d.get("attivo") is not False})
    return fuori or [dict(BASE)]


def colori(livelli):
    """I colori usati, senza doppioni: per chi vuole solo quelli."""
    v = []
    for l in livelli:
        v += [c for c in l["colori"] if c not in v] if l["attivo"] else []
    return v[:5] or [[0, 0, 0]]


def mossa(livelli, v):
    """Per le schede video che si muovono da sole: (effetto, colori, veloce, contrario) del livello più in alto che si muove, o None."""
    for l in reversed(livelli):
        if l["attivo"] and l["moto"] != "fermo" and l["forma"] != "puntini":
            nome = "ronda" if l["moto"] == "rimbalza" else "meteora" if l["forma"] == "cometa" else "onda"
            return nome, l["colori"], v * l["velocita"] >= 1, l["moto"] in ("sinistra", "dentro")
    return None


def _liscio(f):
    return f * f * (3 - 2 * f)


def _caso(x):
    h = np.sin(x) * 43758.5453
    return h - np.floor(h)


def _tra(s, u):
    """Colori in fila: u = 0 è il primo, 1 il secondo..."""
    i = np.floor(u).astype(int)
    f = _liscio(u - i)[:, None]
    return s[i % len(s)] * (1 - f) + s[(i + 1) % len(s)] * f


def _livello(l, v, pos, t):
    """(colore, quanto copre 0..1) di ogni LED."""
    c, k, n, w = np.asarray(l["colori"], float), len(l["colori"]), l["quante"], v * l["velocita"]
    b, passo = 1.0, 0
    if RITMI[l["ritmo"]]:
        x = t * min(1.2 if l["ritmo"] == "battito" else 1.8, w * RITMI[l["ritmo"]])      # il battito ha due colpi
        passo = math.floor(x)
        ph = x - passo
        b = {"respiro": lambda: 0.5 - 0.5 * math.cos(2 * math.pi * ph), "lampo": lambda: math.exp(-ph / 0.22),
             "battito": lambda: min(1.0, math.exp(-((ph - 0.12) / 0.07) ** 2) + 0.65 * math.exp(-((ph - 0.38) / 0.09) ** 2))}[l["ritmo"]]()
    if l["forma"] == "puntini":
        i = np.arange(len(pos)) + np.floor(pos * 997)
        x = t * min(1.8, w * 0.7) + (i * 0.618) % 1.0
        s = np.floor(x)
        a = (_caso(i * 12.9898 + s * 78.233) > 0.96 - 0.09 * n) * np.sin(math.pi * (x - s)) ** 2
        return c[np.floor(_caso(i * 39.425 + s * 11.135) * k).astype(int) % k], a * b
    x = np.abs(pos - 0.5) * 2 if l["moto"] in ("fuori", "dentro") else pos
    verso = {"fermo": 0, "destra": 1, "fuori": 1, "sinistra": -1, "dentro": -1, "rimbalza": 0}[l["moto"]]
    u, j = (x - verso * t * min(w / 8, 2.5 / n)) * n, None
    if l["moto"] == "rimbalza":
        q = t * min(1.2, w * 0.2)
        giro = math.floor(q)
        e = _liscio(q - giro)
        verso, passo = (1, passo + giro) if giro % 2 == 0 else (-1, passo + giro)
        u = x * n - ((e if verso > 0 else 1 - e) - 0.5)
        j = np.clip(np.floor(u), 0, n - 1)
    if l["forma"] == "nuvole":
        g = t * w
        a = 0.5 + 0.3 * np.sin(u * 3.1 + g * 0.5 + 1.7) + 0.2 * np.sin(u * 5.7 - g * 0.8 + 0.4)
        a = _liscio(np.clip((a - 1 + l["larghezza"]) / (0.08 + 0.6 * l["morbido"]), 0, 1))
        return _tra(c, (0.5 + 0.5 * np.sin(u * 2.3 - g * 0.35 + passo)) * (k - 1)), a * b
    if l["forma"] == "piena":
        return _tra(np.concatenate([c, c[-2:0:-1]]) if k > 1 else c, u / 2 * max(1, 2 * k - 2)), np.full(len(pos), b)
    j = np.floor(u) if j is None else j
    f = u - j
    if l["forma"] == "fascia":
        h = l["larghezza"] / 2
        a = _liscio(np.clip((h - np.abs(f - 0.5)) / max(0.004, l["morbido"] * h), 0, 1))
    else:                                                # cometa: la testa davanti, la coda dietro
        d = (0.5 - f) * verso if l["moto"] == "rimbalza" else f if verso < 0 else 1 - f
        a = np.where(d >= 0, np.exp(-4 * np.abs(d) / l["larghezza"]) * np.clip(1 - d, 0, 1), np.exp(-np.abs(d) / 0.02))
    return c[(j + passo).astype(int) % k], a * b


def disegna(livelli, v, pos, t):
    out = np.zeros((len(pos), 3))
    for l in livelli:
        if l["attivo"]:
            col, a = _livello(l, v, pos, t)
            a = (a * l["forza"])[:, None]
            out = out * (1 if l["somma"] else 1 - a) + col * a
    return np.clip(out, 0, 255)
