// Urheber: Tristan Glas, © 2026
// Kosten: was ein Stück kostet, woraus sich der Preis zusammensetzt, und ab welcher Stückzahl sich ein anderes Verfahren lohnt.
// Gerechnet wird in kosten.py. Die Angaben liegen im Projekt neben der Aufgabe, ein fertiges Ergebnis veraltet davon nicht.
import { abweichung } from './stoffe.js';
import { el, haken, kopf, mit, pfeil, teil, zahl, zeile } from './teile.js';

const NS = 'http://www.w3.org/2000/svg', s = (t, a = {}, ...k) => { const e = document.createElementNS(NS, t); for (const [n, v] of Object.entries(a)) e.setAttribute(n, v); e.append(...k); return e; };
export const euro = x => `${x < 100 ? Number(x).toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : zahl(x, 0)} €`;
const grob = x => `${zahl(+x.toPrecision(2), 2)} €`, stueck = n => `${zahl(n, 0)} Stück`, wochen = w => `${w[0]} bis ${w[1]} Wochen`;
const MENGEN = [1, 10, 100, 1000, 10000];

export class Kosten {
  // u: S, hol, melde, feld, klapp, geaendert, bald, speichern, tipp, sicher, sichern (Datei sichern), verweis (Adresse einer Datei), schritte (Kopfzeile neu malen)
  constructor(u) { this.u = u; this.d = this.schluessel = this.wahl = null; this.nr = 0; this.auf = new Set(); this.sicht = 'schritt'; }
  get S() { return this.u.S; }
  get k() { const k = this.S.P.kosten ??= {}; k.menge ??= 100; k.lose ??= 1; k.eigen ??= {}; return k; }
  leere() { this.d = this.schluessel = this.wahl = this.fehler = null; this.nr++; }
  // Holt neu, sobald sich etwas geändert hat, das den Preis bewegt. Ohne fertiges Teil gibt es keine Kosten.
  async frisch() {
    const S = this.S; if (!S.P) return; if (!S.ergebnis) { if (this.d) this.leere(); return; } const a = S.P.aufgabe, v = abweichung(a.werkstoff, S.start.werkstoffe)?.v, e = S.ergebnis, k = this.k;
    const jetzt = JSON.stringify([S.name, a.werkstoff, a.fertigung?.verfahren, a.anschluesse, k, [e.masse, e.dauer], v?.preis, v?.herkunft]); if (jetzt == this.schluessel) return;
    this.schluessel = jetzt; const nr = ++this.nr;
    try { const d = await this.u.hol('kosten', S.P); if (nr != this.nr || !S.P) return; this.d = d; this.fehler = null; }
    catch (e) { if (nr != this.nr) return; this.schluessel = null; this.d = null; this.fehler = e.message; }
    this.u.schritte(); if (S.schritt == 'kosten') this.u.bald();
  }
  // Das betrachtete Verfahren: angetippt, sonst das der Auslegung, sonst das günstigste
  get r() { const L = this.d?.verfahren || []; return L.find(r => r.verfahren == this.wahl) || L.find(r => r.verfahren == this.S.P.aufgabe.fertigung?.verfahren) || L[0]; }
  stand() { return !this.S.ergebnis ? 'offen' : this.r ? euro(this.r.stueck) : this.fehler ? 'bitte prüfen' : '…'; }

  seite() {
    const { S, feld, klapp, geaendert, tipp } = this.u; if (!S.ergebnis) return [kopf('Kosten'), el('p', null, 'Die Kosten folgen aus dem fertigen Teil. Erst berechnen.')];
    const k = this.k, d = this.d, r = this.r, neu = () => geaendert(true);
    const oben = [kopf('Kosten', 'Gerechnet am fertigen Teil und seinem Fertigungsverfahren.', 'Richtwerte ohne Steuer aus veröffentlichten Kostensätzen, Stand 2026. Ein Angebot ersetzen sie nicht. Im Kostenblatt steht jeder Rechenschritt mit Beleg.'), S.ergebnis.veraltet && el('div.hinweis.fehler', null, el('span', null, 'Eingaben geändert, die Kosten gelten noch für das alte Teil.'))];
    const menge = [el('div.gruppe', null, zeile('Stückzahl', feld(k, 'menge', '', { min: 1, max: 1e7, name: 'Stückzahl', tausender: true, neu: true, nach: v => k.menge = Math.round(v) }))),
      el('div.chips.mengen', { role: 'group', 'aria-label': 'Stückzahl wählen' }, MENGEN.map(n => el('button', { type: 'button', 'aria-pressed': String(k.menge == n), onclick: () => { tipp(); k.menge = n; neu(); } }, zahl(n, 0))))];
    if (!r) return [...oben, ...menge, this.fehler ? el('div.hinweis.fehler', null, el('span', null, this.fehler)) : d ? el('div.hinweis', null, el('span', null, 'Für diesen Werkstoff ist kein Verfahren hinterlegt.')) : el('p.klein', { style: 'padding:14px' }, 'Wird gerechnet …')];
    const gewaehlt = S.P.aufgabe.fertigung?.verfahren || 'frei', E = k.eigen[r.verfahren] ??= {}, raeum = () => { for (const [n, e] of Object.entries(k.eigen)) if (!Object.keys(e).length) delete k.eigen[n]; };
    const [preis, einheit] = euro(r.stueck).split(/\s(?=€)/);
    return [...oben, ...menge,
      el('div.masse.preis', null, el('strong', null, preis, el('em', null, einheit)), el('p', null, `je Stück, ${r.titel}`)),
      el('div.gruppe', null, r.von < r.bis - .005 && zeile('Spanne', el('b', null, `${grob(r.von).slice(0, -2)} bis ${grob(r.bis)}`)), zeile('Auftrag', el('b', null, euro(r.gesamt))), r.weg && zeile('Ausführung', el('b', null, r.weg)), zeile('Lieferzeit', el('b', null, wochen(r.vorlauf)))),
      r.nein.map(t => el('div.hinweis.fehler', null, el('span', null, `So nicht machbar: ${t}`))), r.hinweis.map(t => el('div.hinweis', null, el('span', null, t))),
      this.kalkulation(r),
      teil('Vergleich', 'Gerechnet mit derselben Form. Für ein anderes Verfahren würde Myzel das Teil anders auslegen.'),
      el('div.gruppe', null, d.verfahren.map(q => el('button.zeile.wahl' + (q === r ? '.an' : ''), { 'aria-pressed': String(q === r), onclick: () => { if (q !== r) tipp(); this.wahl = q.verfahren; this.u.bald(); } }, el('span', { style: 'flex:1;min-width:0' }, q.titel, el('small', null, q.nein[0] || wochen(q.vorlauf))), q === r && haken(), el('b' + (q.nein.length ? '.fraglich' : ''), null, euro(q.stueck))))),
      r.verfahren != gewaehlt && !r.nein.length && el('button.textknopf.unter', { onclick: () => this.auslegen(r) }, `Teil auf ${r.titel} auslegen`),
      d.verfahren.filter(q => !q.nein.length).length > 0 && [el('h3', null, 'Preis je Stückzahl'), this.kurve(r), this.satz() && el('p.klein', null, this.satz())],
      klapp('eigene kosten', 'Eigene Preise', Object.keys(E).length > 0 || k.material != null || k.lose > 1, el('div.gruppe', null,
        zeile(mit('Lose', 'In so viele Lose ist die Stückzahl aufgeteilt. Jedes Los wird neu gerüstet.'), feld(k, 'lose', '', { min: 1, max: 1e6, name: 'Lose', tausender: true, neu: true, nach: v => k.lose = Math.round(v) })),
        zeile(mit('Material', `${zahl(d.preis)} €/kg${d.preisart ? `, ${d.preisart}` : ''}.`, 'Für alle Projekte lässt sich der Preis beim Werkstoff ändern.'), feld(k, 'material', '€/kg', { ueber: 0, max: 1e6, leer: zahl(d.preis), name: 'Materialpreis', neu: true })),
        zeile(mit('Stundensatz', `Maschine und Bediener${/fraesen/.test(r.verfahren) ? ', samt Gemeinkosten und Gewinn' : ''}. Gilt wie Werkzeug und Angebot nur für ${r.titel}.`), feld(E, 'stunde', '€/h', { ueber: 0, max: 1e5, leer: 'Richtwert', name: 'Stundensatz', nach: raeum, neu: true })),
        !/fraesen|lpbf|sls|fdm/.test(r.verfahren) && zeile('Werkzeug', feld(E, 'werkzeug', '€', { ueber: 0, max: 1e8, leer: 'Richtwert', name: 'Werkzeugkosten', tausender: true, nach: raeum, neu: true })),
        zeile('Angebot je Stück', feld(E, 'angebot', '€', { ueber: 0, max: 1e8, leer: 'freiwillig', name: 'Angebot je Stück', nach: raeum, neu: true })))),
      this.saetze(r),
      klapp('gemessen', 'Gemessen am Teil', false, el('div.gruppe', null, [['Masse', `${zahl(d.masse, 3)} kg`], ['Oberfläche', `${zahl(d.mass.flaeche, 0)} cm²`], ['Dickste Stelle', `${zahl(d.mass.dick, 1)} mm`], ['Kerne', zahl(d.mass.kerne, 0)], ['Anschlüsse', `${d.mass.stellen} aus ${d.mass.richtungen} ${d.mass.richtungen == 1 ? 'Richtung' : 'Richtungen'}`]].map(([t, x]) => zeile(t, el('b', null, x))))),
      klapp('belege', ['Belege', `${zahl(100 * r.belegt, 0)} % belegt`], false, el('div.gruppe', null, Object.entries(d.quellen).filter(([q]) => r.posten.some(p => p.beleg.includes(q))).map(([, [titel, ort, was]]) => zeile(mit(titel, was), ort && el('a.textknopf.klein', { href: ort, target: '_blank', rel: 'noopener noreferrer', title: ort }, 'Öffnen'))))),
      el('button.knopf.breit', { style: 'margin-top:16px', onclick: this.u.sicher(() => this.blatt()) }, 'Kostenblatt sichern')];
  }
  // Wie auf dem Kalkulationsblatt: Herstellkosten nach Schritt oder nach Kostenart, darunter Gemeinkosten, Gewinn, Preis
  kalkulation(r) {
    const d = this.d, nachArt = this.sicht == 'art' && r.hk != null, hk = nachArt ? d.herkunft.map(h => [h, r.posten.filter(p => p.teile[h] > 0).map(p => ({ ...p, betrag: p.teile[h], zusatz: p.art == p.name ? '' : p.art }))]) : d.schritte.map(a => [a, r.posten.filter(p => p.art == a)]);
    const auf = d.zuschlaege.map(a => [a, r.posten.filter(p => p.art == a)]), summe = P => P.reduce((x, p) => x + p.betrag, 0), max = Math.max(...[...hk, ...auf].map(([, P]) => summe(P)));
    const teile = p => { const T = d.herkunft.filter(h => p.teile[h] >= .005); return T.length > 1 && !nachArt ? T.map(h => `${h} ${euro(p.teile[h])}`).join(', ') : ''; };
    const reihe = ([a, P]) => { const x = summe(P), n = `${r.verfahren} ${this.sicht} ${a}`; if (!P.length || x < .005) return null;
      const D = el('details.art', { open: this.auf.has(n) }, el('summary', null, el('span', null, a), el('b', null, euro(x)), pfeil(), el('i', { style: `--w:${(100 * x / max).toFixed(1)}` })),
        P.filter(p => p.betrag >= .0005).map(p => this.posten(p, n, teile(p), !nachArt)));
      D.ontoggle = () => D.open ? this.auf.add(n) : this.auf.delete(n); return D; };
    const strich = (t, x, end) => el('div.zeile.summe' + (end ? '.ende' : ''), null, el('span', null, t), el('b', null, euro(x)));
    return [teil('Kalkulation', ['Nach Schritt:', 'In der Reihenfolge der Fertigung.'], ['Nach Kostenart:', 'Dieselben Herstellkosten, sortiert nach Maschine, Lohn, Material, Zukauf und Werkzeug. Nennt eine Quelle nur den Betrag je Teil, ist diese Aufteilung geschätzt.']),
      r.hk != null && this.u.wahlfeld([['schritt', 'Nach Schritt'], ['art', 'Nach Kostenart']], this.sicht, k => { this.sicht = k; this.u.bald(); }, 'Kalkulation sortieren'),
      el('div.gruppe', null, hk.map(reihe), r.hk != null && strich('Herstellkosten', r.hk), auf.map(reihe), strich('Preis je Stück', r.stueck, true))];
  }
  // Ein Posten. Aufgeklappt zeigt er Größe für Größe, wie der Betrag entsteht
  posten(p, n, teile, betrag) {
    const k = `${n} ${p.name}`, D = el('details.posten', { open: this.auf.has(k) }, el('summary', null, el('span', null, p.name, el('small', null, p.zusatz ?? p.text), teile && el('small', null, teile)), el('b', null, euro(p.betrag))),
      this.rechnung([...p.weg, betrag && ['Je Stück', euro(p.betrag)], ['Beleg', [...p.beleg].map(q => this.d.quellen[q]?.[0]).filter(Boolean).join(', ')]].filter(Boolean)));
    D.ontoggle = () => D.open ? this.auf.add(k) : this.auf.delete(k); return D;
  }
  rechnung(L) { return el('dl.rechnung', null, L.map(([a, b]) => el('div', null, el('dt', null, a), el('dd', null, b)))); }
  saetze(r) {
    return r.saetze?.length > 0 && this.u.klapp('stundensätze', 'Stundensätze', false, el('div.gruppe', null, r.saetze.map(s => { const n = `satz ${s.titel}`;
      const D = el('details.art', { open: this.auf.has(n) }, el('summary', null, el('span', null, s.titel, s.eigen && el('small', null, 'Gerechnet wird mit deinem Satz.')), el('b', null, `${zahl(s.eigen || s.summe, 2)} €/h`), pfeil()),
        this.rechnung([...s.zeilen.map(([a, b, c]) => [a, [el('small', null, b), `${zahl(c, 2)} €/h`]]), ['Zusammen', `${zahl(s.summe, 2)} €/h`], s.markt.length && ['Am Markt', `${zahl(s.markt[0], 0)} bis ${zahl(s.markt[1], 0)} €/h`]].filter(Boolean)));
      D.ontoggle = () => D.open ? this.auf.add(n) : this.auf.delete(n); return D; })));
  }
  satz() {
    const d = this.d, t = k => d.verfahren.find(r => r.verfahren == k).titel, B = d.bereiche; if (d.verfahren.length < 2) return ''; if (!B.length) return 'Diese Form lässt sich so mit keinem der Verfahren fertigen.'; if (B.length < 2) return '';
    return `Am günstigsten: ${t(B[0].verfahren)}, ` + B.slice(1).map(b => `ab rund ${stueck(b.ab)} ${t(b.verfahren)}`).join(', ') + '.';
  }
  auslegen(r) {
    const a = this.S.P.aufgabe, alt = a.fertigung, setze = f => { a.fertigung = f; this.u.geaendert(true); }; setze({ verfahren: r.verfahren });
    this.u.melde(`Ausgelegt auf ${r.titel}.${this.S.ergebnis ? ' Bitte neu berechnen.' : ''}`, { text: 'Rückgängig', tu: () => setze(alt) });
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
