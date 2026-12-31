// Urheber: Tristan Glas, © 2026
// Verschiebung im Ergebnis: Farbbild, größter Wert und Messpunkte. Die Punkte liegen im Projekt neben der Aufgabe, ein fertiges Ergebnis veraltet davon nicht.
import { Ansicht, zerlege } from './ansicht.js';
import { rund } from './kos.js';
import { el, kreuz, mit, plus, teil, zahl, zeile } from './teile.js';

const mm = x => { const a = Math.abs(x), n = a >= 100 ? 1 : a >= 1 ? 2 : a >= .1 ? 3 : 4; return `${Number(x).toLocaleString('de-DE', { minimumFractionDigits: Math.min(n, 3), maximumFractionDigits: n })} mm`; };
const TEILE = [['betrag', 'Betrag'], ['x', 'X'], ['y', 'Y'], ['z', 'Z']], HOECHSTENS = 20;

export class Messen {
  // u: S, A (Ansicht holen), hol, melde, klapp, wahlfeld, auswahl, schalter, vektor, geaendert, bald, szene, tipp, oeffne (Klappe offen halten)
  constructor(u) { this.u = u; this.leere(); }
  leere() { this.d = this.fehler = this.laedt = null; this.fall = 'alle'; this.teil = 'betrag'; this.verformt = false; this.setzt = false; this.nr = (this.nr || 0) + 1; }
  get S() { return this.u.S; }
  get punkte() { return this.S.P.messpunkte ??= []; }
  get an() { return !!this.S.zeig.weg && !!this.S.ergebnis; }
  async lade() {
    if (this.d || this.laedt || !this.S.ergebnis) return; const nr = this.nr; this.laedt = true; this.fehler = null;
    try {
      const d = await this.u.hol('verschiebung'); if (nr != this.nr) return; const V = zerlege(d.p, Float32Array), I = zerlege(d.i, Uint32Array);
      this.d = { V, I, faelle: d.faelle.map(f => ({ ...f, u: zerlege(f.u, Float32Array) })) }; if (this.d.faelle.length == 1) this.fall = 0;
    } catch (e) { if (nr == this.nr) this.fehler = e.message; }
    if (nr == this.nr) { this.laedt = null; this.male(); this.u.bald(); this.u.szene(); }
  }
  // Der gezeigte Wert an der Ecke n: Betrag oder Anteil, im gewählten Fall oder im größten
  wert(u, n) { return this.teil == 'betrag' ? Math.hypot(u[3 * n], u[3 * n + 1], u[3 * n + 2]) : u[3 * n + 'xyz'.indexOf(this.teil)]; }
  faelle() { return this.fall == 'alle' ? this.d.faelle : [this.d.faelle[this.fall]]; }
  male() {
    const A = this.u.A(), d = this.d; if (!d) return A.setze('verschoben', null); const n = d.V.length / 3, S = new Float32Array(n), F = this.faelle();
    for (let i = 0; i < n; i++) { let b = 0; for (const f of F) { const w = this.wert(f.u, i); if (Math.abs(w) > Math.abs(b)) b = w; } S[i] = b; }
    let hi = 0, lo = 0, ganz = 0; for (let i = 0; i < n; i++) { if (S[i] > S[hi]) hi = i; if (S[i] < S[lo]) lo = i; }
    for (const f of F) for (let i = 0; i < n; i++) ganz = Math.max(ganz, Math.hypot(f.u[3 * i], f.u[3 * i + 1], f.u[3 * i + 2]));
    const oft = Math.abs(S[lo]) > Math.abs(S[hi]) ? lo : hi; Object.assign(this, { S_: S, spitze: { n: oft, w: S[oft] }, von: Math.min(0, S[lo]), bis: Math.max(0, S[hi]) }); if (this.bis - this.von < 1e-12) this.bis = this.von + 1e-12;
    const roh = .06 * A.g / Math.max(ganz, 1e-12), z = 10 ** Math.floor(Math.log10(roh)); this.mal = Math.max(1, [1, 2, 5].reduce((a, b) => b * z <= roh ? b * z : a, z));
    this.P = d.V; if (this.verformt) { const u = F.length == 1 ? F[0].u : this.groesster(F).u, P = this.P = new Float32Array(d.V.length); for (let i = 0; i < P.length; i++) P[i] = d.V[i] + this.mal * u[i]; }
    A.netz('verschoben', { p: this.P, i: d.I, s: S.map(x => x - this.von) }, { farbe: [.78, .81, .85] });
  }
  groesster(F) { const m = f => { let b = 0; for (let i = 0; i < f.u.length; i += 3) b = Math.max(b, f.u[i] ** 2 + f.u[i + 1] ** 2 + f.u[i + 2] ** 2); return b; }; return F.map(f => [m(f), f]).reduce((a, b) => b[0] > a[0] ? b : a)[1]; }
  neu() { this.male(); this.u.bald(); this.u.szene(); }
  // Nächste Stelle der Oberfläche zu X: Ecken e, Gewichte g, Abstand
  stelle(X) {
    const { V, I } = this.d; let a = 0, b = Infinity; for (let i = 0; i < V.length; i += 3) { const r = (V[i] - X[0]) ** 2 + (V[i + 1] - X[1]) ** 2 + (V[i + 2] - X[2]) ** 2; if (r < b) { b = r; a = i / 3; } }
    let gut = { e: [a, a, a], g: [1, 0, 0], ab: Math.sqrt(b) };
    for (let t = 0; t < I.length; t += 3) if (I[t] == a || I[t + 1] == a || I[t + 2] == a) {
      const e = [I[t], I[t + 1], I[t + 2]], p = e.map(i => [V[3 * i], V[3 * i + 1], V[3 * i + 2]]), m = (x, y) => x[0] * y[0] + x[1] * y[1] + x[2] * y[2], w = (x, y) => [x[0] - y[0], x[1] - y[1], x[2] - y[2]];
      const u = w(p[1], p[0]), v = w(p[2], p[0]), q = w(X, p[0]), uu = m(u, u), uv = m(u, v), vv = m(v, v), uq = m(u, q), vq = m(v, q), det = uu * vv - uv * uv; if (det < 1e-18) continue;
      const s = (vv * uq - uv * vq) / det, r = (uu * vq - uv * uq) / det; if (s < 0 || r < 0 || s + r > 1) continue; const ab = Math.hypot(...X.map((x, k) => x - p[0][k] - s * u[k] - r * v[k])); if (ab <= gut.ab) gut = { e, g: [1 - s - r, s, r], ab };
    }
    return gut;
  }
  // Verschiebung [x, y, z] an einer Stelle, im gewählten Fall oder in dem mit dem größten gezeigten Wert
  dort(s) {
    const je = this.faelle().map(f => ({ name: f.name, u: [0, 1, 2].map(k => s.e.reduce((q, i, j) => q + s.g[j] * f.u[3 * i + k], 0)) })), w = q => Math.abs(this.teil == 'betrag' ? Math.hypot(...q.u) : q.u['xyz'.indexOf(this.teil)]);
    return je.reduce((a, b) => w(b) > w(a) ? b : a);
  }
  gemessen() { return this.d ? this.punkte.map(p => { if (p.fuer !== this.d.V) Object.defineProperty(p, 'st', { value: this.stelle(p.ort), configurable: true, writable: true }), Object.defineProperty(p, 'fuer', { value: this.d.V, configurable: true, writable: true }); return { p, s: p.st, ...this.dort(p.st) }; }) : []; }
  // Klick ins Bild, wo(netz) trifft die Oberfläche
  klick(wo) {
    if (!this.an || !this.setzt || !this.d) return false; const t = wo({ V: this.P, I: this.d.I }); if (!t) return true;
    const V = this.d.V, e = [0, 1, 2].map(k => this.d.I[3 * t.t + k]), ort = [0, 1, 2].map(k => rund(e.reduce((s, i, j) => s + t.g[j] * V[3 * i + k], 0), 3));
    this.dazu(ort); return true;
  }
  dazu(ort) {
    if (this.punkte.length >= HOECHSTENS) return this.u.melde(`Mehr als ${HOECHSTENS} Punkte gehen nicht.`); let i = 1; while (this.punkte.some(p => p.name == `P${i}`)) i++;
    this.punkte.push({ name: `P${i}`, ort }); this.u.tipp(); this.u.geaendert(true);
  }
  zeige(an) { this.S.zeig.weg = an; if (an) { this.u.oeffne('verschiebung'); this.S.skala = [0, 1]; this.lade(); } else this.setzt = false; this.u.bald(); this.u.szene(); }
  // Kugeln und Schilder für die 3D-Ansicht
  marken(g) {
    if (!this.an || !this.d) return { kugeln: [], schilder: [] }; const ort = s => [0, 1, 2].map(k => s.e.reduce((q, i, j) => q + s.g[j] * this.P[3 * i + k], 0)), n = this.spitze.n, w = q => this.teil == 'betrag' ? Math.hypot(...q.u) : q.u['xyz'.indexOf(this.teil)];
    const M = this.gemessen().map(q => ({ p: ort(q.s), text: `${q.p.name}  ${mm(w(q))}`, art: 'mess' })), o = [0, 1, 2].map(k => this.P[3 * n + k]);
    return { kugeln: [...M.map(m => Ansicht.kugel(m.p, .008 * g)), Ansicht.kugel(o, .009 * g)], schilder: [...M, { p: o, text: `Max  ${mm(this.spitze.w)}`, art: 'mess' }].map(m => ({ ...m, p: m.p })) };
  }
  seite() {
    const { S, klapp, wahlfeld, auswahl, schalter, vektor } = this.u, n = S.ergebnis.nachweis.at(-1), d = this.d, kurz = mm(d ? this.groesstes() : n.u);
    const k = klapp('verschiebung', ['Verschiebung', kurz], false, ...(d ? this.inhalt(n, { wahlfeld, auswahl, schalter, vektor }) : [el('p.klein', null, this.fehler || 'Wird gerechnet …')]));
    k.querySelector('summary').addEventListener('click', () => { if (!k.open && !this.S.zeig.weg) this.zeige(true); }); return k;
  }
  groesstes() { let b = 0; for (const f of this.d.faelle) for (let i = 0; i < f.u.length; i += 3) b = Math.max(b, f.u[i] ** 2 + f.u[i + 1] ** 2 + f.u[i + 2] ** 2); return Math.sqrt(b); }
  inhalt(n, { wahlfeld, auswahl, schalter, vektor }) {
    const L = this.d.faelle, M = this.gemessen(), weit = .01 * this.u.A().g;
    return [el('div.gruppe', null, L.length > 1 && zeile('Lastfall', auswahl([['alle', 'Größter Wert aus allen'], ...L.map((f, i) => [i, f.name || `Lastfall ${i + 1}`])], this.fall, v => { this.fall = v; this.neu(); }, 'Lastfall')),
        zeile(mit(this.teil == 'betrag' ? 'Größte im Teil' : `Größte in ${this.teil.toUpperCase()}`, 'Gegenüber den Lagern, im Koordinatensystem des Bauraums. Gerechnet ohne die Nachgiebigkeit der Teile, an denen die Lager sitzen.'), el('b', null, mm(this.spitze.w))),
        zeile(mit('Am Lastpunkt', 'Der Punkt, an dem die Kraft angreift. Er kann neben dem Teil liegen.'), el('b', null, mm(Math.max(...this.faelle().map(f => this.teil == 'betrag' ? Math.hypot(...f.am_punkt) : Math.abs(f.am_punkt['xyz'.indexOf(this.teil)])))))),
        el('label.zeile', null, el('span', { style: 'flex:1' }, 'Verformt zeigen', this.verformt && el('small', null, `${zahl(this.mal, 2)}-fach überhöht`)), schalter(this.verformt, v => { this.verformt = v; this.neu(); }, 'Verformt zeigen'))),
      wahlfeld(TEILE, this.teil, k => { this.teil = k; this.u.S.skala = [0, 1]; this.neu(); }, 'Richtung'),
      teil('Messpunkte', 'Anklicken setzt einen Punkt auf die Oberfläche. Über die Koordinaten triffst du eine Stelle genau. Nach einer neuen Rechnung zählt die nächste Stelle auf dem neuen Teil.'),
      el('div.gruppe', null, M.map(({ p, s, u, name }) => el('div.messpunkt', null, el('div.zeile', null, el('span', { style: 'flex:1;min-width:0' }, p.name, el('small', null, ['X', 'Y', 'Z'].map((a, k) => `${a} ${mm(u[k]).slice(0, -3)}`).join('   '), this.fall == 'alle' && L.length > 1 && name ? `   ${name}` : '')), el('b', null, mm(Math.hypot(...u))), el('button.zu', { type: 'button', title: 'Punkt löschen', 'aria-label': `${p.name} löschen`, onclick: () => { this.punkte.splice(this.punkte.indexOf(p), 1); this.u.tipp(); this.u.geaendert(true); } }, kreuz())),
          vektor(p.ort, ['X', 'Y', 'Z'], { name: `${p.name} Ort`, neu: true, nach: () => { delete p.fuer; p.ort = [...p.ort]; } }), s.ab > weit && el('p.klein', null, `Liegt ${zahl(s.ab, 1)} mm neben dem Teil. Gemessen ist die nächste Stelle.`))),
        el('button.zeile.wahl.tat' + (this.setzt ? '.an' : ''), { 'aria-pressed': String(this.setzt), onclick: () => { this.setzt = !this.setzt; this.u.bald(); } }, el('span', null, this.setzt ? 'Jetzt im Bild anklicken, hier beenden' : 'Punkt im Bild setzen'), plus()))];
  }
}
