/* ---- gli effetti dei LED ridisegnati a tutta finestra ----
   Tempi, posizioni e colori sono quelli di uno() (da sinistra a destra come sui LED), qui si aggiungono altezza e forma. Se cambi un effetto là, guarda anche qui.
   quadro() riempie buf con i colori (0..255) di W x H punti. x e y vanno da 0 a 1; le distanze si misurano in altezze, A = larghezza / altezza. */
const quadro = (() => {
  const {sin, cos, exp, floor, abs, max, min, PI, hypot} = Math, mod = x => x - floor(x), caso = x => mod(sin(x) * 43758.5453), ss = f => (f = max(0, min(1, f))) * f * (3 - 2 * f);
  const altri = c => c.length > 1 ? c.slice(1) : [c[0].map(q => q * .4 + 153)];
  const nube = (x, y, t) => .5 * sin(x * 2.1 + y * 1.3 + t * .31 + 1.2 * sin(y * 1.9 - t * .21)) + .5 * sin(y * 3.1 - t * .23 + 1.7 * sin(x * 1.4 + t * .17));      // -1..1, morbida
  const N = 256; let W, H, A, buf, riga = new Float32Array(N * 3), da, lungo;
  /* i colori di uno() tra p0 e p1, da cui poi si pesca */
  function stendi(f, p0, p1) { da = p0; lungo = p1 - p0; for (let i = 0; i < N; i++) { const c = f(p0 + lungo * i / (N - 1), i); riga[i * 3] = c[0]; riga[i * 3 + 1] = c[1]; riga[i * 3 + 2] = c[2]; } }
  function pesca(o, p, k) { const u = max(0, min(N - 1.001, (p - da) / lungo * (N - 1))), i = floor(u), f = u - i; for (let j = 0; j < 3; j++) buf[o + j] += (riga[i * 3 + j] * (1 - f) + riga[i * 3 + 3 + j] * f) * k; }
  function tutti(f) { for (let j = 0, o = 0; j < H; j++) for (let i = 0; i < W; i++, o += 3) f((i + .5) / W, (j + .5) / H, o); }
  const piu = (o, c, k) => { buf[o] += c[0] * k; buf[o + 1] += c[1] * k; buf[o + 2] += c[2] * k; };
  /* una luce tonda, o un anello di raggio r se spesso è dato. schiaccia: quanto è bassa */
  function luce(x, y, r, c, k, spesso = 0, schiaccia = 1) {
    if (k < .004) return;
    r = max(r, 1.1 / H); if (!spesso) schiaccia = max(schiaccia, .9 / (H * r)); const f = spesso ? r + spesso * 2.5 : r * 2.4, j1 = min(H - 1, floor((y + f * schiaccia) * H)), i1 = min(W - 1, floor((x + f / A) * W));
    for (let j = max(0, floor((y - f * schiaccia) * H)); j <= j1; j++) for (let i = max(0, floor((x - f / A) * W)); i <= i1; i++) {
      const a = ((i + .5) / W - x) * A, b = ((j + .5) / H - y) / schiaccia, q = spesso ? ((hypot(a, b) - r) / spesso) ** 2 : (a * a + b * b) / (r * r);
      if (q < 6) piu((j * W + i) * 3, c, k * exp(-q));
    }
  }
  const seta = (X, Y, t) => .32 + .68 * (.5 + .5 * sin(X * 2.6 + Y * 4.2 + 2.6 * nube(X, Y, t) + t * .5)) ** 1.4;      // pieghe di stoffa

  const FA = {
    aurora(e, c, v, t, tt) {
      stendi(p => e(p), -.1, 1.1);
      tutti((x, y, o) => { const X = x * A, bordo = .62 + .17 * sin(X * 1.9 + tt * .4) + .09 * sin(X * 4.3 - tt * .55 + 1), d = bordo - y;
        const raggi = .62 + .38 * sin(X * 17 + 4 * sin(X * 2.3 + tt * .35) + tt * .9) * sin(X * 6.1 - tt * .5);
        pesca(o, x + .04 * sin(y * 5 + tt * .5), .1 + 1.15 * (d < 0 ? exp(d / .045) : exp(-d / .5)) * raggi); });
    },
    lava(e, c, v, t, tt) {
      const n = max(c.length, 3), b = [], stretta = min(1, A / 1.8) ** .7;
      for (let j = 0; j < n + 3; j++) { const m = j >= n; b.push([(.5 + .5 * sin(tt * (.23 + .07 * (m ? j - n + .5 : j)) + j * 2.1)) * A, .5 + .48 * sin(tt * (.21 + .045 * j) + j * 1.7 + .6), ((m ? .13 : .25) + .03 * sin(tt * .7 + j)) * stretta, c[j % c.length]]); }
      tutti((x, y, o) => { let f = 0, r = 0, g = 0, z = 0; const X = x * A;
        for (const q of b) { const a = X - q[0], h = y - q[1], w = q[2] * q[2] / (a * a + h * h + .004); f += w; r += w * q[3][0]; g += w * q[3][1]; z += w * q[3][2]; }
        const k = (.1 + .3 * min(1, f) + .75 * ss((f - .75) / .45) ) / f; buf[o] += r * k; buf[o + 1] += g * k; buf[o + 2] += z * k; });
    },
    battito(e, c, v, t) {      // il colpo parte dal centro, a tempo con i LED, e si allarga
      const R = hypot(A / 2, .5); stendi(p => e(.5, max(0, t - p * .3)), 0, R);
      tutti((x, y, o) => { const D = hypot((x - .5) * A, y - .5); pesca(o, D * (1 + .05 * nube(x * 5, y * 5, t)), 1.1 * exp(-D / R * .9)); });
    },
    respiro(e, c, v, t) {
      const s = .5 - .5 * cos(4 * PI * t * v / 9), r = .3 + .75 * s, k = e(.5);
      tutti((x, y, o) => { const D = hypot((x - .5) * A * .75, y - .5) * (1 + .14 * nube(x * 4, y * 4, t)); piu(o, k, .12 + (.45 + .55 * s) * exp(-((D / r) ** 2)) + .25 * s * exp(-(((D - r) / .07) ** 2))); });
    },
    centro(e, c, v, t, tt) {
      const R = hypot(A / 2, .5); stendi(p => e(.5 + p / 2), 0, 1.1);
      tutti((x, y, o) => { const a = (x - .5) * A, b = y - .5, D = hypot(a, b); pesca(o, D / R * (1 + .07 * nube(a * 3, b * 3, tt * 1.5)), 1.05 - .4 * D / R); });
    },
    scia(e, c, v, t, tt) {
      const k = c.length, via = (x, j) => .5 + .3 * sin(x * 5.2 + j * 2.4 + t * .12);
      tutti((x, y, o) => { piu(o, c[0], .05);
        for (let j = 0; j < k; j++) { const d = mod(tt * .16 + j / k - x), l = .022 + .13 * d, h = (y - via(x, j) - .03 * d * sin(x * 40 - t * 3)) / l; if (h * h < 7) piu(o, c[j], exp(-d / .26) * exp(-h * h)); } });
      for (let j = 0; j < k; j++) { const x = mod(tt * .16 + j / k); luce(x, via(x, j), .05, c[j], 1); luce(x, via(x, j), .28, c[j], .5);
        for (let n = 0; n < 9; n++) { const q = mod(t * .5 + n / 9), z = mod(x - q * .22); luce(z, via(z, j) + (caso(n * 7.3 + j) - .5) * .28 * q, .009, c[j], .8 * (1 - q)); } }
    },
    supercar(e, c, v, t, tt) {
      stendi(p => e(p), 0, 1); const ph = tt * .4 % 2, x0 = ss(ph < 1 ? ph : 2 - ph);
      tutti((x, y, o) => { const b = y - .5; pesca(o, x + .05 * cos(b * 3) - .05, .25 + .5 * exp(-((b / .3) ** 2)) + .5 * exp(-((b / .025) ** 2))); });
      luce(x0, .5, .09, c[0], .9); luce(x0, .5, .6, c[0], .35, 0, .12);
    },
    scintille(e, c, v, t, tt) {
      const al = altri(c); tutti((x, y, o) => piu(o, c[0], .13 + .13 * nube(x * A * 1.6, y * 2, t * .8)));
      for (let i = 0; i < 64; i++) { const x = tt * (.35 + .35 * caso(i * 3.1)) + mod(i * .618), s = floor(x), a = sin(PI * mod(x)) ** 2, X = caso(i * 12.9898 + s * 78.233), Y = caso(i * 7.13 + s * 31.7), q = al[floor(caso(i * 39.425 + s * 11.135) * al.length) % al.length], g = caso(i * 5.7 + s);
        luce(X, Y, .008 + .008 * g, q, a); if (g > .6) { luce(X, Y, .05, q, a * .35); luce(X, Y, .055, q, a * .7, 0, .09); luce(X, Y, .005, q, a * .7, 0, 11); } }
    },
    fuoco(e, c, v, t, tt) {
      const f1 = c[0], f2 = c[0].map((q, j) => q * .4 + [255, 200, 90][j] * .6); stendi(p => e(p), 0, 1);
      tutti((x, y, o) => { const X = x * A, su = 1 - y, w = tt * 1.5, h = sin(X * 5 + 1.6 * sin(su * 4 - w * 1.3) + tt * .5) * .5 + sin(X * 11 - 2 * sin(su * 7 - w * 2 + X) + 1.3) * .3 + sin(X * 21 + su * 9 - w * 3.1) * .2;
        const k = max(0, 1 - su / (.52 + .3 * h * (.4 + su) + .1 * sin(X * 1.7 + tt * .4))), g = ss(k * 1.6); pesca(o, x, .1 + .12 * exp(-su * 1.5)); piu(o, f1, g * .75); piu(o, f2, ss((k - .45) * 1.9) * .6); });
      for (let i = 0; i < 22; i++) { const q = mod(tt * (.13 + .1 * caso(i * 2.3)) + caso(i)), s = floor(tt * (.13 + .1 * caso(i * 2.3)) + caso(i)); luce(caso(i * 9.1 + s * 3.7) + .03 * sin(q * 9 + i), 1 - q * .95, .007, f2, (1 - q) * min(1, q * 6)); }
    },
    pioggia(e, c, v, t, tt) {
      const al = altri(c); tutti((x, y, o) => piu(o, c[0], .2 + .14 * nube(x * A * 1.3, y * 3, t)));
      for (let j = 0; j < 20; j++) { const x = tt * .45 + (j < 6 ? j / 6 : j * .377), s = floor(x), h = x - s, X = caso(j * 12.9898 + s * 78.233), Y = .06 + .9 * caso(j * 4.7 + s * 19.19), q = al[(j + s) % al.length], z = j < 6 ? 1 : .6;
        const k = (1 - h) ** 1.5 * z; luce(X, Y, h * .55 * z, q, k * 1.2, .02 + .02 * h, .5); if (h > .15) luce(X, Y, (h - .15) * .5 * z, q, k * .7, .018, .5); luce(X, Y, .03, q, exp(-h / .06) * z);
        const g = mod(x + .12); if (g < .12) luce(caso(j * 12.9898 + floor(x + .12) * 78.233), (.06 + .9 * caso(j * 4.7 + floor(x + .12) * 19.19)) * (g / .12) ** 1.5, .006, q, .7 * z, 0, 7); }      // la goccia che arriva
    },
    cadenti(e, c, v, t, tt) {
      const al = altri(c); tutti((x, y, o) => piu(o, c[0], .12 + .2 * (1 - y) + .1 * nube(x * A * 1.5, y * 2, t)));
      for (let i = 0; i < 46; i++) luce(caso(i * 3.3), caso(i * 8.1), .005, al[i % al.length], .28 + .22 * sin(t * (.6 + caso(i)) + i * 2));
      for (let j = 0; j < 6; j++) { const x = tt * .3 + (j < 3 ? j / 3 : j * .291), s = floor(x), q = (x - s) * 2; if (q >= 1) continue;
        const ds = caso(j * 39.425 + s * 11.135) > .5 ? 1 : -1, p = q * 1.5 - .1, y0 = -.1 + .55 * caso(j * 6.1 + s * 2.7), cade = .35 + .3 * caso(j * 2.9 + s * 5.3), col = al[(j + s) % al.length], k = (1 - q ** 3) * (j < 3 ? 1 : .6);
        for (let n = 0; n < 44; n++) { const z = p - n * .0085; luce(ds > 0 ? z : 1 - z, y0 + z * cade, .026 * (1 - n / 52), col, k * .5 * exp(-n / 18)); }
        const X = ds > 0 ? p : 1 - p; luce(X, y0 + p * cade, .032, col, k); luce(X, y0 + p * cade, .2, col, k * .5); }
    },
    temporale(e, c, v, t) {
      const al = altri(c), x = t * (.3 + .2 * v), s = floor(x), h = x - s, col = al[s % al.length], x0 = caso(s * 12.9898), T = t * 1.6;
      const f = caso(s * 78.233 + 3.1) <= .35 ? 0 : min(1, .6 * exp(-(((h - .06) / .025) ** 2)) + (h >= .16 ? exp(-(h - .16) / .1) : 0));
      tutti((x, y, o) => { const X = x * A, n = .5 + .3 * nube(X * 1.5 + T * .12, y * 2.4, T) + .2 * nube(X * 3.7 + T * .2, y * 5 + 3, T * 1.4), nuvola = ss((n - .25) / .6) * (1.1 - .75 * y);
        piu(o, c[0], .07 + .38 * nuvola); if (f > .01) piu(o, col, f * (.12 + .6 * nuvola) * exp(-(((x - x0) / .32) ** 2) - y * .9)); });
      if (f > .03) { let X = x0, Y = 0; for (let n = 0; n < 30; n++) { const g = (caso(s * 5.1 + n * 1.7) - .5) * .075, m = 5; for (let i = 0; i < m; i++) luce(X + g * i / m, Y + .027 * i / m, .007, col, f * .8); X += g; Y += .027;
          if (n === 9 || n === 16) { let a = X, b = Y; const w = caso(s + n) > .5 ? 1 : -1; for (let i = 0; i < 24; i++) { a += w * .006 * caso(s * 3 + n + floor(i / 4)); b += .009; luce(a, b, .005, col, f * .45 * (1 - i / 24)); } } }
        luce(x0, .02, .22, col, f * .5); }
    },
    riempi(e, c, v, t, tt) {
      stendi(p => e(p), 0, 1); const y0 = tt * .25, m = floor(y0), fronte = ss((y0 - m) / .8) * 1.2 - .1, muove = y0 - m < .8 ? 1 : 0;
      tutti((x, y, o) => pesca(o, max(0, min(1, x - .022 * sin(y * 8 + t * 2.1) - .012 * sin(y * 19 - t * 3.3))), .2 + .6 * seta(x * A, y, t)));
      if (muove) for (let i = 0; i < 16; i++) { const q = mod(t * .6 + i / 16), z = fronte - q * .13; luce(z, caso(i * 3.7 + floor(t * .6 + i / 16)), .007 + .008 * caso(i), [255, 255, 255], .3 * (1 - q)); }
    },
    scontro(e, c, v, t, tt) {
      const g = tt * .4, s = floor(g), h = g - s, a = c[0], b = c[1 % c.length], misto = a.map((q, j) => (q + b[j]) / 2);
      tutti((x, y, o) => piu(o, x < .5 ? a : b, .05 + .05 * nube(x * A * 1.6, y * 2, t) + .05));
      if (h < .5) { const x = (h * 2) ** 2 * .5;
        for (const [q, d] of [[a, 1], [b, -1]]) { const X = d > 0 ? x : 1 - x; for (let n = 0; n < 26; n++) luce(X - d * n * .011, .5 + .012 * sin(n * .7 - t * 9) * n / 8, .05 * (1 - n / 34), q, .28 * exp(-n / 10)); luce(X, .5, .06, q, 1); luce(X, .5, .24, q, .45); } }
      else { const q = (h - .5) * 2, k = 1 - q, R = q ** .7 * A * .62;
        tutti((x, y, o) => { const X = (x - .5) * A, D = hypot(X, y - .5), f = exp(-(((D - R) / (.03 + .07 * q)) ** 2)) * k + .7 * exp(-((D / (.2 + .3 * q)) ** 2)) * k ** 3, m = ss(.5 + X * 1.6); if (f > .003) { piu(o, a, f * (1 - m)); piu(o, b, f * m); } });
        for (let i = 0; i < 40; i++) { const an = caso(i * 4.1 + s) * 2 * PI, r = q ** .6 * (.25 + .75 * caso(i * 7.7 + s)) * .95; luce(.5 + cos(an) * r / A, .5 + sin(an) * r + .12 * q * q, .008, cos(an) < 0 ? a : b, k); }
        luce(.5, .5, .3, misto, k ** 6 * .7); }
    },
  };
  const scorre = {onda: 1, arcobaleno: 1, wave: 1};
  return (fx, tav, v, t, w, h, b) => {
    W = w; H = h; A = w / h; buf = b; b.fill(0); const e = (p, q = t, n = 0) => uno(fx, tav, v, p, q, n);
    if (FA[fx]) return FA[fx](e, tav, v, t, t * v);
    if (scorre[fx]) { stendi(p => e(p), -.3, 1.3); tutti((x, y, o) => { const X = x * A; pesca(o, x + .1 * sin(y * 2.7 + X * .8 + t * .35) + .05 * nube(X * 1.4, y * 2, t), 1.05 * seta(X, y, t)); }); return; }
    stendi((p, i) => uno(fx, tav, v, p, t, i), 0, 1);      // gli effetti creati dall'utente: le loro forme, un po' mosse
    tutti((x, y, o) => pesca(o, max(0, min(1, x + .035 * sin(y * 3.4 + t * .5) + .02 * nube(x * A * 2, y * 3, t))), .35 + .7 * seta(x * A, y, t)));
  };
})();
