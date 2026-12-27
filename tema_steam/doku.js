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
/* I testi: i grigi restano quelli di Steam, quelli in evidenza prendono la tinta ma sempre chiari abbastanza da leggersi */
const scritti = new Map();
function testo(t) {
  let v = scritti.get(t); if (v !== undefined) return v;
  v = t; const c = leggi(t);
  if (c) { const [L, C, H] = oklch(c[0], c[1], c[2]); if (C > .06 && H > 205 && H < 290) v = tinta(t).replace(/oklch\([\d.]+/, "oklch(" + Math.max(L, .74).toFixed(3)); }
  scritti.set(t, v); return v;
}
const SCRITTA = /(?<![\w-])(?:color|fill|caret-color|-webkit-text-fill-color): [^;]+/.source;
const COLORE = /url\((?:"[^"]*"|'[^']*'|[^)]*)\)|rgba?\([^()]*\)|#[0-9a-f]{3,8}\b/gi, TUTTO = new RegExp(`${SCRITTA}|${COLORE.source}`, "gi");
const cambia = x => /^url/i.test(x) ? x : /^(color|fill|caret|-webkit)/i.test(x) ? x.replace(COLORE, testo) : tinta(x);
function regole(lista) {
  for (const r of lista) {
    if (r.style) { const t = r.style.cssText; if (t.includes("rgb") || t.includes("#")) { const n = t.replace(TUTTO, cambia); if (n !== t) r.style.cssText = n; } }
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

/* ---- la luce che si muove: gli stessi effetti dei LED, allo stesso istante, sugli sfondi della finestra ----
   Un quadro di al massimo PUNTI punti allargato, sempre scuro, che sta SOTTO a tutta la pagina: scritte, riquadri e copertine ci passano sopra.
   Perché si veda, gli sfondi grandi di Steam diventano trasparenti e i riquadri pieni (posa). Solo nelle finestre grandi, non nei menu. */
/*EFFETTI*/
/*QUADRI*/
const PUNTI = 9000, VELO = .42, TETTO = 38, FONDO = [20, 23, 30], FINESTRE = ["MainSteamWindow", "FriendsList", "FriendChatWindow", "Settings", "GameProperties"];
/* I nomi delle classi di Steam sono sigle che cambiano a ogni aggiornamento: le parti si riconoscono dalla forma.
   fondo = copre quasi metà finestra, trasparente. barra = colonna dei giochi e strisce in alto e in basso, piene. piano = i riquadri, pieni anche se Steam li fa velati. */
const STILE = `html[data-doku-luce] [data-doku=fondo]{background-color:transparent!important;background-image:none!important}
html[data-doku-luce] [data-doku-prima=fondo]::before,html[data-doku-luce] [data-doku-dopo=fondo]::after{background:none!important}
html[data-doku-luce] [data-doku=barra]{background-color:oklch(.215 calc(.026 * var(--doku-c2,1)) var(--doku-h2,260))!important}
html[data-doku-luce] [data-doku=piano]{background-color:oklch(.265 calc(.03 * var(--doku-c2,1)) var(--doku-h2,260))!important}`;
const pieno = c => { const n = leggi(c); return n ? n[3] > .02 : !/^(transparent|none)?$/.test(c); };
const sfondo = s => { const u = s.backgroundImage.includes("url("), i = s.backgroundImage !== "none"; return {foto: u, c: pieno(s.backgroundColor) || i}; };
let dopo = 0; const note = new WeakMap();                        // cosa si è deciso per ogni pezzo: una volta cambiato, il suo sfondo vero non si può più rileggere senza farlo lampeggiare
function posa() {
  dopo = 0; if (!simuove()) return;
  if (!document.getElementById("doku-posa")) { const e = document.createElement("style"); e.id = "doku-posa"; e.textContent = STILE; document.head.append(e); visti.add(e.sheet); }
  const W = innerWidth, H = innerHeight, area = W * H;
  const metti = [], fila = [document.body];
  while (fila.length) {
    const e = fila.pop(); if (e.id === "doku-luce" || e.classList.contains("FullModalOverlay") || e.classList.contains("ModalOverlayContent")) continue;      // le finestrelle di Steam tengono il loro velo scuro
    const q = e.getBoundingClientRect(), w = Math.min(q.right, W) - Math.max(q.left, 0), h = Math.min(q.bottom, H) - Math.max(q.top, 0), corpo = e === document.body;
    // una lista lunga da scorrere conta per quello che se ne vede; i pezzi piccoli non si guardano, né loro né quello che hanno dentro.
    // Chi non ha misura (un contenitore vuoto con figli liberi) si attraversa e basta
    const niente = q.width < 1 || q.height < 1;
    if (!corpo && !niente && (w < 150 || h < 36)) continue;
    let tipo = "", prima = "", ultimo = "";
    if (!niente && !/^(IMG|VIDEO|CANVAS|BUTTON|INPUT|SVG)$/i.test(e.nodeName)) {
      const colonna = h > H * .6 && w > W * .08 && w < W * .36 && (q.left < 4 || q.right > W - 4), striscia = w > W * .9 && h < H * .16 && (q.top < 4 || q.bottom > H - 4);
      const forma = corpo || w * h > area * .42 ? "grande" : colonna || striscia ? "barra" : q.width > 180 && q.height > 44 ? "riquadro" : "", n = note.get(e);
      if (n && n[0] === forma) [, tipo, prima, ultimo] = n;
      else if (n) { note.delete(e); riposa(60); }                   // ha cambiato forma: ora torna com'era, al prossimo giro si riguarda
      else if (forma === "barra") tipo = "barra";
      else if (forma) {
        const f = sfondo(getComputedStyle(e));
        if (f.c && !f.foto) tipo = forma === "grande" ? "fondo" : "piano";
        if (forma === "grande") {
          const a = getComputedStyle(e, "::before"), b = getComputedStyle(e, "::after");
          if (a.content !== "none" && sfondo(a).c && !sfondo(a).foto) prima = "fondo";
          if (b.content !== "none" && sfondo(b).c && !sfondo(b).foto) ultimo = "fondo";
        }
      }
      if (tipo || prima || ultimo) note.set(e, [forma, tipo, prima, ultimo]);
    }
    metti.push([e, tipo, prima, ultimo]);
    if (tipo !== "barra" && tipo !== "piano") for (const x of e.children) fila.push(x);
  }
  for (const [e, ...v] of metti) ["data-doku", "data-doku-prima", "data-doku-dopo"].forEach((n, i) => { if ((e.getAttribute(n) || "") !== v[i]) v[i] ? e.setAttribute(n, v[i]) : e.removeAttribute(n); });
  document.documentElement.setAttribute("data-doku-luce", "");
}
const riposa = (t = 120) => { if (!dopo) dopo = setTimeout(posa, t); };
const calmo = matchMedia("(prefers-reduced-motion: reduce)"), GRANA = Float32Array.from({length: 4096}, () => Math.random());
let tela = null, g = null, foto = null, ora3 = null, prima3 = null, gira = 0, cambiato = 0, giro = 0;
const simuove = () => !!(d && d.muove && d.effetto && !document.hidden && !calmo.matches && FINESTRE.some(f => document.documentElement.classList.contains("MillenniumWindow_" + f)));
function anima() {
  clearTimeout(gira); gira = 0; cambiato = performance.now();
  if (!simuove()) { if (tela) tela.style.opacity = "0"; document.documentElement.removeAttribute("data-doku-luce"); return; }
  if (!tela || !tela.isConnected) {
    tela = document.createElement("canvas"); tela.id = "doku-luce"; tela.setAttribute("aria-hidden", "true"); foto = null;
    tela.style.cssText = "position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:-1;opacity:0;transition:opacity .6s";
    document.body.prepend(tela); g = tela.getContext("2d");
  }
  tela.style.opacity = "1"; posa(); passo();
}
function misura() {      // punti quadrati, quanti ne servono per la forma della finestra
  const w = Math.max(1, innerWidth), h = Math.max(1, innerHeight), k = Math.min(1 / 8, Math.sqrt(PUNTI / (w * h))), W = Math.max(8, Math.round(w * k)), H = Math.max(8, Math.round(h * k));
  if (foto && foto.width === W && foto.height === H) return;
  tela.width = W; tela.height = H; foto = g.createImageData(W, H); ora3 = new Float32Array(W * H * 3); prima3 = null;
}
function passo() {
  gira = 0; if (!simuove()) return anima();
  const via = performance.now();
  try {
    misura(); quadro(d.effetto, d.tavolozza, d.velocita, Math.max(0, Date.now() / 1000 - d.inizio), foto.width, foto.height, ora3);
    const o = foto.data, n = foto.width * foto.height, f = prima3 && via - cambiato < 900 ? .13 : 1; prima3 ??= new Float32Array(ora3); giro = (giro + 1009) & 4095;      // cambio scena: una dissolve nell'altra
    for (let i = 0; i < n; i++) {
      const a = i * 3, b = i * 4;
      const troppo = Math.min(1, 255 / Math.max(1, ora3[a], ora3[a + 1], ora3[a + 2]));      // si abbassa tutto insieme, se no il colore cambia
      for (let j = 0; j < 3; j++) prima3[a + j] += (ora3[a + j] * troppo - prima3[a + j]) * f;
      // l = quanto sembra chiara la luce: oltre TETTO si abbassa, se no i testi grigi non si leggono. FONDO è lo sfondo scuro di Steam, su cui la luce si posa. La grana toglie i gradini dalle sfumature
      const v = VELO * d.forza, R = prima3[a] * v, G = prima3[a + 1] * v, B = prima3[a + 2] * v, l = Math.sqrt(.2126 * R * R + .7152 * G * G + .0722 * B * B), k = v * Math.min(1, TETTO / (l + 1e-6)), p = 1, z = GRANA[(i + giro) & 4095];
      for (let j = 0; j < 3; j++) o[b + j] = Math.floor(prima3[a + j] * k + FONDO[j] * p + z);
      o[b + 3] = 255;
    }
    g.putImageData(foto, 0, 0);
  } catch { tela.style.opacity = "0"; document.documentElement.removeAttribute("data-doku-luce"); return; }                    // un effetto che questo tema non conosce: restano i colori
  const costo = performance.now() - via; gira = setTimeout(passo, Math.max(33 - costo, costo * 3));      // mai più di un quarto del tempo, su un PC lento va più piano
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) { guarda(); anima(); } });

fogli(); guarda(); setInterval(guarda, 1000); setInterval(riposa, 1500);
addEventListener("resize", () => riposa()); addEventListener("scroll", () => riposa(), {capture: true, passive: true});
new MutationObserver(m => { if (m.some(x => x.target !== document.head && x.addedNodes.length)) riposa(); for (const x of m) for (const n of x.addedNodes) if (n.nodeName === "LINK" || n.nodeName === "STYLE") { n.addEventListener("load", fogli); fogli(); } }).observe(document.documentElement, {childList: true, subtree: true});
