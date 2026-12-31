// Urheber: Tristan Glas, © 2026
// Werkstoffdatenbank: links alle Werkstoffe nach Gruppen, rechts das Datenblatt oder die Eingabe.
// Ein Projekt behält die Zahlen, mit denen es angelegt wurde. Erst „Für dieses Projekt nehmen“ schreibt sie um.
import { el, glatt, haken, kreuz, lies, lupe, merkeFeld, mit, pfeil, plus, teil, zahl, zeile, zurueck } from './teile.js';

const RECHNET = ['name', 'gruppe', 'E', 'nu', 'rho', 'Rp', 'Rm', 'A', 'sigma_w', 'verfahren'];      // das übernimmt ein Projekt, dieselbe Liste wie in werkstoffe.py
const ANGEPASST = ' (angepasst)', nah = (a, b) => a == b || (typeof a == 'number' && typeof b == 'number' && Math.abs(a - b) <= 1e-9 * Math.max(Math.abs(a), Math.abs(b)));
const grund = w => (w.name || '').replace(ANGEPASST, '');
export const eintrag = (w, V) => V.find(v => v.name == grund(w));
const stufe = (v, dicke) => v.stufen ? v.stufen.find(s => s.bis == dicke) || v.stufen[0] : null;
const gleich = (w, v, dicke) => { const s = { ...v, ...stufe(v, dicke) }; return ['E', 'nu', 'rho', 'Rp', 'Rm', 'gruppe', 'sigma_w'].every(k => nah(w[k], s[k])) && (w.A == null || nah(w.A, s.A)); };
// Wie steht der Werkstoff eines Projekts zur Datenbank? null: unbekannt, sonst der Eintrag und ob die Zahlen dieselben sind
export function abweichung(w, V) { const v = eintrag(w, V); return v ? { v, gleich: gleich(w, v, w.dicke) } : null; }
export function uebernimm(w, v, dicke) {
  const s = stufe(v, dicke), q = { ...v, ...s }; for (const k of RECHNET) if (q[k] != null) w[k] = q[k]; else delete w[k];
  if (s) w.dicke = s.bis; else delete w.dicke;
  rechneZul(w);
}
// Die zulässige Spannung folgt aus Streckgrenze und Sicherheit. Ohne Streckgrenze bleibt stehen, was eingetragen ist
export function rechneZul(w) { if (w.Rp && w.sicherheit) w.sigma_zul = +(w.Rp / w.sicherheit).toFixed(1); }
// Nach einer Eingabe von Hand: weicht der Werkstoff vom Eintrag ab, sagt das sein Name
export function benenne(w, V) { const a = abweichung(w, V); w.name = a ? a.v.name + (a.gleich ? '' : ANGEPASST) : grund(w) || 'Eigener Werkstoff'; }

const geld = x => x < 100 ? Number(x).toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : zahl(x, 0);
const norm = t => t.toLowerCase().replace(/[\s\-.,_+()/]/g, ''), wirt = u => { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return u; } };
const FELDER = [['E', 'E-Modul', 'MPa'], ['nu', 'Querkontraktion', ''], ['rho', 'Dichte', 'g/cm³']], FEST = [['Rp', 'Streckgrenze', 'MPa'], ['Rm', 'Zugfestigkeit', 'MPa'], ['A', 'Bruchdehnung', '%']];

export class Stoffe {
  // u: S, hol, melde, dialog, tipp, sicher, verweis (Adresse zum Herunterladen), nimm (ins Projekt übernehmen), nach (Datenbank hat sich geändert)
  constructor(u) {
    this.u = u; this.offen = new Set(); this.such = ''; this.wahl = this.dicke = this.entwurf = null; this.zu = true;
    this.liste = el('div.rollen'); this.kopf = el('div.kopf'); this.rolle = el('div.rollen.blattinhalt'); this.fuss = el('div.fuss');
    this.datei = el('input', { type: 'file', accept: '.json', hidden: true, onchange: e => { const f = e.target.files[0]; e.target.value = ''; if (f) this.hole(f); } });
    this.suche = el('input', { type: 'text', placeholder: 'Name, Nummer, Verfahren', 'aria-label': 'Werkstoff suchen', spellcheck: false, autocomplete: 'off', oninput: () => { this.such = this.suche.value; this.malListe(); this.liste.scrollTop = 0; } });
    this.ausgabe = el('button.textknopf', { onclick: u.sicher(() => this.gibWeiter()) }, 'Exportieren');
    this.links = el('section.stoffliste', null, el('div.kopf', null, el('h2', null, 'Werkstoffe'), el('button.klein-rund', { 'aria-label': 'Neuer Werkstoff', title: 'Neuer Werkstoff', onclick: () => this.neu() }, plus()), el('button.klein-rund.nurschmal', { 'aria-label': 'Schließen', onclick: () => this.schliesse() }, kreuz())),
      el('label.suche', null, lupe(), this.suche), this.liste, el('div.fuss.zwei', null, el('button.textknopf', { onclick: () => u.S.start.eigen ? this.hole() : this.datei.click() }, 'Importieren'), this.ausgabe, this.datei));
    this.blatt = el('section.stoffblatt', null, this.kopf, this.rolle, this.fuss);
    this.k = el('dialog', { id: 'stoffe', 'aria-label': 'Werkstoffe' }, this.links, this.blatt); document.body.append(this.k);
    this.k.addEventListener('cancel', e => { e.preventDefault(); this.schliesse(); });
    this.k.addEventListener('pointerdown', e => { if (e.target == this.k) this.daneben = true; }); this.k.addEventListener('click', e => { if (e.target == this.k && this.daneben) this.schliesse(); this.daneben = false; });
    this.k.addEventListener('keydown', e => this.taste(e));
  }
  get V() { return this.u.S.start.werkstoffe; }
  get projekt() { return this.u.S.P?.aufgabe.werkstoff; }
  titel(g) { return this.u.S.start.gruppen[g] || g; }

  /* ---------- Auf und zu ---------- */
  zeige({ entwurf, name } = {}) {
    const w = this.projekt, v = name ? this.V.find(q => q.name == name) : w && eintrag(w, this.V);
    if (entwurf) this.entwurf = this.blanko(entwurf);
    if (!this.entwurf || name) { const da = v || this.V.find(q => q.name == this.wahl); this.wahl = da?.name ?? null; this.dicke = v && w && eintrag(w, this.V) === v ? w.dicke : null; if (da) this.offen.add(da.gruppe); }
    this.such = this.suche.value = ''; this.k.classList.toggle('zeigt', !!this.entwurf); this.malListe(); this.malBlatt();
    this.zu = false; if (!this.k.open) this.k.showModal(); this.k.classList.remove('geht');
    if (matchMedia('(hover:hover)').matches && !this.entwurf) this.suche.focus(); this.hin(true);
  }
  schliesse() { if (this.zu) return; this.zu = true; this.k.classList.add('geht'); setTimeout(() => { if (this.zu) this.k.close(); }, matchMedia('(prefers-reduced-motion:reduce)').matches ? 0 : 190); }
  hin(mitte) { this.liste.querySelector('.stoff.an')?.scrollIntoView({ block: mitte ? 'center' : 'nearest' }); }
  taste(e) {
    if (e.key == 'Enter' && e.target == this.suche) { const b = this.liste.querySelector('.stoff'); if (b && this.such.trim()) { e.preventDefault(); this.waehle(b.dataset.n); } return; }
    if (e.key != 'ArrowDown' && e.key != 'ArrowUp' || !this.links.contains(e.target)) return;
    const Z = [...this.liste.querySelectorAll('button')], i = Z.indexOf(e.target), n = Z[i + (e.key == 'ArrowDown' ? 1 : -1)]; e.preventDefault();
    if (i <= 0 && e.key == 'ArrowUp') this.suche.focus(); else n?.focus();
  }

  /* ---------- Liste ---------- */
  gruppen() {
    const G = Object.keys(this.u.S.start.gruppen).map(g => [g, this.titel(g), this.V.filter(v => v.gruppe == g)]), E = this.V.filter(v => v.herkunft != 'mitgeliefert');
    return [['eigen', 'Eigene und geänderte', E], ...G].filter(g => g[2].length);
  }
  passt(v) {
    v.heu ??= [v.name, v.nummer || '', v.art || '', this.titel(v.gruppe), ...(v.verfahren || []).map(k => this.u.S.start.verfahren.find(q => q.key == k)?.titel || '')].map(norm).join(' ');
    return this.such.trim().split(/\s+/).map(norm).every(t => v.heu.includes(t));
  }
  rang(v) { const q = norm(this.such), n = norm(v.name); return n == q ? 0 : n.startsWith(q) ? 1 : norm(v.nummer || '').startsWith(q) ? 2 : n.includes(q) ? 3 : 4; }      // was genau so heißt, steht oben
  malListe() {
    const wo = document.activeElement?.dataset?.g, reihe = v => el('button.zeile.wahl.stoff' + (v.name == this.wahl && !this.entwurf ? '.an' : ''), { 'data-n': v.name, onclick: () => this.waehle(v.name) },
      el('span', null, v.name, el('small', null, [v.art && v.art != this.titel(v.gruppe) ? v.art : v.nummer || this.titel(v.gruppe), v.herkunft == 'geaendert' && 'geändert'].filter(Boolean).join(', '))), this.projekt && eintrag(this.projekt, this.V) === v ? haken() : null, el('b', null, `${zahl(v.Rp, 0)} MPa`));
    let aus;
    if (this.such.trim()) {
      const G = this.gruppen().slice(this.V.some(v => v.herkunft != 'mitgeliefert') ? 1 : 0).map(([g, t, L]) => [t, L.filter(v => this.passt(v)).sort((a, b) => this.rang(a) - this.rang(b))]).filter(g => g[1].length).sort((a, b) => this.rang(a[1][0]) - this.rang(b[1][0]));
      aus = G.length ? G.map(([t, L]) => [el('h3', null, t), el('div.gruppe', null, L.map(reihe))]) : el('div.leerbox', null, el('p', null, `Nichts gefunden zu „${this.such.trim()}“.`), el('button.knopf', { onclick: () => this.neu(this.such.trim()) }, 'Als neuen Werkstoff anlegen'));
    } else aus = this.gruppen().map(([g, t, L]) => { const da = this.offen.has(g);
      return el('div.gruppe', null, el('button.zeile.wahl.fach' + (da ? '.an' : ''), { 'data-g': g, 'aria-expanded': String(da), onclick: () => { if (da) this.offen.delete(g); else this.offen.add(g); this.malListe(); } }, el('span', null, t), el('em', null, String(L.length)), pfeil()), da && L.map(reihe)); });
    const y = this.liste.scrollTop; this.liste.replaceChildren(...[aus].flat(3)); this.liste.scrollTop = y; this.ausgabe.disabled = !this.V.some(v => v.herkunft != 'mitgeliefert');
    if (wo) this.liste.querySelector(`[data-g="${wo}"]`)?.focus({ preventScroll: true });
  }
  waehle(name) {
    const E = this.entwurf; if (E?.neuig) this.u.melde('Eingabe verworfen.', { text: 'Zurückholen', tu: () => { this.entwurf = E; this.malAlles(true); } });
    this.entwurf = null; if (this.wahl != name) this.dicke = this.projekt && grund(this.projekt) == name ? this.projekt.dicke : null; this.wahl = name;
    for (const b of this.liste.querySelectorAll('.stoff')) b.classList.toggle('an', b.dataset.n == name);
    this.malBlatt(true); this.k.classList.add('zeigt');
  }
  malAlles(zeigt) { this.malListe(); this.malBlatt(true); if (zeigt != null) this.k.classList.toggle('zeigt', zeigt); }

  /* ---------- Datenblatt ---------- */
  malLeer() { this.kopf.replaceChildren(el('span'), el('button.klein-rund', { 'aria-label': 'Schließen', onclick: () => this.schliesse() }, kreuz())); this.rolle.replaceChildren(el('div.leerbox', null, el('p', null, 'Links einen Werkstoff wählen.'))); this.fuss.replaceChildren(); }
  malBlatt(neu) {
    this.fehler = null; const v = this.V.find(q => q.name == this.wahl); if (neu) this.rolle.scrollTop = 0;
    if (neu) { this.rolle.classList.remove('neu'); this.rolle.offsetWidth; this.rolle.classList.add('neu'); }
    return this.entwurf ? this.malEingabe() : v ? this.malDaten(v) : this.malLeer();
  }
  malKopf(titel, unter) { this.kopf.replaceChildren(el('button.klein-rund.nurschmal', { 'aria-label': 'Zur Liste', onclick: () => { this.k.classList.remove('zeigt'); } }, zurueck()), el('div', null, el('h2', null, titel), unter && el('p', null, unter)), el('button.klein-rund', { 'aria-label': 'Schließen', title: 'Schließen', onclick: () => this.schliesse() }, kreuz())); }
  malDaten(v) {
    const u = this.u, w = this.projekt, s = stufe(v, this.dicke), q = { ...v, ...s }, o = v.original, dichte = v.rho * 1e6, V = u.S.start.verfahren;
    const wert = (k, t, e, f = 1, n = 3) => v[k] == null ? null : zeile(t, el('b', null, `${zahl(v[k] * f, n)} ${e}`.trim(), o && !nah(o[k], v[k]) && el('small', null, o[k] == null ? 'war nicht hinterlegt' : `mitgeliefert ${zahl(o[k] * f, n)}`)));
    const we = u.S.start.wechsel[v.gruppe] || {}, W = v.sigma_w ? [`${zahl(v.sigma_w, 1)} MPa`] : we.sw ? [`${zahl(we.sw * (we.rm ? Math.min(1, q.Rm / we.rm) : 1), 0)} MPa`, 'aus der Literatur, mit Oberfläche wie gefertigt'] : we.fw ? [`${zahl(we.fw * q.Rm, 0)} MPa`, 'aus der Zugfestigkeit nach FKM'] : ['nicht hinterlegt', 'für schwingende Last bitte eintragen'];
    const art = v.werte == 'typisch' ? 'typische Werte' : 'Mindestwerte', reihe = z => { const an = s === z, i = [el('span', null, `bis ${zahl(z.bis, 1)} mm`), el('b', null, zahl(z.Rp, 1)), el('b', null, zahl(z.Rm, 1)), el('b', null, z.A == null ? '' : `${zahl(z.A, 1)} %`)]; return w ? el('button.zeile.wahl.reihe' + (an ? '.an' : ''), { 'aria-pressed': String(an), onclick: () => { u.tipp(); this.dicke = z.bis; this.malBlatt(); } }, i) : el('div.zeile.reihe', null, i); };
    this.malKopf(v.name, [v.art, v.nummer].filter(Boolean).join(', '));
    this.rolle.replaceChildren(...[
      v.herkunft == 'geaendert' && el('div.hinweis', null, el('span', null, 'Deine Werte statt der mitgelieferten.')),
      el('h3', null, `Festigkeit${v.stufen ? ' in MPa' : ''}, ${art}`),
      v.stufen ? el('div.gruppe', null, el('div.zeile.reihe.titelreihe', null, ['Dicke', 'Streckgrenze', 'Zugfestigkeit', 'Dehnung'].map(t => el('span', null, t))), v.stufen.map(reihe)) : null,
      el('div.gruppe', null, !v.stufen && FEST.map(([k, t, e]) => wert(k, t, e)), v.haerte && zeile('Härte', el('b', null, `${v.haerte} HBW`)), zeile(mit('Wechselfestigkeit', W[1] && `${W[1][0].toUpperCase()}${W[1].slice(1)}.`), el('b', null, W[0])), zeile('Streckgrenze je Dichte', el('b', null, `${zahl(q.Rp / dichte, q.Rp / dichte < 10 ? 1 : 0)} kNm/kg`))),
      el('h3', null, 'Steifigkeit und Gewicht'), el('div.gruppe', null, wert('E', 'E-Modul', 'MPa'), wert('nu', 'Querkontraktion', ''), wert('rho', 'Dichte', 'g/cm³', 1e6)),
      el('h3', null, 'Kosten'), el('div.gruppe', null, v.preis ? [zeile('Preis je Kilogramm', el('b', null, `${geld(v.preis)} €/kg`, o && o.preis && !nah(o.preis, v.preis) ? el('small', null, `mitgeliefert ${geld(o.preis)}`) : v.preisart && el('small', null, v.preisart))), zeile('Preis je Liter', el('b', null, `${zahl(v.preis * v.rho * 1e6, v.preis * v.rho * 1e6 < 100 ? 1 : 0)} €/dm³`))] : zeile('Preis', el('b', null, 'nicht hinterlegt', el('small', null, 'üblicher Preis der Gruppe')))),
      el('h3', null, 'Fertigung'), el('div.gruppe', null, zeile('Gruppe', el('b', null, this.titel(v.gruppe))), zeile('Üblich', el('b', null, v.verfahren?.length ? v.verfahren.map(k => V.find(x => x.key == k)?.titel).filter(Boolean).join('; ').replace('Fräsen, 3 Achsen; Fräsen, 5 Achsen', 'Fräsen').replace(/; /g, ', ') : 'alles, was zur Gruppe passt'))),
      (v.hinweis || v.quelle?.length > 0) && [el('h3', null, 'Herkunft'), v.hinweis && el('p.klein', null, v.hinweis), v.quelle?.length > 0 && el('p.klein.quellen', null, v.quelle.map(x => /^https?:\/\//.test(x) ? el('a.textknopf', { href: x, target: '_blank', rel: 'noopener noreferrer', title: x }, wirt(x)) : el('span', null, x)))],
    ].flat(3).filter(Boolean));
    const drin = w && eintrag(w, this.V) === v && gleich(w, v, w.dicke) && (!v.stufen || stufe(v, w.dicke) === s);
    this.fuss.replaceChildren(...[w && el('button.knopf.blau.breit', { disabled: drin, onclick: () => { u.tipp(); u.nimm(v, this.dicke); this.schliesse(); } }, drin ? 'Im Projekt verwendet' : 'Für dieses Projekt nehmen'),
      el('div.reihen', null, el('button.knopf', { onclick: () => { this.entwurf = this.blanko(v, v.name); this.malAlles(true); } }, 'Bearbeiten'), el('button.knopf', { onclick: () => { this.entwurf = this.blanko(v); this.entwurf.name = this.freierName(`${v.name} Kopie`); this.malAlles(true); this.namensfeld(); } }, 'Duplizieren'),
        v.herkunft != 'mitgeliefert' && el('button.knopf.rot', { onclick: u.sicher(() => this.weg(v)) }, v.herkunft == 'eigen' ? 'Löschen' : 'Zurücksetzen'))].filter(Boolean));
  }
  freierName(n) { const da = x => this.V.some(v => v.name.toLowerCase() == x.toLowerCase()); let i = 2, x = n; while (da(x)) x = `${n} ${i++}`; return x; }
  async weg(v) {
    const r = await this.u.hol('werkstoff_weg', { name: v.name }), eigen = v.herkunft == 'eigen'; this.neueListe(r.werkstoffe); if (eigen) this.wahl = (this.V.find(q => q.gruppe == v.gruppe) || this.V[0]).name; this.malAlles(!eigen);
    this.u.melde(eigen ? `„${v.name}“ ist gelöscht.` : `„${v.name}“ hat wieder die mitgelieferten Werte.`, { text: 'Rückgängig', tu: this.u.sicher(async () => { const { herkunft, original, heu, ...w } = v; this.neueListe((await this.u.hol('werkstoff', { alt: eigen ? null : v.name, werkstoff: w })).werkstoffe); this.wahl = v.name; this.entwurf = null; this.malAlles(true); }) });
  }
  neueListe(L) { this.u.S.start.werkstoffe = L; this.u.nach(); }

  /* ---------- Eingabe ---------- */
  neu(name = '') { const E = this.entwurf; if (E?.neuig) this.u.melde('Eingabe verworfen.', { text: 'Zurückholen', tu: () => { this.entwurf = E; this.malAlles(true); } }); this.entwurf = this.blanko({ name }); this.malAlles(true); this.namensfeld(); }
  namensfeld() { const i = this.rolle.querySelector('input'); i?.focus(); i?.select(); }
  blanko(v, alt = null) {      // alles als Text, damit halbe Eingaben stehen bleiben dürfen
    const t = x => x == null ? '' : glatt(x), s = q => ({ bis: t(q.bis), Rp: t(q.Rp), Rm: t(q.Rm), A: t(q.A) });
    return { alt, neuig: false, name: v.name || '', nummer: v.nummer || '', art: v.art || '', gruppe: v.gruppe || '', haerte: v.haerte || '', hinweis: v.hinweis || '', quelle: (v.quelle || []).join('\n'), werte: v.werte || 'mindest',
      E: t(v.E), nu: t(v.nu), rho: v.rho ? t(v.rho * 1e6) : '', sigma_w: t(v.sigma_w), preis: t(v.preis), preisart: v.preisart || '', altpreis: v.preis, ...s(v), stufen: (v.stufen || []).map(s), verfahren: new Set(v.verfahren || []) };
  }
  malEingabe() {
    const D = this.entwurf, u = this.u, mal = () => { const y = this.rolle.scrollTop, zurueck = merkeFeld(this.rolle); this.malEingabe(); this.rolle.scrollTop = y; zurueck(); };
    const setze = (o, k) => e => { o[k] = e.target.value; D.neuig = true; this.fehler = null; this.fuss.querySelector('.fehler')?.remove(); };
    const text = (k, t, leer, wie = {}) => zeile(t, el('input.text', { type: 'text', value: D[k], placeholder: leer || '', 'aria-label': t, spellcheck: false, autocomplete: 'off', oninput: setze(D, k), ...wie }));
    const nummer = (o, k, t, leer = '') => { const i = el('input', { type: 'text', inputMode: 'decimal', value: o[k], placeholder: leer, 'aria-label': t, autocomplete: 'off', oninput: setze(o, k) }); i.onfocus = () => i.select(); return i; };
    const z = (k, t, e, leer) => zeile(t, el('span.zahl', null, nummer(D, k, [t].flat()[0], leer), el('em', null, e)));
    const we = u.S.start.wechsel[D.gruppe] || {}, rm = lies(D.stufen[0]?.Rm ?? D.Rm, true), schaetz = we.sw ?? (we.fw && rm > 0 ? we.fw * rm : null), stufen = D.stufen.length > 0;
    this.malKopf(D.alt ? D.alt : 'Neuer Werkstoff', D.alt ? 'Bearbeiten' : 'Kommt in deine Datenbank');
    this.rolle.replaceChildren(...[
      el('div.gruppe', null, text('name', 'Name', 'zum Beispiel S355J2'), zeile('Gruppe', el('select', { 'aria-label': 'Werkstoffgruppe', onchange: e => { D.gruppe = e.target.value; D.neuig = true; mal(); } }, el('option', { value: '', selected: !D.gruppe }, 'bitte wählen'), Object.entries(u.S.start.gruppen).map(([k, t]) => el('option', { value: k, selected: k == D.gruppe }, t)))), text('nummer', 'Werkstoffnummer', 'freiwillig'), text('art', 'Bezeichnung', 'freiwillig')),
      el('h3', null, 'Steifigkeit und Gewicht'), el('div.gruppe', null, FELDER.map(([k, t, e]) => z(k, t, e))),
      el('h3', null, 'Festigkeit'),
      stufen ? el('div.gruppe.stufen', null, el('div.zeile.reihe.titelreihe', null, ['bis mm', 'Streckgrenze', 'Zugfestigkeit', 'Dehnung, %', ''].map(t => el('span', null, t))), D.stufen.map((s, i) => el('div.zeile.reihe', null, ['bis', 'Rp', 'Rm', 'A'].map((k, j) => { const n = nummer(s, k, `Stufe ${i + 1}, ${['Dicke', 'Streckgrenze', 'Zugfestigkeit', 'Bruchdehnung'][j]}`); n.classList.add('text'); return n; }), el('button.klein-rund', { 'aria-label': `Stufe ${i + 1} entfernen`, onclick: () => { D.stufen.splice(i, 1); D.neuig = true; if (!D.stufen.length) Object.assign(D, { Rp: s.Rp, Rm: s.Rm, A: s.A }); mal(); } }, kreuz())))) : el('div.gruppe', null, FEST.map(([k, t, e]) => z(k, t, e, k == 'A' ? 'freiwillig' : ''))),
      el('button.textknopf.stufeneu', { onclick: () => { D.stufen.push(stufen ? { bis: '', Rp: '', Rm: '', A: '' } : { bis: '', Rp: D.Rp, Rm: D.Rm, A: D.A }); D.neuig = true; mal(); } }, stufen ? 'Stufe hinzufügen' : 'Nach Dicke unterscheiden'),
      el('div.gruppe', null, text('haerte', 'Härte, HBW', 'freiwillig'), z('sigma_w', mit('Wechselfestigkeit', 'Amplitude am polierten Stab bei R = -1.', schaetz || we.fw ? 'Leer schätzt Myzel sie.' : 'Für diese Gruppe gibt es keinen Schätzwert, ohne sie geht nur ruhende Last.'), 'MPa', schaetz ? zahl(schaetz, 0) : we.fw ? 'aus Rm' : 'freiwillig')),
      
      el('h3', null, 'Kosten'), el('div.gruppe', null, z('preis', mit('Preis', 'Einkaufspreis ohne Steuer in der üblichen Lieferform: Schmelze beim Guss, sonst Stab und Platte oder Pulver.'), '€/kg', 'freiwillig')),
      teil('Übliche Verfahren', 'Ohne Auswahl entscheidet die Gruppe.'), el('div.chips', { role: 'group', 'aria-label': 'Übliche Verfahren' }, u.S.start.verfahren.filter(v => v.key != 'frei').map(v => el('button', { type: 'button', 'aria-pressed': String(D.verfahren.has(v.key)), onclick: e => { if (!D.verfahren.delete(v.key)) D.verfahren.add(v.key); D.neuig = true; e.currentTarget.setAttribute('aria-pressed', String(D.verfahren.has(v.key))); } }, v.titel))),
      el('h3', null, 'Herkunft'), el('div.gruppe', null, zeile('Art der Werte', el('select', { 'aria-label': 'Art der Werte', onchange: e => { D.werte = e.target.value; D.neuig = true; } }, [['mindest', 'Mindestwerte'], ['typisch', 'Typische Werte']].map(([k, t]) => el('option', { value: k, selected: k == D.werte }, t)))),
        el('div.zeile.lang', null, el('span', null, 'Quelle'), el('textarea', { rows: Math.min(4, Math.max(1, D.quelle.split('\n').length)), 'aria-label': 'Quelle', placeholder: 'Norm, Datenblatt, Prüfzeugnis oder Link', spellcheck: false, oninput: setze(D, 'quelle') }, D.quelle)), el('div.zeile.lang', null, el('span', null, 'Notiz'), el('textarea', { rows: 2, 'aria-label': 'Notiz', placeholder: 'freiwillig', oninput: setze(D, 'hinweis') }, D.hinweis))),
    ].flat(3).filter(Boolean));
    this.fuss.replaceChildren(...[this.fehler && el('div.hinweis.fehler', { role: 'alert' }, el('span', null, this.fehler)), el('div.reihen', null, el('button.knopf', { onclick: () => this.abbrechen() }, 'Abbrechen'), el('button.knopf.blau', { onclick: () => this.sichern() }, 'Sichern'))].filter(Boolean));
    this.rolle.onkeydown = e => { if (e.key == 'Enter' && e.target.tagName == 'INPUT') { e.preventDefault(); this.sichern(); } };
  }
  abbrechen() { const E = this.entwurf; this.entwurf = null; this.malAlles(!!E.alt); if (E.neuig) this.u.melde('Eingabe verworfen.', { text: 'Zurückholen', tu: () => { this.entwurf = E; this.malAlles(true); } }); }
  async sichern() {
    const D = this.entwurf; if (this.schreibt || !D) return; this.schreibt = true;
    const n = (o, k, t, mpa) => { const s = o[k].trim(); if (!s) return null; const x = lies(s, mpa); if (!Number.isFinite(x)) throw new Error(`${t}: „${s}“ ist keine Zahl.`); return x; };
    const fest = (o, wo = '') => ({ Rp: n(o, 'Rp', wo + 'Streckgrenze', true), Rm: n(o, 'Rm', wo + 'Zugfestigkeit', true), A: n(o, 'A', wo + 'Bruchdehnung') });
    try {
      const rho = n(D, 'rho', 'Dichte'), st = D.stufen.map((s, i) => ({ bis: n(s, 'bis', `Stufe ${i + 1}, Dicke`), ...fest(s, `Stufe ${i + 1}, `) }));
      const preis = n(D, 'preis', 'Preis', true), gleichbleibt = preis != null && nah(preis, D.altpreis);
      const w = { name: D.name, nummer: D.nummer, art: D.art, gruppe: D.gruppe, haerte: D.haerte, hinweis: D.hinweis, werte: D.werte, quelle: D.quelle.split('\n'), verfahren: [...D.verfahren], E: n(D, 'E', 'E-Modul', true), nu: n(D, 'nu', 'Querkontraktion'), rho: rho == null ? null : +(rho * 1e-6).toPrecision(12), sigma_w: n(D, 'sigma_w', 'Wechselfestigkeit', true), preis, preisart: preis == null ? '' : gleichbleibt ? D.preisart : [...new Set([D.preisart.split(',')[0], 'eigene Angabe'])].filter(Boolean).join(', '), ...(st.length ? { stufen: st } : fest(D)) };
      const r = await this.u.hol('werkstoff', { alt: D.alt, werkstoff: w }); this.entwurf = null; this.neueListe(r.werkstoffe); this.wahl = r.name; const v = this.V.find(q => q.name == r.name); this.offen.add(v.gruppe); if (v.herkunft != 'mitgeliefert') this.offen.add('eigen'); if (!stufe(v, this.dicke) || !v.stufen.some(s => s.bis == this.dicke)) this.dicke = null;
      this.such = this.suche.value = ''; this.malAlles(true); this.hin(); this.u.tipp();
    } catch (e) { this.fehler = e.message; const y = this.rolle.scrollTop; this.malEingabe(); this.rolle.scrollTop = y; } finally { this.schreibt = false; }
  }

  /* ---------- Austausch ---------- */
  hole(f) { return this.u.sicher(async () => {
    const r = f ? await this.u.hol('werkstoffe', f) : await this.u.dialog({ art: 'werkstoffe_holen' }); if (!r) return;
    this.neueListe(r.werkstoffe); this.offen.add('eigen'); if (this.zu) this.zeige(); else this.malAlles();
    const s = r.schlecht.length; this.u.melde(`${r.neu == 1 ? 'Ein Werkstoff' : r.neu + ' Werkstoffe'} importiert.${s ? ` ${s == 1 ? 'Einer' : s} nicht: ${r.schlecht[0]}` : ''}`);
  })(); }
  async gibWeiter() { if (!this.u.S.start.eigen) return el('a', { href: this.u.verweis('werkstoffe'), download: '' }).click(); const p = await this.u.dialog({ art: 'werkstoffe_sichern' }); if (p) this.u.melde(`Gesichert: ${p}`); }
}
