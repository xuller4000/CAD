// Urheber: Tristan Glas, © 2026
// Aufbau Schritt für Schritt: zeigt live, wo Material dazukommt und wegfällt, und spielt die Schritte später wieder ab.
import { Ansicht } from './ansicht.js';

const NS = 'http://www.w3.org/2000/svg';
const gramm = x => { const f = (v, n, e) => `${v.toLocaleString('de-DE', { maximumFractionDigits: n })} ${e}`; return x >= 1000 ? f(x / 1000, 2, 'kg') : f(x, x >= 100 ? 0 : x >= 10 ? 1 : 2, 'g'); };
const uhr = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
export const ERKLAERT = {
  'Nährboden': 'Der ganze Bauraum wird belastet. So zeigt sich, wo Material überhaupt gebraucht wird.',
  'Keimung': 'Entlang der Kraftwege sprießen die ersten Stränge.',
  'Stränge anpassen': 'Die Stränge wandern dorthin, wo die Kraft fließt.',
  'Lastwege suchen': 'Material wandert von schwach belasteten Stellen zu den Lastwegen.',
  'Wandstärken anpassen': 'Jede Wand und jeder Stab bekommt die Dicke, die seine Spannung verlangt.',
  'Form wachsen lassen': 'Heiße Stellen wachsen, kalte schrumpfen. Überflüssige Stränge werden gekappt.',
  'Feinschritt': 'Dasselbe auf feinerem Raster.',
  'Glätten und dimensionieren': 'Die Oberfläche wird glatt gezogen, jeder Strang bekommt seine Dicke.',
  'Oberfläche straken': 'Beulen und Knicke verschwinden.',
  'Kerben ausheilen': 'An Kerben mit hoher Spannung wächst Material nach.',
  'Wellen ausgleichen': 'Knubbel und lange Wellen verschwinden aus den Strängen.',
  'Umlagern bis jeder Knoten hält': 'Material geht von kalten Stellen weg und kommt an die höchsten Spannungen.',
  'CAD-Körper und Nachweis': 'Die Form ist fertig. Jetzt entsteht der CAD-Körper und wird nachgerechnet.',
};

export class Aufbau {
  // hol(nr) liefert ein Bild, gezeigt(meta) wird nach jedem Bild gerufen
  constructor(kasten, A, hol, gezeigt) { Object.assign(this, { kasten, A, hol, gezeigt }); this.ruhig = matchMedia('(prefers-reduced-motion: reduce)'); this.farbig = true; this.leere(); this.baue(); }
  leere() { this.liste = []; this.i = -1; this.live = false; this.spielt = false; this.lager = new Map(); this.lauf = (this.lauf || 0) + 1; this.A.setze('bau', null); this.A.setze('weg', null); }
  baue() {
    const k = this.kasten; k.innerHTML = `<button id="spiel" class="rund" title="Abspielen (Leertaste)"></button>
<div class="spur"><div class="zeilen"><b id="was"></b><span id="wann"></span><span class="dazu" id="dazu"></span><span class="weg" id="weg"></span></div>
<div class="bahn"><svg preserveAspectRatio="none" aria-hidden="true"></svg><input type="range" id="stelle" min="0" max="0" value="0" step="1" aria-label="Schritt im Aufbau"></div></div>
<button id="live" class="knopf">Live</button>`;
    this.t = Object.fromEntries(['spiel', 'was', 'wann', 'dazu', 'weg', 'stelle', 'live'].map(n => [n, k.querySelector('#' + n)])); this.svg = k.querySelector('svg');
    this.t.stelle.oninput = () => { const i = +this.t.stelle.value; this.live = false; this.halt(); this.zeige(i); };
    this.t.spiel.onclick = () => this.spielt ? this.halt() : this.spiele();
    this.t.live.onclick = () => { this.halt(); this.live = true; this.zeige(this.liste.length - 1); };
  }
  sichtbar(an, laeuft) { this.kasten.hidden = !an || !this.liste.length; this.t.live.hidden = !laeuft; if (!an) this.halt(); if (!laeuft) this.live = false; document.body.classList.toggle('zeitleiste', !this.kasten.hidden); this.male(); }
  dazu(bilder) {
    if (!bilder.length) return; const erst = !this.liste.length; this.liste.push(...bilder); this.t.stelle.max = this.liste.length - 1; this.balken();
    if (this.live && !this.kasten.hidden) this.zeige(this.liste.length - 1); else this.male(); return erst;
  }
  balken() {
    const L = this.liste, n = Math.max(L.length, 24), w = x => Math.cbrt(x || 0), hoch = Math.max(1e-9, ...L.map(b => Math.max(w(b.plus), w(b.minus)))), teile = [];
    const r = (x, y, b, h, kl) => { const e = document.createElementNS(NS, 'rect'); e.setAttribute('x', x); e.setAttribute('y', y); e.setAttribute('width', b); e.setAttribute('height', h); e.setAttribute('class', kl); teile.push(e); };
    L.forEach((b, i) => {
      if (i && L[i - 1].was != b.was) r(i - .04, 0, .08, 40, 'grenze');
      const p = 19 * w(b.plus) / hoch, m = 19 * w(b.minus) / hoch; r(i + .14, 20 - Math.max(p, .5), .72, Math.max(p, .5), 'dazu'); r(i + .14, 20, .72, Math.max(m, .5), 'weg');
    });
    this.zeiger = document.createElementNS(NS, 'rect'); this.zeiger.setAttribute('class', 'zeiger'); this.zeiger.setAttribute('y', 0); this.zeiger.setAttribute('height', 40); this.zeiger.setAttribute('width', 1);
    this.svg.setAttribute('viewBox', `0 0 ${n} 40`); this.svg.replaceChildren(this.zeiger, ...teile); this.t.stelle.style.width = `${100 * L.length / n}%`;
  }
  male() {
    const b = this.liste[this.i], T = this.t; T.spiel.innerHTML = this.spielt ? '<svg viewBox="0 0 20 20"><path d="M6 4h3v12H6zM11 4h3v12h-3z"/></svg>' : '<svg viewBox="0 0 20 20"><path d="M6.5 3.8v12.4L16.2 10z"/></svg>';
    T.spiel.setAttribute('aria-label', this.spielt ? 'Anhalten' : 'Abspielen'); T.live.setAttribute('aria-pressed', String(this.live)); if (!b) return;
    T.stelle.value = this.i; T.stelle.setAttribute('aria-valuetext', `Schritt ${this.i + 1} von ${this.liste.length}, ${b.was}`); this.zeiger?.setAttribute('x', this.i);
    T.was.textContent = b.was; T.wann.textContent = `Schritt ${this.i + 1} von ${this.liste.length}, ${uhr(b.t)} min`;
    T.dazu.textContent = b.plus == null ? '' : `+ ${gramm(b.plus)}`; T.weg.textContent = b.minus == null ? '' : `− ${gramm(b.minus)}`;
  }
  bild(i) {
    const nr = this.liste[i].nr; let p = this.lager.get(nr);
    if (!p) { p = this.hol(nr).then(d => Ansicht.entpacke(d)); p.catch(() => this.lager.delete(nr)); this.lager.set(nr, p); while (this.lager.size > 10) this.lager.delete(this.lager.keys().next().value); }
    return p;
  }
  // Immer nur ein Bild zur Zeit laden; ist inzwischen ein anderes gewünscht, gleich dorthin
  async zeige(i) {
    if (i < 0 || i >= this.liste.length) return; this.soll = i; if (this.laedt) return this.laedt;
    return this.laedt = (async () => {
      const lauf = this.lauf;
      while (this.soll != null) {
        const j = this.soll; this.soll = null; let d;
        try { d = await this.bild(j); } catch { continue; }
        if (lauf != this.lauf) return; if (this.kasten.hidden) return;
        const vorwaerts = j > this.i; this.i = j; this.A.wuchs(d); this.male(); this.gezeigt(this.liste[j]); this.bewege(vorwaerts, !!d.neu.S);
      }
    })().finally(() => this.laedt = null);
  }
  // Fläche wandert von der alten zur neuen Lage, der Schatten des Weggefallenen verblasst
  bewege(an, wandert) {
    cancelAnimationFrame(this.uhr); const A = this.A, t0 = performance.now(), D = this.spielt ? 520 : 800; A.glut = this.farbig ? 1 : 0; A.zeige('weg', this.farbig);
    const ende = () => { A.zurueck = 0; A.deckung('weg', .3); A.neu(); }; if (!an || !wandert || this.ruhig.matches) return ende();
    const schritt = t => { const x = Math.min(1, (t - t0) / D), e = 1 - (1 - x) ** 3; A.zurueck = 1 - e; A.deckung('weg', .72 - .42 * e); A.neu(); if (x < 1) this.uhr = requestAnimationFrame(schritt); else ende(); };
    schritt(t0);
  }
  faerbe(an) { this.farbig = an; this.A.glut = an ? 1 : 0; this.A.zeige('weg', an); this.A.neu(); }
  halt() { this.spielt = false; clearTimeout(this.takt); this.male(); }
  async spiele() {
    if (this.liste.length < 2) return; this.live = false; this.spielt = true; const lauf = this.lauf; let i = this.i >= this.liste.length - 1 ? 0 : this.i + 1; this.male();
    const los = async () => {
      if (!this.spielt || lauf != this.lauf) return; const t0 = performance.now(); await this.zeige(i); if (!this.spielt || lauf != this.lauf) return;
      if (++i >= this.liste.length) return this.halt(); this.bild(i).catch(() => 0); this.takt = setTimeout(los, Math.max(60, 620 - (performance.now() - t0)));
    };
    await los();
  }
}
