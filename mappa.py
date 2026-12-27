"""La mappa: dove stanno davvero le luci. Un piano di 160 x 100, un pezzo per ogni luce (la scheda madre ne ha uno per presa).
Ogni pezzo ha centro x y, lunghezza l, angolo a in gradi e forma ("fila" o "cerchio", per le ventole). Le scene attraversano la mappa nella direzione
scelta, da un capo all'altro di quello che c'è sopra. Spenta, vale la direzione di ogni luce, come prima."""
import math

import numpy as np

LARGA, ALTA = 160, 100
BASE = {"attiva": False, "angolo": 0, "posti": {}, "livelli": {}, "ordine": []}      # livelli: {pezzo: {"blocca", "nascosto"}}, solo per disegnarla: le luci non cambiano


def _posto(d):
    """Un posto valido, oppure None."""
    try:
        x, y, l, a = (float(d[k]) for k in "xyla")
    except (TypeError, ValueError, KeyError):
        return None
    if not all(map(math.isfinite, (x, y, l, a))):
        return None
    return {"x": round(min(LARGA, max(0, x)), 1), "y": round(min(ALTA, max(0, y)), 1), "l": round(min(LARGA, max(4, l)), 1),
            "a": round(a) % 360, "forma": "cerchio" if d.get("forma") == "cerchio" else "fila"}


def pulisci(m):
    m = m if isinstance(m, dict) else {}
    posti = m.get("posti") if isinstance(m.get("posti"), dict) else {}
    try:
        angolo = int(m.get("angolo", 0)) % 360
    except (TypeError, ValueError, OverflowError):
        angolo = 0
    return {"attiva": bool(m.get("attiva")), "angolo": angolo, "posti": {str(k): p for k, p in ((k, _posto(v)) for k, v in posti.items()) if p},
            "livelli": {str(k): x for k, x in ((k, _livello(v)) for k, v in (m["livelli"] if isinstance(m.get("livelli"), dict) else {}).items()) if x},
            "ordine": ordine(m.get("ordine"))}


def _livello(d):
    """Solo quello che è acceso: un pezzo libero e visibile non occupa posto."""
    return {k: True for k in ("blocca", "nascosto") if isinstance(d, dict) and d.get(k) is True}


def ordine(v):
    """Dal pezzo che sta davanti a quello in fondo."""
    return list(dict.fromkeys(x for x in v if isinstance(x, str)))[:200] if isinstance(v, list) else []


def pezzi(luci, mouse=False):
    """I pezzi della mappa, ognuno col posto che avrebbe se nessuno lo sposta. u e v: i LED dentro il pezzo, 0..1."""
    v = []
    for l in luci:
        for i, (nome, da, n) in enumerate(l.parti or [("", 0, len(l.pos))]):
            if not n:
                continue
            u, y = l.pos[da:da + n], l.y[da:da + n] if l.y is not None else np.full(n, 0.5)
            if n == 1 and (l.scheda or l.lenta):         # un colore solo, ma la scheda è lunga
                u, y = np.linspace(0, 1, 9), np.full(9, 0.5)
            v.append({"id": f"{l.id}|{nome}" if l.parti else l.id, "luce": l.id, "nome": f"{l.nome}, {nome}" if l.parti else l.nome, "corto": nome or l.nome,
                      "da": da, "n": n, "u": u, "v": y, "alto": l.alto if l.y is not None else 0.0,
                      "tipo": l.pezzo or ("tastiera" if l.y is not None else "rete" if l.tipo == "Wi-Fi" else "altro")})
    if mouse:
        v.append({"id": "mouse", "luce": "mouse", "nome": "Mouse Fnatic BOLT", "corto": "Mouse", "da": 0, "n": 1, "u": np.array([0.5]), "v": np.array([0.5]), "alto": 0.0, "tipo": "mouse"})
    quanti = {}
    for p in v:
        i = quanti[p["tipo"]] = quanti.get(p["tipo"], -1) + 1
        x, y, l, a = {"madre": (134, 16 + 8 * i, 24, 0), "ram": (124 + 6 * (i % 4), 52, 16, 90), "gpu": (134, 68 + 8 * i, 34, 0), "tastiera": (58, 82 - 18 * i, 44, 0),
                      "mouse": (94, 82, 6, 0), "rete": (58, 8 + 8 * i, 96, 0), "altro": (58, 34 + 9 * i, 40, 0)}[p["tipo"]]
        p["base"] = _posto({"x": x, "y": 6 + (y - 6) % (ALTA - 12), "l": l, "a": a})
    return v


def punti(p, posto):
    """Dove cade ogni LED sul piano: (x, y)."""
    if posto["forma"] == "cerchio":
        n = len(p["u"])
        g = np.arange(n) * 2 * np.pi / max(n, 1)
        dx, dy = np.cos(g) * posto["l"] / 2, np.sin(g) * posto["l"] / 2
        if n == 1:
            dx = dy = np.zeros(1)
    else:
        dx, dy = (p["u"] - 0.5) * posto["l"], (p["v"] - 0.5) * posto["l"] * p["alto"]
    c, s = math.cos(math.radians(posto["a"])), math.sin(math.radians(posto["a"]))
    return posto["x"] + dx * c - dy * s, posto["y"] + dx * s + dy * c


def proietta(m, vv):
    """Per ogni luce, la posizione 0..1 di ogni LED lungo la direzione della mappa. Un colore solo prende il centro del pezzo."""
    c, s = math.cos(math.radians(m["angolo"])), math.sin(math.radians(m["angolo"]))
    q = [(p, (lambda x, y: x * c + y * s)(*punti(p, m["posti"].get(p["id"]) or p["base"]))) for p in vv]
    if not q:
        return {}
    da, a = min(t.min() for _, t in q), max(t.max() for _, t in q)
    fuori = {}
    for p, t in q:
        t = (t - da) / (a - da) if a - da > 1 else np.full(len(t), 0.5)
        fuori.setdefault(p["luce"], []).append((p["da"], np.array([t.mean()]) if p["n"] == 1 else t))
    return {k: np.concatenate([t for _, t in sorted(v, key=lambda z: z[0])]) for k, v in fuori.items()}


def contraria(m, p):
    """La scheda video che muove da sola la sua onda: è girata al contrario rispetto alla direzione?"""
    a = (m["posti"].get(p["id"]) or p["base"])["a"]
    return math.cos(math.radians(a - m["angolo"])) < -0.01


def da_mostrare(m, vv):
    def campione(x):                                     # per disegnarli ne bastano 120
        return np.round(x[np.linspace(0, len(x) - 1, min(len(x), 120)).round().astype(int)], 3).tolist()
    fila = {k: i for i, k in enumerate(m["ordine"])}
    vv = sorted(vv, key=lambda p: fila.get(p["id"], len(fila)))      # i pezzi nuovi vanno in fondo
    return {"attiva": m["attiva"], "angolo": m["angolo"], "spostata": bool(m["posti"]),
            "pezzi": [{"id": p["id"], "luce": p["luce"], "nome": p["nome"], "corto": p["corto"], "led": p["n"], "da": p["da"], "alto": p["alto"],
                       "u": campione(p["u"]), "v": campione(p["v"]), "blocca": False, "nascosto": False, **m["livelli"].get(p["id"], {}), **(m["posti"].get(p["id"]) or p["base"])} for p in vv]}
