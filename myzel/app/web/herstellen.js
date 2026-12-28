// Urheber: Tristan Glas, © 2026
// Herstellung: Gussform, Fräsprogramm und Druckdaten zum fertigen Teil. Gerechnet wird in herstellen.py, die Vorgaben liegen im Projekt neben der Aufgabe.
import { kantig, zerlege } from './ansicht.js';
import { el, herunter, kopf, mit, teil, zahl, zeile } from './teile.js';

const NAME = { form: 'Form', fraesen: 'Fräsen', drucken: 'Drucken' };
const TEILE = { bauteil: 'Das Teil', unten: 'Unterteil der Form', oben: 'Oberteil der Form', modell_unten: 'Modellplatte unten', modell_oben: 'Modellplatte oben', modell: 'Wachstraube', kern: 'Kerne' };
const WACHS = { unten: 'Wachswerkzeug unten', oben: 'Wachswerkzeug oben' };
const STEUERUNG = [['iso', 'Fanuc, Haas, LinuxCNC'], ['siemens', 'Siemens Sinumerik'], ['heidenhain', 'Heidenhain Klartext'], ['grbl', 'GRBL, Estlcam']];
const FILAMENT = [['pla', 'PLA'], ['petg', 'PETG'], ['asa', 'ASA'], ['abs', 'ABS'], ['pc', 'PC'], ['pa', 'PA (Nylon)'], ['pp', 'PP']];
const BETT = [['180', '180 x 180 mm', [180, 180, 180]], ['220', '220 x 220 mm', [220, 220, 250]], ['250', '250 x 210 mm', [250, 210, 210]], ['256', '256 x 256 mm', [256, 256, 256]], ['300', '300 x 300 mm', [300, 300, 300]], ['350', '350 x 350 mm', [350, 350, 350]], ['420', '420 x 420 mm', [420, 420, 480]]];
const farbe = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255);
const zeit = m => m >= 60 ? `${Math.floor(m / 60)} h ${String(Math.floor(m % 60)).padStart(2, '0')} min` : `${zahl(Math.max(m, .1), m < 10 ? 1 : 0)} min`;

export class Herstellen {
  // u: S, A (Ansicht holen), hol, melde, feld, klapp, wahlfeld, auswahl, schalter, geaendert, bald, szene, tipp, sicher, sichern, speichern, verweis, zeichen, schritte
  constructor(u) { this.u = u; this.leere(); }
  leere() { this.d = this.art = this.fehler = this.bild = null; this.nr = (this.nr || 0) + 1; this.weg = new Set(); this.auseinander = .8; this.ansicht = null; this.spannung = 0; this.gang = null; this.schicht = 1; this.gezeigt = null; this.gross = null; clearTimeout(this.uhr); this.uhr = 0; }
  get S() { return this.u.S; }
  get wahl() { const h = this.S.P.herstellung ??= {}; return h[this.art] ??= {}; }
  get fertig() { return this.d?.fertig[this.art]; }
  get laeuft() { return this.d?.auftrag?.laeuft; }
  stand() { return !this.S.ergebnis ? 'offen' : this.laeuft ? 'rechnet …' : this.d ? Object.keys(this.d.fertig).map(k => NAME[k]).join(', ') || 'bereit' : 'bereit'; }

  async frisch() {
    if (!this.S.ergebnis) return this.d && this.leere(); const nr = this.nr;
    try { const d = await this.u.hol('herstellung'); if (nr != this.nr || !this.S.P) return; const lief = this.laeuft; this.d = d; this.fehler = d.auftrag?.fehler || null; this.art ??= d.auftrag?.laeuft ? d.auftrag.art : Object.entries(d.fertig).sort((a, b) => b[1].stand - a[1].stand)[0]?.[0] || d.angebot.vor; if (lief && !this.laeuft && !this.fehler) this.u.tipp(); }
    catch (e) { if (nr != this.nr) return; this.fehler = e.message; }
    clearTimeout(this.uhr); if (this.laeuft) this.uhr = setTimeout(() => this.frisch(), 700);
    this.u.schritte(); if (this.S.schritt == 'herstellung') { this.u.bald(); this.lade(); }
  }
  // Das Bild zum fertigen Auftrag, einmal je Stand
  async lade() {
    const f = this.fertig, k = f && `${this.art} ${f.stand}`; if (k == this.gezeigt) return; this.gezeigt = k; this.bild = null; this.zurueck(); if (!f) return this.male(); const nr = this.nr;
    try { const b = await this.u.hol(`herstellungsbild?art=${this.art}`); if (nr != this.nr || k != this.gezeigt) return; this.bild = b; this.weg = new Set(this.art == 'form' ? ['modell_unten', 'modell_oben'] : []); if (!b.ansichten?.some(a => a[0] == this.ansicht)) this.ansicht = b.ansichten?.[0]?.[0] || null; this.spannung = 0; this.gang = null; this.schicht = 1; this.male(true); if (this.S.schritt == 'herstellung') this.u.bald(); }
    catch (e) { this.gezeigt = null; this.u.melde(e.message); }
  }
  get zeigt() { return this.S.schritt == 'herstellung' && !!this.bild; }

  /* ---------- Bild ---------- */
  male(neu) {
    const A = this.u.A(); for (const k of [...A.teile.keys()]) if (k.startsWith('h_')) A.setze(k, null); const b = this.bild; this.V = []; if (!b) return this.u.szene();
    const netz = (n, d, wie) => { this.V.push(A.netz(n, d, wie).P); };
    if (this.art == 'form') { this.lage = b.teile.filter(t => !t.ansicht || t.ansicht == this.ansicht).map(t => ({ t, ...kantig(zerlege(t.p, Float32Array), zerlege(t.i, Uint32Array)) })); this.stelle(); }
    if (this.art == 'fraesen') { b.spannungen.forEach((s, i) => netz(`h_feld${i}`, s.feld, { farbe: [.74, .77, .81] })); this.bahn(); }
    if (this.art == 'drucken') { { const k = kantig(zerlege(b.teil.p, Float32Array), zerlege(b.teil.i, Uint32Array)); A.setze('h_teil', { P: k.P, Q: k.Q, farbe: [.74, .77, .81], deckt: b.bahn ? .16 : 1 }); this.V.push(k.P); } if (b.bahn) { this.P = zerlege(b.bahn.p, Float32Array); this.K = zerlege(b.bahn.art, Uint8Array); this.lagen(); } }
    // Platz lassen, damit auch die offene Form im Bild bleibt
    if (neu && this.art == 'form') { const a = this.auseinander; this.hinsehen(); this.auseinander = Math.max(a, .8); this.stelle(); this.einpassen(); this.auseinander = a; this.stelle(); } else if (neu) this.einpassen(); this.u.szene();
  }
  einpassen() { const n = this.V.reduce((s, P) => s + P.length, 0), Q = new Float32Array(n); let o = 0; for (const P of this.V) { Q.set(P, o); o += P.length; } if (n) this.u.A().einpassen(Q); this.fremd = n > 0; }
  // Beim Verlassen der Seite steht wieder das Teil in der Mitte
  zurueck() { const A = this.u.A(); if (this.vorher) { A.R = this.vorher; this.vorher = null; } if (this.fremd && A.gebiete) A.einpassen(A.gebiete.V); this.fremd = false; }
  // Form öffnen: erst heben die Hälften in Ziehrichtung ab, dann klappt das Oberteil nach hinten auf, so sieht man beide Gravuren. Das Gussteil bleibt
  stelle() {
    const A = this.u.A(), o = this.bild.oben, y = this.bild.quer, g = this.gross ??= A.g, a = this.auseinander, heb = .26 * g * Math.min(a / .4, 1), w = Math.max(0, a - .4) / .6, schmal = { modell_oben: .55, modell_unten: -.55, schale_oben: 1.1, schale_unten: -1, unten: -.55 }; this.V = [];
    const mal = (P, i, v) => P[i] * v[0] + P[i + 1] * v[1] + P[i + 2] * v[2];
    for (const { t, P, Q: N } of this.lage) {
      if (this.weg.has(t.art)) { A.setze(`h_${t.art}`, null); continue; } const p = new Float32Array(P.length); let n = N;
      if (t.art == 'oben' && y) {
        let r = -1e9, u = 1e9; for (let i = 0; i < P.length; i += 3) { r = Math.max(r, mal(P, i, y)); u = Math.min(u, mal(P, i, o)); } const c = Math.cos(1.95 * w), s = Math.sin(1.95 * w), hoch = heb * (1 - .75 * w); if (w) n = new Float32Array(N.length);
        const dreh = (Q, Z, r, u, h) => { for (let i = 0; i < Q.length; i += 3) { const b = mal(Q, i, y) - r, z = mal(Q, i, o) - u, db = b * c + z * s - b, dz = z * c - b * s - z + h; for (let k = 0; k < 3; k++) Z[i + k] = Q[i + k] + db * y[k] + dz * o[k]; } }; dreh(P, p, r, u, hoch); if (w) dreh(N, n, 0, 0, 0);
      } else { const s = heb * (t.art == 'oben' ? 1 : schmal[t.art] || 0) * (/schale|modell_/.test(t.art) ? Math.max(1, a / .4) : 1); for (let i = 0; i < P.length; i++) p[i] = P[i] + s * o[i % 3]; }
      this.V.push(p); A.setze(`h_${t.art}`, { P: p, Q: n, farbe: farbe(t.farbe), deckt: /^(schale_)?(unten|oben)$/.test(t.art) && a < .1 ? .3 : 1 });
    }
  }
  // Blick schräg von vorn oben auf die Form, gleich wie sie im Bauraum liegt
  hinsehen() {
    const A = this.u.A(), { oben: z, quer: y } = this.bild; if (!y) return; this.vorher ??= [...A.R]; const x = [y[1] * z[2] - y[2] * z[1], y[2] * z[0] - y[0] * z[2], y[0] * z[1] - y[1] * z[0]], c = Math.cos(.68), s = Math.sin(.68), e = Math.cos(.38), f = Math.sin(.38);
    const vor = [0, 1, 2].map(i => -y[i] * e - x[i] * f), rechts = [0, 1, 2].map(i => x[i] * e - y[i] * f), d = [0, 1, 2].map(i => vor[i] * c + z[i] * s), hoch = [0, 1, 2].map(i => z[i] * c - vor[i] * s); A.halt(); A.R = [0, 1, 2].flatMap(i => [rechts[i], hoch[i], d[i]]);
  }
  bahn() {
    const A = this.u.A(), s = this.bild.spannungen[this.spannung]; this.bild.spannungen.forEach((_, i) => A.zeige(`h_feld${i}`, true)); if (!s || this.gang == null) return A.setze('h_bahn', null);
    const P = zerlege(s.bahn.p, Float32Array), [a, b] = [s.bahn.von[this.gang], s.bahn.von[this.gang + 1]], L = P.subarray(3 * a, 3 * b); A.setze('h_bahn', { P: L, Q: L, farbe: [.10, .42, .92], deckt: .8, linien: true });
  }
  lagen() {
    const A = this.u.A(), v = this.bild.bahn.von, n = v.length - 1, bis = Math.max(1, Math.round(this.schicht * n)), a = Math.max(0, bis - 12), F = [[.85, .33, .10], [.12, .36, .68], [.55, .58, .62]];
    for (const [k, von, wo] of [['h_lage', bis - 1, 1], ['h_unter', a, .16]]) for (let q = 0; q < 3; q++) { const L = []; for (let i = v[von] / 2; i < v[bis] / 2; i++) if (this.K[i] == q) for (let j = 6 * i; j < 6 * i + 6; j++) L.push(this.P[j]); const P = new Float32Array(L); A.setze(`${k}${q}`, P.length ? { P, Q: P, farbe: F[q], deckt: wo * .98, linien: true } : null); }
  }

  /* ---------- Seite ---------- */
  seite() {
    const { S, wahlfeld, tipp } = this.u; if (!S.ergebnis) return [kopf('Herstellung'), el('p', null, 'Erst berechnen, dann herstellen.')];
    const oben = [kopf('Herstellung', 'Form, Fräsprogramme und Druckdaten zum fertigen Teil.', 'Alles ist nur am Rechner geprüft. Vor dem ersten Lauf auf der Maschine trocken einfahren.'), S.ergebnis.veraltet && el('div.hinweis.fehler', null, el('span', null, 'Eingaben geändert, das hier gilt noch für das alte Teil.'))];
    if (!this.d) { return [...oben, el('p.klein', { style: 'padding:14px' }, this.fehler || 'Wird geladen …')]; }
    const arten = ['form', 'fraesen', 'drucken'].filter(k => this.d.angebot[k].length), f = this.fertig, hier = this.d.auftrag?.art == this.art, laeuft = this.laeuft && hier;
    if (!arten.includes(this.art)) this.art = this.d.angebot.vor;
    const passt = f && JSON.stringify(this.kern(f.wahl)) == JSON.stringify(this.kern(this.bestellt()));
    return [...oben, wahlfeld(arten.map(k => [k, NAME[k]]), this.art, k => { this.art = k; this.u.bald(); this.lade(); }, 'Herstellen'), ...this[`${this.art}Wahl`](),
      hier && this.fehler && el('div.hinweis.fehler', null, el('span', null, this.fehler)),
      laeuft ? el('div.gruppe', null, el('div.zeile', { 'aria-live': 'polite' }, el('span', { style: 'flex:1;min-width:0' }, this.d.auftrag.text, el('small', null, `seit ${zeit(this.d.auftrag.sekunden / 60)}`)), el('button.textknopf', { onclick: this.u.sicher(async () => { await this.u.hol('herstellstopp', {}); this.frisch(); }) }, 'Abbrechen')))
        : el('button.knopf.breit' + (f && passt ? '' : '.blau'), { style: 'margin-top:14px', disabled: !!this.laeuft || !!this.d.besetzt, onclick: this.u.sicher(() => this.los()) }, this.laeuft ? `${NAME[this.d.auftrag.art]} läuft noch` : { form: 'Form erzeugen', fraesen: 'Fräsprogramm erzeugen', drucken: 'Druckdaten erzeugen' }[this.art]),
      f && !laeuft && [!passt && el('p.klein', { style: 'padding:8px 14px 0' }, 'Das Ergebnis unten gehört zu den vorigen Einstellungen.'), this[`${this.art}Bild`](f), this.dateien(f), this.punkte(f)]];
  }
  kern(w) { const { ausgabe, ...r } = w || {}; return Object.fromEntries(Object.entries(r).filter(([, v]) => v != null && v !== '').sort()); }
  // Vorgaben samt dem, was die Oberfläche vorbelegt. Formteile brauchen die Form, aus der sie kommen
  bestellt() {
    const w = { ...this.wahl }; if (this.art != 'form') { w.teil = this.teil(); if (w.teil != 'bauteil') w.form = { ...(this.S.P.herstellung.form || {}) }; } if (this.art == 'drucken') { w.bett = (BETT.find(b => b[0] == w.platte) || BETT[2])[2]; w.weg = this.druckweg(); } return w;
  }
  teil() { const L = this.d.angebot[this.art]; return L.includes(this.wahl.teil) ? this.wahl.teil : L[0]; }
  druckweg() { return this.wahl.weg || (this.teil() == 'bauteil' && ['lpbf', 'sls'].includes(this.d.verfahren) ? this.d.verfahren : ['kern', 'unten', 'oben'].includes(this.teil()) ? 'sand' : 'fdm'); }
  async los() { await this.u.speichern(); await this.u.hol('herstellen', { art: this.art, wahl: this.bestellt() }); await this.frisch(); }
  neu() { this.u.geaendert(true); }
  teilwahl() { const L = this.d.angebot[this.art]; return L.length > 1 && zeile('Was', this.u.auswahl(L.map(k => [k, this.d.verfahren == 'feinguss' && WACHS[k] || TEILE[k]]), this.teil(), k => { this.wahl.teil = k; delete this.wahl.weg; this.neu(); }, 'Was hergestellt wird')); }
  formWahl() {
    const w = this.wahl, { feld, schalter } = this.u, d = this.d.fertig.form;
    return [el('div.gruppe', null, zeile(mit('Schwindmaß', 'Um so viel wird die Form größer als das Teil. Leer gilt der Richtwert zum Werkstoff.'), feld(w, 'schwindmass', '%', { neu: true, min: 0, max: 5, leer: d && w.schwindmass == null ? zahl(d.schwindmass, 2) : 'Richtwert', name: 'Schwindmaß' })),
      zeile(mit('Zugabe an Bohrungen', 'Material zum Fertigbearbeiten der Lager. Leer nach ISO 8062.'), feld(w, 'zugabe', 'mm', { neu: true, min: 0, max: 20, leer: d && w.zugabe == null ? zahl(d.zugabe, 1) : 'Richtwert', name: 'Bearbeitungszugabe' })),
      this.d.verfahren == 'feinguss' && [zeile(mit('Wachsschwindung', 'Das Wachswerkzeug wird um diesen Wert größer. Er steht im Datenblatt des Wachses.'), feld(w, 'wachs', '%', { neu: true, min: 0, max: 5, leer: 'eintragen', name: 'Wachsschwindung' })),
        zeile(mit('Keramikschale', 'Dicke der Schale, üblich 5 bis 15 mm.'), feld(w, 'schale', 'mm', { neu: true, min: 3, max: 25, leer: '8', name: 'Dicke der Keramikschale' }))],
      el('label.zeile', null, el('span', { style: 'flex:1' }, 'Andersherum einformen'), schalter(!!w.wenden, v => { v ? w.wenden = true : delete w.wenden; this.neu(); }, 'Andersherum einformen')))];
  }
  fraesenWahl() {
    const w = this.wahl, { auswahl, feld, schalter, klapp } = this.u, t = this.teil(), eigen = ['drehzahl', 'vorschub', 'fraeser', 'kugel'].some(k => w[k] != null);
    return [el('div.gruppe', null, this.teilwahl(), t != 'bauteil' && zeile('Werkstoff', auswahl([['stahl', 'Warmarbeitsstahl'], ['alu', 'Aluminium'], ['kunststoff', 'Modellkunststoff']], w.stoff || (t.startsWith('modell') ? 'kunststoff' : this.d.verfahren == 'feinguss' ? 'alu' : 'stahl'), k => { w.stoff = k; this.neu(); }, 'Werkstoff der Form')),
      zeile('Steuerung', auswahl(STEUERUNG, w.ausgabe || 'iso', k => { w.ausgabe = k; this.neu(); }, 'Steuerung')),
      zeile(mit('Oberfläche', 'Rillentiefe beim Schlichten: grob 35 µm, normal 20 µm, fein 6 µm. Feiner dauert länger.'), auswahl([['grob', 'Grob'], ['normal', 'Normal'], ['fein', 'Fein']], w.guete || 'normal', k => { w.guete = k; this.neu(); }, 'Oberfläche')),
      t == 'bauteil' && el('label.zeile', null, el('span', { style: 'flex:1' }, mit('Drehachse', 'Das Rohteil ist an beiden Enden gespannt und dreht um die X-Achse. So kommt der Fräser auch von der Seite an Hinterschnitte und Querbohrungen.')), schalter(w.rundum ?? this.d.verfahren == 'fraesen5', v => { w.rundum = v; this.neu(); }, 'Drehachse'))),
      klapp('maschine', 'Maschine', eigen, el('div.gruppe', null, zeile('Höchste Drehzahl', feld(w, 'drehzahl', '1/min', { neu: true, min: 100, max: 60000, leer: '12.000', name: 'Drehzahl', tausender: true })), zeile('Höchster Vorschub', feld(w, 'vorschub', 'mm/min', { neu: true, min: 50, max: 40000, leer: '5.000', name: 'Vorschub', tausender: true })),
        zeile('Schruppfräser', feld(w, 'fraeser', 'mm', { neu: true, min: 3, max: 25, leer: 'passend', name: 'Schruppfräser' })), zeile('Kugelfräser', feld(w, 'kugel', 'mm', { neu: true, min: 3, max: 20, leer: 'passend', name: 'Kugelfräser' }))))];
  }
  druckenWahl() {
    const w = this.wahl, { auswahl, feld, schalter, klapp } = this.u, weg = this.druckweg(), teil = this.teil(), eigen = ['schicht', 'duese', 'waende', 'rueckzug'].some(k => w[k] != null);
    return [el('div.gruppe', null, this.teilwahl(), zeile('Drucker', auswahl([['fdm', 'Filament'], ['sls', 'Kunststoffpulver'], ['lpbf', 'Metallpulver'], ['sand', 'Formsand']].filter(([k]) => k == 'sand' ? this.d.verfahren == 'sandguss' && teil != 'bauteil' : k == 'fdm' || teil == 'bauteil' || teil == 'modell'), weg, k => { w.weg = k; this.neu(); }, 'Drucker')),
      weg == 'fdm' && [zeile('Filament', auswahl(FILAMENT, w.filament || 'petg', k => { w.filament = k; this.neu(); }, 'Filament')), zeile('Druckbett', auswahl(BETT.map(b => b.slice(0, 2)), w.platte || '250', k => { w.platte = k; this.neu(); }, 'Druckbett')),
        zeile(mit('Füllung', 'Die Auslegung rechnet mit vollem Material. Weniger Füllung nur für Muster und Gießmodelle.'), feld(w, 'fuellung', '%', { neu: true, min: 5, max: 100, leer: this.teil() == 'bauteil' ? '100' : '20', name: 'Füllung' })),
        el('label.zeile', null, el('span', { style: 'flex:1' }, 'Stützen'), schalter(w.stuetzen !== false, v => { v ? delete w.stuetzen : w.stuetzen = false; this.neu(); }, 'Stützen'))]),
      klapp('druckfein', 'Feinheiten', eigen, el('div.gruppe', null, zeile('Schichthöhe', feld(w, 'schicht', 'mm', { neu: true, min: .02, max: .6, leer: { fdm: '0,2', sls: '0,1', lpbf: '0,06', sand: '0,28' }[weg], name: 'Schichthöhe' })),
        weg == 'fdm' && [zeile('Düse', feld(w, 'duese', 'mm', { neu: true, min: .2, max: 1.2, leer: '0,4', name: 'Düse' })), zeile('Wände', feld(w, 'waende', '', { neu: true, min: 1, max: 20, leer: '3', name: 'Wände' })), zeile(mit('Rückzug', 'So weit zieht der Drucker das Filament vor einer Leerfahrt zurück. Mit Bowdenschlauch 4 bis 6 mm.'), feld(w, 'rueckzug', 'mm', { neu: true, min: 0, max: 10, leer: '0,8', name: 'Rückzug' }))]))];
  }
  formBild(f) {
    const { schalter } = this.u, r = el('input', { type: 'range', min: 0, max: 100, value: 100 * this.auseinander, 'aria-label': 'Form öffnen', oninput: e => { this.auseinander = e.target.value / 100; this.stelle(); }, onchange: () => this.u.szene() });
    const A = f.ansichten || [];
    return [teil('Ansicht'), A.length > 1 && this.u.wahlfeld(A, this.ansicht, k => { this.u.tipp(); this.ansicht = k; this.male(true); this.u.bald(); }, 'Ansicht'),
      el('div.gruppe', null, zeile('Form öffnen', r), f.teile.filter(t => t.farbe && (!t.ansicht || t.ansicht == this.ansicht)).map(t => el('label.zeile', null, el('i.punktfarbe', { style: `background:${t.farbe}` }), el('span', { style: 'flex:1' }, t.name), el('b', null, `${zahl(t.volumen / 1000, 0)} cm³`), schalter(!this.weg.has(t.art), v => { v ? this.weg.delete(t.art) : this.weg.add(t.art); this.stelle(); this.u.szene(); }, t.name))))];
  }
  fraesenBild(f) {
    const s = f.spannungen[this.spannung] || f.spannungen[0], i = f.spannungen.indexOf(s);
    return [f.spannungen.length > 1 ? this.u.wahlfeld(f.spannungen.map((q, k) => [k, q.name.replace(/^\d+ /, '').replace('Drehachse ', '')]), i, k => { this.spannung = k; this.gang = null; this.bahn(); this.u.bald(); this.u.szene(); }, 'Aufspannung') : teil('Arbeitsgänge'),
      el('div.gruppe', null, s.gaenge.map((g, k) => el('button.zeile.wahl' + (this.gang == k ? '.an' : ''), { 'aria-pressed': String(this.gang == k), title: 'Weg im Bild zeigen', onclick: () => { this.u.tipp(); this.gang = this.gang == k ? null : k; this.bahn(); this.u.bald(); this.u.szene(); } }, el('span', { style: 'flex:1;min-width:0' }, g.name, el('small', null, `T${g.werkzeug} ${{ schaft: 'Schaftfräser', kugel: 'Kugelfräser', bohrer: 'Bohrer' }[g.art]} ⌀ ${zahl(g.D)}, ${zahl(g.n, 0)} 1/min, ${zahl(g.F, 0)} mm/min`)), el('b', null, zeit(g.zeit)))))];
  }
  druckenBild(f) {
    const b = this.bild?.bahn; if (!b) return null; const n = b.hoehe.length, t = el('b', null), sag = () => t.textContent = `${zahl(b.hoehe[Math.max(1, Math.round(this.schicht * n)) - 1], 1)} mm`; sag();
    return [teil('Schichten'), el('div.gruppe', null, zeile('Höhe', el('input', { type: 'range', min: 1, max: n, value: Math.round(this.schicht * n), 'aria-label': 'Schicht', oninput: e => { this.schicht = e.target.value / n; sag(); this.lagen(); } }), t))];
  }
  dateien(f) {
    const a = this.wahl.ausgabe || 'iso', T = { 'form_stl.zip': 'Form als STL sichern', 'unten.step': 'Unterteil als STEP', 'oben.step': 'Oberteil als STEP', 'druck.gcode': 'G-Code sichern', 'druck.3mf': '3MF sichern', 'druck.cli': 'Schichtdaten (CLI) sichern', [`fraesen_${a}.zip`]: 'Fräsprogramm sichern' };
    const L = Object.keys(T).map(n => f.dateien.find(d => d.name == n)).filter(Boolean), nimm = (d, kl, ...x) => { const n = `herstellung/${this.art}/${d.name}`; return el(kl, { href: this.u.verweis(encodeURIComponent(n)), download: '', onclick: e => { if (this.S.start.eigen) { e.preventDefault(); this.u.sichern(n); } } }, ...x); };
    if (!L.length) return null; const erst = L.find(d => /gcode|fraesen|cli|zip/.test(d.name)) || L[0], rest = L.filter(d => d !== erst);
    return [nimm(erst, 'a.knopf.blau.breit.haupt', T[erst.name]), rest.length > 0 && el('div.gruppe', { style: 'margin-top:10px' }, rest.map(d => nimm(d, 'a.zeile.wahl', el('span', { style: 'flex:1' }, T[d.name]), herunter())))];
  }
  punkte(f) {
    const offen = f.punkte.filter(p => p.gut === false).length; return this.u.klapp(`geprüft ${this.art}`, ['Geprüft', offen ? `${offen} offen` : 'in Ordnung'], true, el('div.gruppe', null, f.punkte.map(p => el('div.zeile', null, this.u.zeichen(p.gut === false ? 'offen' : p.gut ? 'gut' : 'ohne'), el('span', { style: 'flex:1;min-width:0' }, p.gut === false ? [p.titel, el('small', null, p.text)] : mit(p.titel, p.text)), el('b', null, p.wert)))));
  }
}
