// Kosten: was ein Stück kostet, woraus sich der Preis zusammensetzt, und ab welcher Stückzahl sich ein anderes Verfahren lohnt.
// Gerechnet wird in kosten.py. Die Angaben liegen im Projekt neben der Aufgabe, ein fertiges Ergebnis veraltet davon nicht.
import { abweichung } from './stoffe.js';
import { el, haken, pfeil, zahl, zeile } from './teile.js';

const NS = 'http://www.w3.org/2000/svg', s = (t, a = {}, ...k) => { const e = document.createElementNS(NS, t); for (const [n, v] of Object.entries(a)) e.setAttribute(n, v); e.append(...k); return e; };
export const euro = x => `${x < 100 ? Number(x).toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : zahl(x, 0)} €`;
const grob = x => `${zahl(+x.toPrecision(2), 2)} €`, stueck = n => `${zahl(n, 0)} Stück`, wochen = w => `${w[0]} bis ${w[1]} Wochen`;
const MENGEN = [1, 10, 100, 1000, 10000], ART = { Material: 'Rohstoff samt Verschnitt', Fertigung: 'Herstellen des Rohteils', Nacharbeit: 'Putzen, Entgraten, Wärmebehandlung', Bearbeitung: 'Bohrungen und Anlageflächen', Rüsten: 'Einrichten, Programm, Auftrag', Werkzeug: 'Modell, Form oder Gesenk' };

export class Kosten {
  // u: S, hol, melde, feld, klapp, geaendert, bald, speichern, tipp, sicher, sichern (Datei sichern), verweis (Adresse einer Datei), schritte (Kopfzeile neu malen)
  constructor(u) { this.u = u; this.d = this.schluessel = this.wahl = null; this.nr = 0; this.auf = new Set(); }
  get S() { return this.u.S; }
  get k() { const k = this.S.P.kosten ??= {}; k.menge ??= 100; k.lose ??= 1; k.eigen ??= {}; return k; }
  leere() { this.d = this.schluessel = this.wahl = this.fehler = null; this.nr++; }
  // Holt neu, sobald sich etwas geändert hat, das den Preis bewegt
  async frisch() {
    const S = this.S; if (!S.P) return; const a = S.P.aufgabe, v = abweichung(a.werkstoff, S.start.werkstoffe)?.v, e = S.ergebnis, k = this.k;
    const jetzt = JSON.stringify([S.name, a.werkstoff, a.fertigung?.verfahren, a.anschluesse, k, e ? [e.masse, e.dauer] : S.P.anteil, v?.preis, v?.herkunft]); if (jetzt == this.schluessel) return;
    this.schluessel = jetzt; const nr = ++this.nr;
    try { const d = await this.u.hol('kosten', S.P); if (nr != this.nr || !S.P) return; this.d = d; this.fehler = null; }
    catch (e) { if (nr != this.nr) return; this.schluessel = null; this.d = null; this.fehler = e.message; }
    this.u.schritte(); if (['kosten', 'fertigung'].includes(S.schritt)) this.u.bald();
  }
  // Das betrachtete Verfahren: angetippt, sonst das der Auslegung, sonst das günstigste
  get r() { const L = this.d?.verfahren || []; return L.find(r => r.verfahren == this.wahl) || L.find(r => r.verfahren == this.S.P.aufgabe.fertigung?.verfahren) || L[0]; }
  stand() { return this.r ? `${this.d.geschaetzt ? 'ca. ' : ''}${this.d.geschaetzt ? grob(this.r.stueck) : euro(this.r.stueck)}` : this.fehler ? 'bitte prüfen' : '…'; }
  preisFuer(key) { return this.d?.verfahren.find(r => r.verfahren == key); }

  seite() {
    const { S, feld, klapp, geaendert, tipp } = this.u, k = this.k, d = this.d, r = this.r, neu = () => geaendert(true);
    const kopf = [el('h2', null, 'Kosten'), el('p', null, d && !d.geschaetzt ? 'Gemessen am fertigen Teil.' : `Geschätzt mit ${zahl(100 * S.P.anteil, 0)} % des Bauraums. Nach der Rechnung zählt das fertige Teil.`), d && !d.geschaetzt && S.ergebnis?.veraltet && el('div.hinweis.fehler', null, el('span', null, 'Die Eingaben wurden seit der Rechnung geändert, das Teil noch nicht.'))];
    const menge = [el('div.gruppe', null, zeile('Stückzahl', feld(k, 'menge', 'Stück', { min: 1, max: 1e7, name: 'Stückzahl', tausender: true, neu: true, nach: v => k.menge = Math.round(v) })), zeile(el('span', null, 'Verteilt auf', el('small', null, 'Jedes Los wird neu gerüstet')), feld(k, 'lose', 'Lose', { min: 1, max: 1e6, name: 'Lose', tausender: true, neu: true, nach: v => k.lose = Math.round(v) }))),
      el('div.chips.mengen', { role: 'group', 'aria-label': 'Stückzahl wählen' }, MENGEN.map(n => el('button', { type: 'button', 'aria-pressed': String(k.menge == n), onclick: () => { tipp(); k.menge = n; neu(); } }, zahl(n, 0))))];
    if (!r) return [...kopf, ...menge, this.fehler ? el('div.hinweis.fehler', null, el('span', null, this.fehler)) : d ? el('div.hinweis', null, el('span', null, 'Für diesen Werkstoff ist kein Verfahren hinterlegt. Bitte unter Werkstoff eine Gruppe oder ein übliches Verfahren wählen.')) : el('p.klein', { style: 'padding:14px' }, 'Wird gerechnet …')];
    const max = Math.max(...d.arten.map(a => this.art(r, a))), gewaehlt = S.P.aufgabe.fertigung?.verfahren || 'frei', E = k.eigen[r.verfahren] ??= {}, raeum = () => { for (const [n, e] of Object.entries(k.eigen)) if (!Object.keys(e).length) delete k.eigen[n]; };
    const [preis, einheit] = euro(r.stueck).split(/\s(?=€)/);
    return [...kopf, ...menge,
      el('div.masse.preis', null, el('strong', null, preis, el('em', null, einheit)), el('p', null, `je Stück im ${r.titel}${r.weg ? `, ${r.weg}` : ''}`.replace('je Stück im Fräsen', 'je Stück gefräst').replace('gefräst, 3 Achsen', 'gefräst mit 3 Achsen').replace('gefräst, 5 Achsen', 'gefräst mit 5 Achsen')),
        el('p.klein', null, r.von < r.bis - .005 ? `Realistisch sind ${grob(r.von).slice(0, -2)} bis ${grob(r.bis)}. ` : '', `Der ganze Auftrag kostet ${euro(r.gesamt)}, Lieferzeit ${wochen(r.vorlauf)}.`)),
      r.nein.map(t => el('div.hinweis.fehler', null, el('span', null, `So nicht machbar: ${t}`))), r.hinweis.map(t => el('div.hinweis', null, el('span', null, t))),
      el('h3', null, 'Woraus sich der Preis zusammensetzt'),
      el('div.gruppe', null, d.arten.map(a => { const x = this.art(r, a), P = r.posten.filter(p => p.art == a), n = `${r.verfahren} ${a}`; if (!P.length || x < .005) return null;
        const D = el('details.art', { open: this.auf.has(n) }, el('summary', null, el('span', null, a, el('small', null, ART[a])), el('b', null, euro(x)), pfeil(), el('i', { style: `--w:${(100 * x / max).toFixed(1)}` })), P.filter(p => p.betrag >= .0005).map(p => el('div', null, el('span', null, p.name, el('small', null, p.text)), el('b', null, euro(p.betrag))))); D.ontoggle = () => D.open ? this.auf.add(n) : this.auf.delete(n); return D; })),
      el('h3', null, `Verfahren im Vergleich bei ${stueck(d.menge)}`),
      el('div.gruppe', null, d.verfahren.map(q => el('button.zeile.wahl' + (q === r ? '.an' : ''), { 'aria-pressed': String(q === r), onclick: () => { if (q !== r) tipp(); this.wahl = q.verfahren; this.u.bald(); } }, el('span', { style: 'flex:1;min-width:0' }, q.titel, el('small', null, q.nein[0] || [q.verfahren == gewaehlt && 'dafür ausgelegt', q.weg, wochen(q.vorlauf)].filter(Boolean).join(', '))), q === r && haken(), el('b' + (q.nein.length ? '.fraglich' : ''), null, euro(q.stueck))))),
      r.verfahren != gewaehlt && !r.nein.length && el('p.klein', null, el('button.textknopf', { onclick: () => this.auslegen(r) }, `Teil auf ${r.titel} auslegen`)),
      d.verfahren.filter(q => !q.nein.length).length > 0 && [el('h3', null, 'Preis je Stück über der Stückzahl'), this.kurve(r), el('p.klein', null, this.satz())],
      klapp('eigene kosten', 'Eigene Preise eintragen', Object.keys(E).length > 0 || k.material != null, el('div.gruppe', null,
        zeile('Material', feld(k, 'material', '€/kg', { ueber: 0, max: 1e6, leer: zahl(d.preis), name: 'Materialpreis', neu: true })),
        zeile('Maschine und Bediener', feld(E, 'stunde', '€/h', { ueber: 0, max: 1e5, leer: 'Richtwert', name: 'Stundensatz', nach: raeum, neu: true })),
        !/fraesen|lpbf|sls|fdm/.test(r.verfahren) && zeile('Werkzeug', feld(E, 'werkzeug', '€', { ueber: 0, max: 1e8, leer: 'Richtwert', name: 'Werkzeugkosten', tausender: true, nach: raeum, neu: true })),
        zeile('Angebot je Stück', feld(E, 'angebot', '€', { ueber: 0, max: 1e8, leer: 'freiwillig', name: 'Angebot je Stück', nach: raeum, neu: true }))),
        el('p.klein', null, `Material: ${zahl(d.preis)} €/kg${d.preisart ? `, ${d.preisart}` : ''}. Der Preis steht beim Werkstoff und lässt sich dort für alle Projekte ändern. Stundensatz, Werkzeug und Angebot gelten nur für ${r.titel}.`)),
      el('button.knopf.breit', { style: 'margin-top:16px', onclick: this.u.sicher(() => this.blatt()) }, 'Kostenblatt sichern'),
      el('p.klein', null, 'Richtwerte ohne Steuer aus veröffentlichten Kostensätzen, Stand 2026. Zum Vergleichen und Auslegen gut genug, ein Angebot ersetzen sie nicht. Im Kostenblatt steht jeder Rechenschritt.')];
  }
  art(r, a) { return r.posten.reduce((x, p) => x + (p.art == a ? p.betrag : 0), 0); }
  satz() {
    const d = this.d, t = k => d.verfahren.find(r => r.verfahren == k).titel, B = d.bereiche; if (d.verfahren.length < 2) return ''; if (!B.length) return 'Diese Form lässt sich so mit keinem der Verfahren fertigen.'; if (B.length < 2) return `Am günstigsten ist hier bei jeder Stückzahl ${t(B[0].verfahren)}.`;
    return `Am günstigsten ist erst ${t(B[0].verfahren)}, ` + B.slice(1).map(b => `ab rund ${stueck(b.ab)} ${t(b.verfahren)}`).join(', ') + '.';
  }
  auslegen(r) {
    const a = this.S.P.aufgabe, alt = a.fertigung, setze = f => { a.fertigung = f; this.u.geaendert(true); }; setze({ verfahren: r.verfahren });
    this.u.melde(`Ausgelegt wird jetzt auf ${r.titel}.${this.S.ergebnis ? ' Bitte neu berechnen.' : ''}`, { text: 'Rückgängig', tu: () => setze(alt) });
  }
  async blatt() { await this.u.speichern(); if (this.S.start.eigen) return this.u.sichern('kostenblatt.csv'); el('a', { href: this.u.verweis('kostenblatt.csv'), download: '' }).click(); }

  /* ---------- Kurven: beide Achsen in Zehnerschritten, das gewählte Verfahren blau, die anderen grau ---------- */
  kurve(r) {
    const d = this.d, N = d.mengen, L = d.verfahren.filter(q => !q.nein.length || q === r), B = 356, H = 214, l = 58, re = 26, o = 14, u = 26, lg = Math.log10;
    const lo = lg(Math.min(...L.flatMap(q => q.kurve))) - .06, hoch = lg(Math.max(...L.flatMap(q => q.kurve))), hi = Math.max(lo + 1, Math.min(hoch + .05, lo + 3.6)), X = n => l + (B - l - re) * lg(n) / lg(N.at(-1)), Y = p => o + (H - o - u) * (hi - lg(p)) / (hi - lo);
    const zug = q => q.kurve.map((p, i) => `${i ? 'L' : 'M'}${X(N[i]).toFixed(1)} ${Y(p).toFixed(1)}`).join(''), kurz = p => p >= 1e6 ? `${zahl(p / 1e6, 0)} Mio. €` : `${zahl(p, 2)} €`, G = [];
    for (let k = Math.ceil(lo); k <= hi; k++) G.push(10 ** k); if (G.length < 3) for (let k = Math.floor(lo); k <= hi; k++) for (const m of [2, 5]) { const p = m * 10 ** k; if (lg(p) > lo && lg(p) < hi) G.push(p); }
    const zeiger = s('line', { class: 'faden', y1: o, y2: H - u }), punkt = s('circle', { r: 4.5, class: 'punkt2' }), tipp = el('div.kurventipp', { hidden: true });
    const bild = s('svg', { viewBox: `0 0 ${B} ${H}`, role: 'img', 'aria-label': `Preis je Stück über der Stückzahl. ${this.satz()}` },
      s('clipPath', { id: 'kurvenfeld' }, s('rect', { x: l, y: o - 4, width: B - l - re + 6, height: H - o - u + 8 })),
      ...G.map(p => s('g', { class: 'netz' }, s('line', { x1: l, x2: B - re, y1: Y(p), y2: Y(p) }), s('text', { x: l - 7, y: Y(p) + 4, 'text-anchor': 'end' }, kurz(p)))),
      ...[1, 10, 100, 1000, 10000, 100000].map(n => s('text', { class: 'netz', x: X(n), y: H - 8, 'text-anchor': 'middle' }, zahl(n, 0))),
      s('g', { 'clip-path': 'url(#kurvenfeld)' }, ...L.filter(q => q !== r).map(q => s('path', { class: 'kurve', d: zug(q) })), s('path', { class: 'kurve an', d: zug(r) })), zeiger, punkt);
    const wo = (i, zeig) => { const x = X(N[i]), y = Math.max(o, Y(r.kurve[i])); zeiger.setAttribute('x1', x); zeiger.setAttribute('x2', x); punkt.setAttribute('cx', x); punkt.setAttribute('cy', y); tipp.hidden = !zeig; if (!zeig) return;
      tipp.replaceChildren(el('b', null, stueck(N[i])), ...[...L].sort((a, b) => a.kurve[i] - b.kurve[i]).slice(0, 6).map(q => el('div' + (q === r ? '.an' : ''), null, el('span', null, q.titel), el('span', null, euro(q.kurve[i]))))); tipp.classList.toggle('links', x > B / 2); tipp.style.left = `${100 * x / B}%`; };
    const nah = n => N.reduce((b, q, i) => Math.abs(lg(q / n)) < Math.abs(lg(N[b] / n)) ? i : b, 0), hier = nah(d.menge), k = el('div.gruppe.kurven', null, bild, tipp), stelle = e => { const b = bild.getBoundingClientRect(); return nah(10 ** (lg(N.at(-1)) * Math.min(1, Math.max(0, ((e.clientX - b.left) * B / b.width - l) / (B - l - re))))); };
    k.onpointermove = e => wo(stelle(e), true); k.onpointerleave = () => wo(hier); k.onclick = e => { this.u.tipp(); this.k.menge = N[stelle(e)]; this.u.geaendert(true); }; k.title = 'Klicken übernimmt die Stückzahl'; wo(hier); return k;
  }
}
