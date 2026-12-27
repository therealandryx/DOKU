/* DOKU per Steam. Cambia solo i colori: non legge pagine, account o messaggi, e non manda niente a nessuno.
   I blu di Steam diventano due tinte (--doku-*) senza toccare la loro chiarezza, così le scritte restano leggibili.
   I colori arrivano da doku.json, che sta qui accanto e che scrive DOKU (steam.py). Verdi, rossi e gialli restano: vogliono dire qualcosa. */
const lineare = v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4;
function oklch(r, g, b) {
  [r, g, b] = [r, g, b].map(lineare);
  const l = Math.cbrt(.4122214708 * r + .5363325363 * g + .0514459929 * b), m = Math.cbrt(.2119034982 * r + .6806995451 * g + .1073969566 * b), s = Math.cbrt(.0883024619 * r + .2817188376 * g + .6299787005 * b);
  const a = 1.9779984951 * l - 2.428592205 * m + .4505937099 * s, z = .0259040371 * l + .7827717662 * m - .808675766 * s;
  return [.2104542553 * l + .793617785 * m - .0040720468 * s, Math.hypot(a, z), (Math.atan2(z, a) * 180 / Math.PI + 360) % 360];
}
function leggi(t) {                                  // "rgb(1, 2, 3)" o "#123" -> [r, g, b, trasparenza], o null
  if (t[0] === "#") {
    let h = t.slice(1); if (h.length < 5) h = [...h].map(c => c + c).join("");
    if (h.length !== 6 && h.length !== 8) return null;
    const n = [0, 2, 4, 6].map(i => parseInt(h.slice(i, i + 2), 16)); return [n[0], n[1], n[2], h.length === 8 ? +(n[3] / 255).toFixed(3) : 1];
  }
  const n = t.slice(t.indexOf("(") + 1, -1).split(/[\s,/]+/).filter(Boolean).map(x => x.endsWith("%") ? NaN : +x);
  return n.length >= 3 && n.every(Number.isFinite) ? [n[0], n[1], n[2], n[3] ?? 1] : null;
}
const fatti = new Map();
function tinta(t) {
  let v = fatti.get(t); if (v !== undefined) return v;
  v = t; const c = leggi(t);
  if (c) {
    const [L, C, H] = oklch(c[0], c[1], c[2]);
    if (C > .006 && H > 205 && H < 290) {
      const forte = C > .06, k = forte ? 1 : 2;                     // forte = pulsanti e scritte in evidenza, il resto sono gli sfondi
      v = `oklch(${L.toFixed(3)} calc(${(forte ? C : C * 1.7).toFixed(4)} * var(--doku-c${k}, 1)) var(--doku-h${k}, ${H.toFixed(0)})${c[3] < 1 ? ` / ${c[3]}` : ""})`;
    }
  }
  fatti.set(t, v); return v;
}
const COLORE = /url\((?:"[^"]*"|'[^']*'|[^)]*)\)|rgba?\([^()]*\)|#[0-9a-f]{3,8}\b/gi;
function regole(lista) {
  for (const r of lista) {
    if (r.style) { const t = r.style.cssText; if (t.includes("rgb") || t.includes("#")) { const n = t.replace(COLORE, x => x[0] === "u" || x[0] === "U" ? x : tinta(x)); if (n !== t) r.style.cssText = n; } }
    if (r.cssRules && r.cssRules.length) regole(r.cssRules);
  }
}
const visti = new WeakSet();
function fogli() {
  for (const f of document.styleSheets) if (!visti.has(f)) { try { const r = f.cssRules; visti.add(f); regole(r); } catch { /* non è ancora arrivato, o è di un altro sito */ } }
}
let ora = "", d = null, arco = 0;
function metti() {
  const s = document.documentElement.style, c = d.colori.map(([r, g, b]) => oklch(r, g, b)), [a, b] = [c[0], c[1] || c[0]];
  const forza = x => Math.min(1.25, x[1] / .15).toFixed(2);        // una scena bianca o grigia rende grigio anche Steam
  s.setProperty("--doku-h1", a[2].toFixed(0)); s.setProperty("--doku-c1", forza(a)); s.setProperty("--doku-h2", b[2].toFixed(0)); s.setProperty("--doku-c2", forza(b));
}
async function guarda() {
  if (document.hidden) return;
  if (arco && Date.now() - arco > 3000) { arco = Date.now(); const h = arco / 1000 * 3 % 360; for (const k of [1, 2]) document.documentElement.style.setProperty(`--doku-h${k}`, ((h + k * 40) % 360).toFixed(0)); }
  try {
    const t = await (await fetch(new URL("doku.json", import.meta.url).href + "?t=" + Date.now(), {cache: "no-store"})).text(); if (t === ora) return;
    const n = JSON.parse(t); if (!Array.isArray(n.colori) || !n.colori.length) return; ora = t; d = n; metti(); arco = d.arcobaleno ? 1 : 0; anima();
  } catch { /* scritto a metà o tema tolto: si riprova */ }
}

/* ---- la luce che si muove: gli stessi effetti dei LED, allo stesso istante, stesa sopra alla finestra ----
   Una riga di 64 punti allargata: dove l'effetto è scuro è trasparente, così le scritte si leggono. Solo nelle finestre grandi di Steam, non nei menu. */
/*EFFETTI*/
const PUNTI = 64, VELO = .3, FINESTRE = ["MainSteamWindow", "FriendsList", "FriendChatWindow", "Settings", "GameProperties"];
const calmo = matchMedia("(prefers-reduced-motion: reduce)");
let tela = null, g = null, riga = null, gira = 0;
const simuove = () => !!(d && d.muove && d.effetto && !document.hidden && !calmo.matches && FINESTRE.some(f => document.documentElement.classList.contains("MillenniumWindow_" + f)));
function anima() {
  clearTimeout(gira); gira = 0;
  if (!simuove()) { if (tela) tela.style.opacity = "0"; return; }
  if (!tela || !tela.isConnected) {
    tela = document.createElement("canvas"); tela.id = "doku-luce"; tela.width = PUNTI; tela.height = 1; tela.setAttribute("aria-hidden", "true");
    tela.style.cssText = "position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:2147483000;opacity:0;transition:opacity .6s";
    document.body.append(tela); g = tela.getContext("2d"); riga = g.createImageData(PUNTI, 1);
  }
  tela.style.opacity = "1"; passo();
}
function passo() {
  gira = 0; if (!simuove()) return anima();
  try {
    const t = Math.max(0, Date.now() / 1000 - d.inizio), o = riga.data;
    for (let i = 0; i < PUNTI; i++) {
      const c = uno(d.effetto, d.tavolozza, d.velocita, i / (PUNTI - 1), t, i), m = Math.min(255, Math.max(c[0], c[1], c[2])), k = m > 0 ? 255 / Math.max(m, c[0], c[1], c[2]) : 0;
      o[i * 4] = c[0] * k; o[i * 4 + 1] = c[1] * k; o[i * 4 + 2] = c[2] * k; o[i * 4 + 3] = m * VELO * d.forza;
    }
    g.putImageData(riga, 0, 0);
  } catch { tela.style.opacity = "0"; return; }                    // un effetto che questo tema non conosce: restano i colori
  gira = setTimeout(passo, 33);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) { guarda(); anima(); } });

fogli(); guarda(); setInterval(guarda, 1000);
new MutationObserver(m => { for (const x of m) for (const n of x.addedNodes) if (n.nodeName === "LINK" || n.nodeName === "STYLE") { n.addEventListener("load", fogli); fogli(); } }).observe(document.documentElement, {childList: true, subtree: true});
