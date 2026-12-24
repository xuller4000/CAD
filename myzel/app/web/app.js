import { Ansicht, kantig, zerlege } from './ansicht.js';
import { Aufbau, ERKLAERT } from './aufbau.js';

const $ = s => document.querySelector(s), schluessel = location.hash.slice(1) || sessionStorage.getItem('myzel') || '';
sessionStorage.setItem('myzel', schluessel);
history.replaceState(null, '', location.pathname);

// el('div.klasse', {onclick, ...}, kinder...)
function el(was, a, ...kinder) {
  const [tag, ...kl] = was.split('.'), e = document.createElement(tag);
  if (kl.length) e.className = kl.join(' ');
  for (const [k, v] of Object.entries(a || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e[k] = v; else if (k in e && k != 'list' && typeof v != 'string') e[k] = v; else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kinder.flat(9).filter(k => k != null && k !== false));
  return e;
}
const svg = s => { const t = document.createElement('template'); t.innerHTML = s.trim(); return t.content.firstChild; };
const zahl = (x, n = 2) => Number(x).toLocaleString('de-DE', { maximumFractionDigits: n });
const fest = (x, n) => Number(x).toLocaleString('de-DE', { maximumFractionDigits: n, minimumFractionDigits: n });
// Kleine Teile in Gramm, sonst stünde da 0,001 kg
const kilo = x => { const [v, e] = x >= .1 ? [x, 'kg'] : [1000 * x, 'g'], n = Math.min(3, Math.max(0, (e == 'kg' ? 3 : 2) - Math.floor(Math.log10(Math.max(v, 1e-9))))); return [fest(v, n), e]; }, gewicht = x => kilo(x).join(' ');
const glatt = x => Number(x).toLocaleString('de-DE', { maximumFractionDigits: 6, useGrouping: false });
// "12.000" heißt bei Kräften zwölftausend, bei Maßen zwölf. Stehen Punkt und Komma da, trennt das hintere die Nachkommastellen
const lies = (s, tausender) => { s = String(s).trim().replace(/[\s']/g, '').replace('−', '-'); if (tausender && /^[-+]?[1-9]\d{0,2}(\.\d{3})+$/.test(s)) s = s.replace(/\./g, ''); if (s.includes(',')) s = s.lastIndexOf('.') > s.lastIndexOf(',') ? s.replace(/,/g, '') : s.replace(/\./g, '').replace(',', '.'); return s === '' ? NaN : Number(s); };

async function hol(weg, inhalt, projekt = S.name) {
  let r;
  try { r = await fetch('/api/' + weg, { method: inhalt === undefined ? 'GET' : 'POST', headers: { 'X-Myzel': schluessel, 'X-Projekt': encodeURIComponent(projekt || '') }, body: inhalt === undefined || inhalt instanceof Blob ? inhalt : JSON.stringify(inhalt) }); }
  catch { throw new Error('Myzel antwortet nicht. Ist das Programm noch offen?'); }
  const d = await r.json(); if (!r.ok) throw new Error(d.fehler || 'Unbekannter Fehler'); return d;
}
let meldeuhr;
function melde(t) { const m = $('#meldung'); m.textContent = t; m.hidden = false; clearTimeout(meldeuhr); meldeuhr = setTimeout(() => m.hidden = true, 6000); }
const sicher = f => async (...a) => { document.body.classList.add('arbeitet'); try { return await f(...a); } catch (e) { console.error(e); melde(e.message); } finally { document.body.classList.remove('arbeitet'); } };

const S = { start: null, name: null, P: null, schritt: 'bauraum', wahl: null, meldungen: [], ergebnis: null, lauf: null, zeig: { bauraum: true, lasten: true } };
const SCHRITTE = [['bauraum', 'Bauraum'], ['anschluesse', 'Anschlüsse'], ['lasten', 'Lasten'], ['werkstoff', 'Werkstoff'], ['rechnen', 'Rechnen'], ['ergebnis', 'Ergebnis']];
const BLAU = [.0, .44, .89], ORANGE = [.96, .39, .0], GRAU = [.60, .62, .66], METALL = [.70, .73, .78];
let A, B;

/* ---------- Eingabebausteine ---------- */
function feld(o, k, einheit, wie = {}) {
  const i = el('input', { type: 'text', inputMode: 'decimal', value: o[k] == null ? '' : glatt(o[k]), 'aria-label': wie.name || k, placeholder: wie.leer || '' });
  i.onchange = () => {
    const v = lies(i.value, einheit == 'MPa' || einheit == 'N/mm³'), leer = i.value.trim() === '';
    if (leer && 'leer' in wie) { delete o[k]; i.classList.remove('falsch'); return geaendert(wie.neu); }
    const gut = Number.isFinite(v) && (wie.min == null || v >= wie.min) && (wie.ueber == null || v > wie.ueber) && (wie.max == null || v <= wie.max);
    i.classList.toggle('falsch', !gut);
    if (!gut) return melde(`${wie.name || 'Der Wert'}: Bitte eine passende Zahl eintragen.`);
    o[k] = v; i.value = glatt(v); wie.nach?.(v); geaendert(wie.neu);
  };
  i.onfocus = () => i.select();
  return el('span.zahl', null, i, el('em', null, einheit));
}
const zeile = (name, ...r) => el('div.zeile', null, el('span', null, name), ...r);
function vektor(v, namen, wie = {}) {
  return el('div.drei', null, namen.map((n, k) => {
    const i = el('input.text', { type: 'text', inputMode: 'decimal', value: glatt(v[k]), 'aria-label': `${wie.name || ''} ${n}`.trim() });
    i.onfocus = () => i.select();
    i.onchange = () => { const x = lies(i.value, wie.name == 'Kraft' || wie.name == 'Moment'); i.classList.toggle('falsch', !Number.isFinite(x)); if (!Number.isFinite(x)) return melde(`${wie.name || 'Der Wert'} ${n}: Bitte eine Zahl eintragen.`); v[k] = x; i.value = glatt(x); wie.nach?.(); geaendert(wie.neu); };
    return el('label', null, el('span', null, n), i);
  }));
}
function wahlfeld(paare, wert, nimm, name) { return el('div.wahlfeld', { role: 'group', 'aria-label': name }, paare.map(([k, t]) => el('button', { type: 'button', 'aria-pressed': String(k === wert), onclick: () => nimm(k) }, t))); }
const schalter = (an, nimm, name) => el('input.schalter', { type: 'checkbox', checked: an, 'aria-label': name, role: 'switch', onchange: e => nimm(e.target.checked) });

/* ---------- Anschlüsse ---------- */
const auf = () => S.P.aufgabe;
// Die Bohrung steht als Nummer dabei. Nur Aufgaben von früher müssen noch über die Lage zugeordnet werden
function passt(a, b) { const d = a.mitte.map((x, k) => x - b.mitte[k]), z = d.reduce((s, x, k) => s + x * b.achse[k], 0), quer = Math.sqrt(Math.max(0, d.reduce((s, x) => s + x * x, 0) - z * z)); return quer < .5 * b.radius && Math.abs(z) < .5 * b.laenge && Math.abs(a.radius / b.radius - 1) < .1; }
const anschlussZu = b => { const nr = S.P.bohrungen.indexOf(b); return auf().anschluesse.find(a => a.bohrung === nr); };
const bohrungZu = a => S.P.bohrungen.find(b => anschlussZu(b) === a);
function freierName(b) { const n = auf().anschluesse.map(a => a.name); let i = 1; while (n.includes(`${b} ${i}`)) i++; return `${b} ${i}`; }
const wandVon = b => Math.max(1, Math.round(Math.min(6, .4 * b.radius + 1.5) * 2) / 2);
function anlegen(b, typ) {
  const a = { name: freierName({ lager: 'Lager', last: 'Last', frei: 'Bohrung' }[typ]), typ, mitte: [...b.mitte], achse: [...b.achse], bohrung: S.P.bohrungen.indexOf(b), radius: b.radius, laenge: b.laenge, wand: typ == 'frei' ? 0 : wandVon(b) };
  if (b.halblaenge) { a.halblaenge = b.halblaenge; a.richtung = [...b.richtung]; }
  if (typ != 'frei') a.sitz = 50000;
  auf().anschluesse.push(a); return a;
}
function typSetzen(b, a, typ) {
  if (typ == 'aus') { auf().anschluesse = auf().anschluesse.filter(x => x !== a); auf().lasten.forEach(l => l.an = l.an.filter(n => n != a.name)); }
  else if (!a) a = anlegen(b, typ);
  else {
    const vor = a.typ; a.typ = typ; const w = { lager: 'Lager', last: 'Last', frei: 'Bohrung' };
    if (a.name.startsWith(w[vor] + ' ')) { const alt = a.name; a.name = ''; a.name = freierName(w[typ]); auf().lasten.forEach(l => l.an = l.an.map(n => n == alt ? a.name : n)); }
    if (vor == 'last' && typ != 'last') auf().lasten.forEach(l => l.an = l.an.filter(n => n != a.name));
    if (typ == 'frei') { delete a.sitz; a.wand = 0; } else if (vor == 'frei') { a.sitz = 50000; a.wand ||= wandVon(b); }
  }
  if (typ == 'last') { if (!auf().lasten.length) neueLast(); else for (const l of auf().lasten) if (l.auto && !l.an.includes(a.name)) l.an.push(a.name); }
  lastpunkte(); geaendert(true);
}
const lastBohrungen = () => auf().anschluesse.filter(a => a.typ == 'last');
function mitteVon(namen) { const q = lastBohrungen().filter(a => namen.includes(a.name)); return q.length ? [0, 1, 2].map(k => +(q.reduce((s, a) => s + a.mitte[k], 0) / q.length).toFixed(4)) : null; }
function lastpunkte() { for (const l of auf().lasten) if (l.auto) l.punkt = mitteVon(l.an) || l.punkt; }
function neueLast() { const an = lastBohrungen().map(a => a.name); let i = 1; while (auf().lasten.some(l => l.name == `Lastfall ${i}`)) i++; auf().lasten.push({ name: `Lastfall ${i}`, punkt: mitteVon(an) || [0, 0, 0], auto: true, kraft: [0, 0, 0], moment: [0, 0, 0], an, gewicht: 1, nachweis: true }); }

/* ---------- Speichern ---------- */
let uhr, schreibt = Promise.resolve();
// Neu zeichnen erst, wenn die Maustaste oben ist: sonst verschwindet der Knopf unter dem Zeiger, bevor der Klick zählt
let unten = false, steht = false;
addEventListener('pointerdown', () => unten = true, true); for (const n of ['pointerup', 'pointercancel', 'blur']) addEventListener(n, () => setTimeout(() => unten = false), true);
function bald() { if (steht) return; steht = true; const tu = () => { if (unten) return setTimeout(tu, 20); steht = false; if (S.P) male(); }; setTimeout(tu); }
function geaendert(neu) { if (neu) bald(); szene(); clearTimeout(uhr); uhr = setTimeout(speichern, 250); }
function speichern() { clearTimeout(uhr); const inhalt = JSON.stringify(S.P), name = S.name; return schreibt = schreibt.catch(() => 0).then(async () => { const r = await hol('projekt', new Blob([inhalt]), name); if (S.name != name) return; S.meldungen = r.meldungen; if (S.ergebnis) S.ergebnis.veraltet = r.veraltet; schritteMalen(); hinweiseMalen(); }).catch(e => melde(e.message)); }

/* ---------- Seiten ---------- */
const hinweisbox = el('div'), fehler = s => S.meldungen.filter(m => m.art == 'fehler' && (!s || m.schritt == s));
function hinweiseMalen() {
  const m = S.schritt == 'rechnen' ? S.meldungen : S.meldungen.filter(m => m.schritt == S.schritt);
  hinweisbox.replaceChildren(...m.map(m => el('div.hinweis' + (m.art == 'fehler' ? '.fehler' : ''), null, el('span', null, m.text, ' ', S.schritt == 'rechnen' && m.art == 'fehler' && el('button', { onclick: () => geh(m.schritt) }, 'Öffnen')))));
  const k = $('#starten'); if (k) k.disabled = !!fehler().length;
}
const SEITEN = {
  bauraum() {
    const b = A.box, d = [0, 1, 2].map(k => b[1][k] - b[0][k]);
    return [el('h2', null, 'Bauraum'), el('p', null, 'So viel Platz hat das Bauteil höchstens. Bohrungen für Lager und Schrauben müssen im Körper schon drin sein.'),
      el('div.gruppe', null, zeile('Größe', el('b', null, d.map(x => zahl(x, 1)).join(' × ') + ' mm')), zeile('Volumen', el('b', null, zahl(S.volumen / 1000, S.volumen < 1e4 ? 3 : 1) + ' cm³')), zeile('Voll aus ' + auf().werkstoff.name, el('b', null, gewicht(S.volumen * auf().werkstoff.rho))), zeile('Gefundene Bohrungen', el('b', null, String(S.P.bohrungen.length)))),
      !S.P.bohrungen.length && el('div.hinweis.fehler', null, 'In diesem Körper habe ich keine runde Bohrung gefunden. Ohne Bohrungen lassen sich keine Lager und Lasten setzen.'),
      weiter('anschluesse')];
  },
  anschluesse() {
    const L = S.P.bohrungen.map((b, i) => ({ b, i, a: anschlussZu(b) })), fremd = auf().anschluesse.filter(a => !bohrungZu(a));
    const reihe = ({ b, i, a }) => {
      const an = S.wahl == i, form = { bohrung: 'Bohrung', langloch: 'Langloch', nut: 'Offene Nut' }[b.form], teil = [el('button.zeile.wahl' + (an ? '.an' : ''), { 'aria-expanded': String(an), onclick: () => { S.wahl = an ? null : i; male(); szene(); } },
        el('span.punkt.' + (a ? a.typ : 'aus'), { style: 'flex:none' }), el('span', { style: 'flex:1' }, a ? a.name : form, el('small', null, `${a ? form + ', ' : ''}Ø ${zahl(2 * b.radius, 2)} × ${zahl(b.laenge, 1)} mm`)), el('span.klein', null, a ? { lager: 'Lager', last: 'Last', frei: 'frei halten' }[a.typ] : 'nicht benutzt'))];
      if (an) teil.push(el('div.mehr', null, wahlfeld([['aus', 'Aus'], ['lager', 'Lager'], ['last', 'Last'], ['frei', 'Frei']], a ? a.typ : 'aus', t => typSetzen(b, a, t), 'Aufgabe der Bohrung'), a && einzelheiten(a)));
      return teil;
    };
    return [el('h2', null, 'Anschlüsse'), el('p', null, 'Bohrung im Bild oder in der Liste anklicken und sagen, was dort sitzt.'),
      el('div.gruppe', null, L.length ? L.map(reihe) : zeile('Keine Bohrungen gefunden')),
      fremd.length > 0 && el('div.hinweis', null, `Dazu kommen ${fremd.length} Anschlüsse aus der Aufgabendatei: ${fremd.map(a => a.name).join(', ')}`), hinweisbox, weiter('lasten')];
  },
  lasten() {
    return [el('h2', null, 'Lasten'), el('p', null, 'Kräfte und Momente im Koordinatensystem der Datei. Mehrere Lastfälle wirken nicht gleichzeitig, das Teil muss jeden einzeln aushalten.'),
      auf().lasten.map((l, i) => el('div.gruppe', null,
        el('div.zeile', null, el('span', null, el('input.text', { value: l.name, style: 'width:100%;text-align:left;font-weight:600', 'aria-label': 'Name des Lastfalls', onchange: e => { l.name = e.target.value.trim() || `Lastfall ${i + 1}`; geaendert(true); } })), auf().lasten.length > 1 && el('button.klein', { onclick: () => { auf().lasten.splice(i, 1); geaendert(true); } }, 'Entfernen')),
        el('div.mehr', null, el('h3', { style: 'margin-top:8px' }, 'Kraft in N'), vektor(l.kraft, ['X', 'Y', 'Z'], { name: 'Kraft', neu: true }), el('p.klein', { style: 'margin:6px 2px 0' }, `Betrag ${zahl(Math.hypot(...l.kraft), 0)} N`),
          el('h3', null, 'Moment in Nmm'), vektor(l.moment ??= [0, 0, 0], ['X', 'Y', 'Z'], { name: 'Moment' }),
          el('h3', null, 'Greift an über'), lastBohrungen().length ? el('div.chips', null, lastBohrungen().map(a => el('button', { 'aria-pressed': String(l.an.includes(a.name)), onclick: () => { l.an = l.an.includes(a.name) ? l.an.filter(n => n != a.name) : [...l.an, a.name]; lastpunkte(); geaendert(true); } }, a.name))) : el('p.klein', null, 'Noch keine Bohrung als Last markiert.')),
        zeile('Angriffspunkt in der Mitte', schalter(!!l.auto, v => { l.auto = v; lastpunkte(); geaendert(true); }, 'Angriffspunkt automatisch')),
        !l.auto && el('div.mehr', null, vektor(l.punkt, ['X', 'Y', 'Z'], { name: 'Angriffspunkt' }), el('p.klein', { style: 'margin-top:6px' }, 'Liegt der Punkt neben den Bohrungen, wirkt die Kraft über einen starren Hebel.')))),
      el('button.knopf', { style: 'margin-top:12px', onclick: () => { neueLast(); geaendert(true); } }, 'Lastfall hinzufügen'), hinweisbox, weiter('werkstoff')];
  },
  werkstoff() {
    const w = auf().werkstoff, V = S.start.werkstoffe, bekannt = V.some(v => v.name == w.name), zul = () => { if (w.Rp && w.sicherheit) w.sigma_zul = +(w.Rp / w.sicherheit).toFixed(1); };
    const wahl = el('select', { 'aria-label': 'Werkstoff', onchange: e => { const v = V.find(v => v.name == e.target.value); if (v) { const { art, ...r } = v; Object.assign(w, r); w.sicherheit ??= 1.5; zul(); } else w.name = 'Eigener Werkstoff'; geaendert(true); } },
      V.map(v => el('option', { value: v.name, selected: v.name == w.name }, v.name)), el('option', { value: '', selected: !bekannt }, 'Eigener Werkstoff'));
    const eigen = () => { w.name = V.some(v => ['E', 'nu', 'rho', 'Rp'].every(k => v[k] == w[k]) && v.name == w.name) ? w.name : 'Eigener Werkstoff'; };
    const dichte = { get r() { return w.rho * 1e6; }, set r(v) { w.rho = v / 1e6; } };
    return [el('h2', null, 'Werkstoff'), el('p', null, 'Richtwerte zum Losrechnen. Für den Nachweis zählen die Werte aus Norm oder Zeugnis.'),
      el('div.gruppe', null, zeile('Werkstoff', wahl)),
      el('div.gruppe', null, zeile('E-Modul', feld(w, 'E', 'MPa', { ueber: 0, name: 'E-Modul', nach: eigen, neu: true })), zeile('Querkontraktion', feld(w, 'nu', '', { min: 0, max: .49, name: 'Querkontraktion', nach: eigen, neu: true })), zeile('Dichte', feld(dichte, 'r', 'g/cm³', { ueber: 0, name: 'Dichte', nach: eigen, neu: true })), zeile('Streckgrenze', feld(w, 'Rp', 'MPa', { ueber: 0, name: 'Streckgrenze', nach: () => { eigen(); zul(); }, neu: true }))),
      el('h3', null, 'Grenze für die Rechnung'),
      el('div.gruppe', null, zeile('Sicherheit', feld(w, 'sicherheit', '', { ueber: 0, leer: 'frei', name: 'Sicherheit', nach: zul, neu: true })), zeile('Zulässige Spannung', feld(w, 'sigma_zul', 'MPa', { ueber: 0, name: 'Zulässige Spannung', nach: v => { if (w.Rp) w.sicherheit = +(w.Rp / v).toFixed(3); }, neu: true }))),
      el('p.klein', { style: 'margin:10px 4px 0' }, 'Verglichen wird die Vergleichsspannung nach von Mises, linear-elastisch gerechnet. Ermüdung und Knicken sind nicht dabei.'), hinweisbox, weiter('rechnen')];
  },
  rechnen() {
    if (S.lauf?.projekt == S.name && S.lauf.zustand == 'rechnet') return laufseite();
    const st = { entwurf: 'Grobes Netz, zeigt schnell, wohin das Material will. Nicht als Nachweis nehmen.', standard: 'Guter Kompromiss für die meisten Teile, mit Nachweis auf zwei Netzen.', fein: 'Feines Netz und mehr Runden. Das leichteste Ergebnis, dauert am längsten.' }, p = S.P;
    const text = () => `${zahl(100 * p.anteil, 0)} %, ${gewicht(p.anteil * S.volumen * auf().werkstoff.rho)}`, wert = el('b', null, text());
    return [el('h2', null, 'Rechnen'), S.lauf?.projekt == S.name && ['fehler', 'abgebrochen'].includes(S.lauf.zustand) && el('div.hinweis.fehler', null, S.lauf.zustand == 'abgebrochen' ? 'Die letzte Rechnung wurde abgebrochen.' : `Die letzte Rechnung ist gescheitert: ${S.lauf.fehler}`, S.ergebnis ? ' Das vorige Ergebnis ist noch da.' : ''),
      el('h3', null, 'Gründlichkeit'), wahlfeld([['entwurf', 'Entwurf'], ['standard', 'Standard'], ['fein', 'Fein']], p.stufe, k => { p.stufe = k; geaendert(true); }, 'Gründlichkeit'), el('p.klein', { style: 'margin:4px' }, st[p.stufe]),
      el('h3', null, 'Startmasse'), el('div.gruppe', null, el('div.zeile', null, el('span', null, 'Anteil am Bauraum'), wert), el('div.mehr', null, el('input', { type: 'range', min: 5, max: 50, value: Math.round(100 * p.anteil), 'aria-label': 'Startmasse in Prozent des Bauraums', oninput: e => { p.anteil = e.target.value / 100; wert.textContent = text(); }, onchange: () => geaendert() }), el('p.klein', null, 'Damit sucht Myzel die Lastwege. Die endgültige Masse ergibt sich danach aus der zulässigen Spannung.'))),
      hinweisbox, el('button.knopf.blau.breit', { id: 'starten', style: 'margin-top:16px', disabled: !!fehler().length, onclick: starten }, S.ergebnis ? 'Neu berechnen' : 'Berechnen'),
      el('p.klein.mitte', { style: 'margin-top:10px' }, S.ergebnis ? 'Das vorhandene Ergebnis wird erst ersetzt, wenn die neue Rechnung gelungen ist.' : 'Die Rechnung läuft lokal und braucht je nach Teil einige Minuten bis Stunden.')];
  },
  ergebnis() {
    const e = S.ergebnis; if (!e) return [el('h2', null, 'Ergebnis'), el('p', null, 'Hier erscheint das fertige Bauteil, sobald gerechnet wurde.')];
    const n = e.nachweis.at(-1), sp = Math.max(...e.nachweis.map(x => x.max)), H = '<svg viewBox="0 0 30 30" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="15" cy="15" r="12.5"/>';
    const genau = x => zahl(x, e.grenze < 100 || (!e.bestanden && Math.round(sp) == Math.round(e.grenze)) ? 1 : 0);      // sonst stünde da „20 von 20“ und trotzdem durchgefallen
    return [el('h2', null, 'Ergebnis'), e.veraltet && el('div.hinweis.fehler', null, el('span', null, 'Die Eingaben wurden seit dieser Rechnung geändert. ', el('button', { onclick: () => geh('rechnen') }, 'Neu berechnen'))), el('div.urteil' + (e.bestanden ? '' : '.nein'), null, svg(H + (e.bestanden ? '<path d="M9.5 15.5l4 4 7.5-8.5"/>' : '<path d="M15 8.5v8M15 21v.1"/>') + '</svg>'),
      el('span', null, e.bestanden ? 'Hält' : 'Grenze überschritten', el('small', null, `Höchste Spannung ${genau(sp)} von ${genau(e.grenze)} MPa` + (e.bestanden ? '' : e.stufe == 'entwurf' ? '. Beim Entwurf ist das normal, mit Standard oder Fein weiterrechnen.' : e.stelle ? `. Die Spitze sitzt an der Bohrung ${e.stelle}. Dort hilft eine längere oder dickere Bohrung mehr als zusätzliche Masse.` : '. Mehr Startmasse oder ein größerer Bauraum helfen.')))),
      el('div.werte', null, [['Masse', ...kilo(e.masse)], ['Größte Spannung', genau(sp), 'MPa'], ['99 % liegen unter', zahl(n.p99, 0), 'MPa'], ['Verschiebung', fest(n.u, n.u < .1 ? 4 : 2), 'mm']].map(([t, w, u]) => el('div', null, el('span', null, t), el('strong', null, w, el('em', null, u))))),
      el('h3', null, 'Dateien'), el('div.laden', null, e.dateien.map(f => el('a.knopf', { href: `/api/datei?name=${encodeURIComponent(f.name)}&p=${encodeURIComponent(S.name)}&t=${encodeURIComponent(schluessel)}${f.name.endsWith('.html') ? '&zeigen=1' : ''}`, ...(f.name.endsWith('.html') ? { target: '_blank' } : { download: '' }), onclick: e => { if (S.start.eigen) { e.preventDefault(); f.name.endsWith('.html') ? sicher(hol)('zeigen', { name: f.name }) : sichern(f.name); } } }, { step: 'STEP (CAD)', stl: 'STL (Druck)', html: '3D-Bericht', inp: f.name == 'bauteil.inp' ? 'INP (CalculiX)' : `INP ${f.name.match(/_(\d+)\.inp/)?.[1] || ''}` }[f.name.split('.').pop()]))),
      el('button.knopf.breit', { style: 'margin-top:10px', onclick: sicher(() => hol('ordner', {})) }, 'Ordner öffnen'),
      el('h3', null, 'Nachweis'), el('div.gruppe', null, e.nachweis.map(x => zeile(`Netz ${zahl(x.netz, 1)} mm`, el('b', null, `${zahl(x.max, 0)} MPa`))), e.gegenprobe && zeile('Gegenprobe mit CalculiX', el('b', null, `${zahl(e.gegenprobe.max, 0)} MPa`)), zeile('Lagersitz', el('b', null, e.sitz == 'starr' ? 'starr' : 'elastisch')), zeile('Rechenzeit', el('b', null, dauer(e.dauer)))),
      n.faelle?.length > 1 && [el('h3', null, 'Lastfälle'), el('div.gruppe', null, n.faelle.map((f, i) => zeile(f.name || `Lastfall ${i + 1}`, el('b', null, `${zahl(f.max, 0)} MPa, ${fest(f.u, 2)} mm`))))]];
  },
};
const weiter = s => el('button.knopf.blau.breit', { style: 'margin-top:16px', onclick: () => geh(s) }, 'Weiter');
function einzelheiten(a) {
  const st = a.sitz == null ? 'starr' : a.sitz == 50000 ? 'buchse' : 'eigen', teil = [];
  const name = el('input.text', { value: a.name, 'aria-label': 'Name', onchange: e => { const alt = a.name, n = e.target.value.trim(); if (!n || auf().anschluesse.some(x => x !== a && x.name == n)) { e.target.value = alt; return melde('Der Name ist leer oder schon vergeben.'); } a.name = n; auf().lasten.forEach(l => l.an = l.an.map(x => x == alt ? n : x)); geaendert(true); } });
  if (a.typ == 'lager') teil.push(wahlfeld([[true, 'Drehbar'], [false, 'Fest eingespannt']], a.dreht !== false, v => { a.dreht = v; geaendert(true); }, 'Lagerart'), el('p.klein', null, a.dreht !== false ? 'Hält alle Verschiebungen, dreht frei um die Bohrungsachse.' : 'Hält Verschiebungen und Drehungen.'));
  if (a.typ != 'frei') teil.push(el('h3', null, 'Sitz'), wahlfeld([['starr', 'Starr'], ['buchse', 'Stahlbuchse'], ['eigen', 'Eigene Härte']], st, v => { if (v == 'starr') delete a.sitz; else a.sitz = v == 'buchse' ? 50000 : 10000; geaendert(true); }, 'Sitz'));
  return el('div', null, teil, el('div.gruppe', { style: 'margin-top:10px' }, zeile('Name', name), a.typ != 'frei' && st == 'eigen' && zeile('Bettung', feld(a, 'sitz', 'N/mm³', { ueber: 0, name: 'Bettung' })), zeile('Mindestwand ums Loch', feld(a, 'wand', 'mm', { min: 0, name: 'Mindestwand' })), zeile('Radius', feld(a, 'radius', 'mm', { ueber: 0, name: 'Radius' })), zeile('Länge', feld(a, 'laenge', 'mm', { ueber: 0, name: 'Länge' })), zeile('Fase', feld(a, 'fase', 'mm', { min: 0, leer: 'auto', name: 'Fase' }))));
}
const dauer = s => s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${zahl(s / 3600, 1)} h`;

/* ---------- Rechenlauf ---------- */
function laufseite() {
  const L = S.lauf, u = 2 * Math.PI * 74;
  return [el('h2', null, 'Myzel wächst'), svg(`<svg class="ring" viewBox="0 0 168 168"><circle class="g" cx="84" cy="84" r="74"/><circle class="v" id="ring" cx="84" cy="84" r="74" stroke-dasharray="${u}" stroke-dashoffset="${u * (1 - L.anteil)}"/><text x="84" y="93" id="prozent">${Math.round(100 * L.anteil)} %</text><text x="84" y="114" id="zeit">${dauer(L.t)}</text></svg>`),
    el('p.mitte', { id: 'phase' }, L.phase || 'Rechenkern startet'), el('p.klein.mitte', { id: 'warum' }, ERKLAERT[L.phase] || ''),
    el('div.gruppe', { id: 'stand', hidden: !B.liste.length }, zeile('Masse jetzt', el('b', { id: 'masse' }, masse()))), el('h3', null, 'Protokoll'), el('pre', { id: 'text' }, L.text.slice(-300).join('\n')), el('button.knopf.rot.breit', { style: 'margin-top:14px', onclick: sicher(() => hol('stopp', {})) }, 'Abbrechen')];
}
const masse = () => { const b = B.liste.at(-1); return b ? gewicht(b.masse / 1000) : ''; };
const starten = sicher(async () => { await speichern(); if (fehler().length) return geh('rechnen'); await hol('rechnen', {}); S.ergebnis = null; verfolge(); geh('rechnen'); });
function verfolge() { if (S.lauf?.zustand == 'rechnet') return; S.lauf = { projekt: S.name, zustand: 'rechnet', n: 0, anteil: 0, t: 0, text: [] }; B.leere(); B.live = true; horch(S.lauf); }
async function horch(L) {
  let aus = 0;
  while (S.lauf === L) {
    try {
      const r = await hol(`stand?ab=${L.n}`); aus = 0; L.n = r.n; L.projekt = r.projekt; const bilder = [];
      for (const z of r.zeilen) { if (z.t != null) L.t = z.t; if (z.phase) { L.phase = z.phase; L.anteil = Math.max(L.anteil, z.anteil); } if (z.text) L.text.push(z.text); if (z.vorschau?.nr) bilder.push({ ...z.vorschau, t: z.t }); if (z.fehler) L.fehler = z.fehler; }
      if (r.zeilen.length < 500) L.zustand = r.zustand;
      if (S.name == L.projekt && L.zustand == 'rechnet') {
        if ($('#ring')) { $('#ring').style.strokeDashoffset = 2 * Math.PI * 74 * (1 - L.anteil); $('#prozent').textContent = `${Math.round(100 * L.anteil)} %`; $('#zeit').textContent = dauer(L.t); $('#phase').textContent = L.phase || 'Rechenkern startet'; $('#warum').textContent = ERKLAERT[L.phase] || ''; const p = $('#text'), unten = p.scrollTop + p.clientHeight > p.scrollHeight - 20; if (r.zeilen.length) { p.textContent = L.text.slice(-300).join('\n'); if (unten) p.scrollTop = 1e9; } }
      }
      if (S.name == L.projekt && bilder.length) { if (B.dazu(bilder)) szene(); if ($('#masse')) { $('#masse').textContent = masse(); $('#stand').hidden = false; } }
      if (L.zustand != 'rechnet') { fertig(L); return; }
    } catch (e) { if (++aus == 5) melde(e.message); }
    await new Promise(f => setTimeout(f, 350));
  }
}
async function fertig(L) {
  if (S.name != L.projekt) return melde(L.zustand == 'fertig' ? `${L.projekt}: Rechnung fertig.` : `${L.projekt}: ${L.fehler || 'abgebrochen'}`);
  const e = (await hol('ergebnis', undefined, L.projekt)).ergebnis; if (S.name != L.projekt) return; S.ergebnis = e;
  if (L.zustand == 'fertig') { await ergebnisLaden(); if (S.name == L.projekt) geh('ergebnis'); return; }
  B.leere(); A.setze('form', null); geh('rechnen'); if (L.zustand == 'fehler') melde(L.fehler); if (e) { await ergebnisLaden(); await verlaufLaden(); }
}
async function verlaufLaden() { const n = S.name, r = await hol('verlauf'); if (S.name == n && !B.liste.length) { B.dazu(r.bilder); szene(); } }
async function ergebnisLaden() { A.setze('form', null); if (!S.ergebnis) return; const n = S.name, d = await hol('ergebnisnetz'); if (S.name != n || !S.ergebnis) return; A.smax = S.ergebnis.grenze; A.netz('spannung', d, { farbe: METALL }); const { s, ...o } = d; A.netz('form', o, { farbe: METALL }); S.zeig.spannung ??= true; }

/* ---------- 3D ---------- */
function szene() {
  if (!S.P) return;
  const in3 = S.schritt, rechnet = S.lauf?.zustand == 'rechnet' && S.lauf.projekt == S.name, fertigTeil = !!S.ergebnis && in3 == 'ergebnis', waechst = rechnet && in3 == 'rechnen', leiste = B.liste.length > 0 && (waechst || (fertigTeil && !!S.zeig.aufbau)), form = fertigTeil || leiste;
  B.sichtbar(leiste, waechst); rand(); if (leiste && (B.live || !A.teile.has('bau'))) B.zeige(B.live ? B.liste.length - 1 : Math.max(0, B.i)); A.zeige('bau', leiste); A.zeige('weg', leiste && B.farbig);
  A.zeige('raum', !form); A.zeige('hauch', form && S.zeig.bauraum && (!fertigTeil || leiste)); A.zeige('kanten', S.zeig.bauraum && (!fertigTeil || leiste));
  A.zeige('form', fertigTeil && !leiste && !S.zeig.spannung); A.zeige('spannung', fertigTeil && !leiste && S.zeig.spannung);
  const an = auf().anschluesse, zyl = a => Ansicht.zylinder(a.mitte, einheit(a.achse), a.radius * .985, a.laenge * 1.02, a.halblaenge ? { l: a.halblaenge, d: a.richtung } : null), z = S.zeig.lasten && !fertigTeil;
  A.koerper('lager', z ? an.filter(a => a.typ == 'lager').map(zyl) : [], BLAU, .92); A.koerper('last', z ? an.filter(a => a.typ == 'last').map(zyl) : [], ORANGE, .92);
  const offen = in3 == 'anschluesse' ? S.P.bohrungen.filter(b => !anschlussZu(b) || anschlussZu(b).typ == 'frei') : [];
  A.koerper('offen', offen.map(b => zyl({ ...b, radius: b.radius * 1.005 })), GRAU, .55);
  const w = in3 == 'anschluesse' && S.wahl != null ? S.P.bohrungen[S.wahl] : null; A.koerper('gewaehlt', w ? [Ansicht.zylinder(w.mitte, w.achse, w.radius + .012 * A.g, w.laenge + .02 * A.g, w.halblaenge ? { l: w.halblaenge, d: w.richtung } : null)] : [], [.2, .78, .35], .35);
  const P = [], schild = [], g = A.g, fmax = Math.max(1e-9, ...auf().lasten.map(l => Math.hypot(...l.kraft)));
  if (z) for (const l of auf().lasten) {
    const F = Math.hypot(...l.kraft), M = Math.hypot(...(l.moment || [0, 0, 0]));
    if (F > 0) { const e = einheit(l.kraft), lang = g * (.12 + .14 * F / fmax); P.push(Ansicht.pfeil(l.punkt, l.punkt.map((x, k) => x + lang * e[k]), g * .0062)); schild.push({ p: l.punkt.map((x, k) => x + (lang + .03 * g) * e[k]), text: `${zahl(F, 0)} N`, art: 'last' }); }
    if (M > 0) P.push(Ansicht.ring(l.punkt, einheit(l.moment), g * .07, g * .005));
  }
  A.koerper('pfeile', P, ORANGE);
  if (z && (in3 == 'anschluesse' || in3 == 'lasten')) an.filter(a => a.typ != 'frei').forEach(a => schild.push({ p: a.mitte.map((x, k) => x + a.achse[k] * (a.laenge / 2 + .02 * g)), text: a.name, art: a.typ }));
  if (!fertigTeil) { const [lo, hi] = A.box, o = lo.map((x, k) => x - .06 * g), farb = [[.90, .25, .22], [.20, .65, .30], [.10, .45, .90]]; [0, 1, 2].forEach(k => { const e = [0, 0, 0]; e[k] = 1; A.koerper('achse' + k, [Ansicht.pfeil(o, o.map((x, i) => x + .11 * g * e[i]), .0028 * g)], farb[k]); schild.push({ p: o.map((x, i) => x + .135 * g * e[i]), text: 'XYZ'[k], art: 'achse' }); }); } else [0, 1, 2].forEach(k => A.setze('achse' + k, null));
  A.beschrifte(schild);
  A.waehlbar = in3 == 'anschluesse' ? S.P.bohrungen : [];
  $('#skala').hidden = !(fertigTeil && !leiste && S.zeig.spannung); if (fertigTeil) $('#skala').replaceChildren(el('i'), el('div', null, ...[1, .75, .5, .25, 0].map(q => el('span', null, `${zahl(q * S.ergebnis.grenze, 0)}${q == 1 ? ' MPa' : ''}`))));
  blickMalen(leiste);
}
const einheit = v => { const l = Math.hypot(...v) || 1; return v.map(x => x / l); };
function blickMalen(leiste) {
  const fertigTeil = S.schritt == 'ergebnis' && S.ergebnis, k = (t, an, f) => el('button', { 'aria-pressed': an == null ? null : String(an), onclick: f }, t);
  $('#blick').replaceChildren(...[...['X', 'Y', 'Z'].map(r => k(r, null, () => A.richtung(r))), k('Schräg', null, () => A.richtung('iso')), k('Einpassen', null, () => A.mitte()), leiste && k('Änderungen', B.farbig, () => { B.faerbe(!B.farbig); szene(); }), fertigTeil && B.liste.length > 0 && k('Aufbau', !!S.zeig.aufbau, () => { S.zeig.aufbau = !S.zeig.aufbau; if (S.zeig.aufbau) B.i = -1; szene(); if (S.zeig.aufbau) B.spiele(); }),
    fertigTeil && !leiste ? k('Spannung', !!S.zeig.spannung, () => { S.zeig.spannung = !S.zeig.spannung; szene(); }) : k('Bauraum', S.zeig.bauraum, () => { S.zeig.bauraum = !S.zeig.bauraum; szene(); })].filter(Boolean));
}
function rand() { const schmal = innerWidth <= 760; A.rand = schmal ? { l: 0, r: 0, o: 158, u: innerHeight * .52 + (S.P && !B.kasten.hidden ? 100 : 8) } : { l: S.P ? 400 : 0, r: 20, o: 70, u: S.P && !B.kasten.hidden ? 150 : 70 }; A.neu(); }

/* ---------- Rahmen ---------- */
function schritteMalen() {
  const an = auf().anschluesse, gut = { bauraum: true, anschluesse: an.length > 0, lasten: auf().lasten.length > 0, werkstoff: true };
  $('#schritte').replaceChildren(...SCHRITTE.map(([k, t]) => el('button', { role: 'tab', id: 'tab-' + k, 'aria-selected': String(k == S.schritt), disabled: k == 'ergebnis' && !S.ergebnis, onclick: () => geh(k) }, t, k in gut && el('i.' + (fehler(k).length ? 'offen' : gut[k] ? 'gut' : 'leer'), { title: fehler(k).length ? 'noch offen' : '' }))));
  const L = S.lauf?.zustand == 'rechnet' && S.lauf.projekt == S.name; $('#los').textContent = L ? 'Rechnet …' : 'Berechnen'; $('#los').onclick = L ? () => geh('rechnen') : () => fehler().length ? (geh(fehler()[0].schritt), melde(fehler()[0].text)) : geh('rechnen');
}
let gemalt;
function male() {
  const t = $('#tafel'), y = t.scrollTop, stellen = () => [...t.querySelectorAll('input,select,button,a')], alt = document.activeElement, nr = gemalt == S.schritt ? stellen().indexOf(alt) : -1;
  t.replaceChildren(...SEITEN[S.schritt]().flat(9).filter(Boolean)); t.scrollTop = y; schritteMalen(); hinweiseMalen(); gemalt = S.schritt;
  const neu = nr < 0 ? null : stellen()[nr]; if (neu?.tagName == alt.tagName) neu.focus({ preventScroll: true });      // wer mit der Tabulatortaste arbeitet, bleibt an seiner Stelle
}
function geh(s) { S.schritt = s; $('#tafel').scrollTop = 0; male(); szene(); const p = $('#text'); if (p) p.scrollTop = 1e9; }

function aufmachen(d) {
  $('#meldung').hidden = true;
  S.name = d.name; S.P = d.projekt; S.meldungen = d.meldungen; S.ergebnis = d.ergebnis; S.wahl = null; S.zeig = { bauraum: true, lasten: true };
  for (const a of auf().anschluesse) if (a.bohrung == null) { const i = S.P.bohrungen.findIndex((b, i) => passt(a, b) && !auf().anschluesse.some(x => x.bohrung === i)); if (i >= 0) a.bohrung = i; }
  document.body.classList.remove('leer'); $('.marke span').textContent = d.name; document.title = `${d.name} | Myzel`;
  for (const k of [...A.teile.keys()]) A.setze(k, null);
  const V = zerlege(d.netz.p, Float32Array), I = zerlege(d.netz.i, Uint32Array), h = kantig(V, I);
  let v = 0; for (let i = 0; i < I.length; i += 3) { const [a, b, c] = [I[i] * 3, I[i + 1] * 3, I[i + 2] * 3]; v += V[a] * (V[b + 1] * V[c + 2] - V[b + 2] * V[c + 1]) - V[a + 1] * (V[b] * V[c + 2] - V[b + 2] * V[c]) + V[a + 2] * (V[b] * V[c + 1] - V[b + 1] * V[c]); }
  S.volumen = Math.abs(v) / 6;
  A.setze('raum', { P: h.P, Q: h.Q, farbe: [.80, .84, .90], deckt: .30 }); A.setze('hauch', { P: h.P, Q: h.Q, farbe: [.72, .75, .80], deckt: .10 }); A.setze('kanten', { P: h.L, Q: h.L, farbe: [.45, .48, .54], deckt: .55, linien: true });
  A.einpassen(V); A.richtung('iso'); B.leere(); rand();
  if (d.rechnet) { S.lauf = null; verfolge(); } else if (S.ergebnis) verlaufLaden().catch(() => 0);
  if (S.ergebnis) sicher(async () => { await ergebnisLaden(); szene(); })();
  geh(d.rechnet ? 'rechnen' : S.ergebnis ? 'ergebnis' : 'bauraum');
}
async function heim() {
  if (S.P) await speichern(); S.P = S.name = null; B.leere(); B.sichtbar(false); document.body.classList.add('leer'); $('.marke span').textContent = 'Myzel'; document.title = 'Myzel'; $('#skala').hidden = true;
  for (const k of [...A.teile.keys()]) A.setze(k, null); A.beschrifte([]); A.waehlbar = [];
  S.start = await hol('start');
  $('#projekte').replaceChildren(...(S.start.projekte.length ? [el('h3', null, 'Projekte'), el('div.gruppe', null, S.start.projekte.map(p => el('button.zeile.wahl', { onclick: sicher(async () => aufmachen(await hol('oeffnen', { name: p.name }))) }, el('span', null, p.name, el('small', null, new Date(p.zeit * 1000).toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' }))), p.name == S.start.rechnet ? el('b', null, 'rechnet …') : p.masse && el('b', null, gewicht(p.masse)))))] : []));
}
// Im eigenen Fenster öffnet Myzel die Dateidialoge des Systems. Die bleiben beliebig lange offen, darum wird nachgefragt statt gewartet
async function dialog(was) { const { nr } = await hol('dialog', was); for (;;) { const r = await hol(`dialog?nr=${nr}`); if (r.fehler) throw new Error(r.fehler); if (r.fertig) return r.wert; } }
const waehlen = sicher(async () => { const d = await dialog({ art: 'bauraum' }); if (d) aufmachen(d); });
const sichern = sicher(async name => { const p = await dialog({ art: 'sichern', name }); if (p) melde(`Gesichert: ${p}`); });
const laden = sicher(async f => { if (!f) return; if (!/\.(stp|step|stl)$/i.test(f.name)) throw new Error('Bitte eine STEP- oder STL-Datei wählen.'); if (S.P) await speichern(); aufmachen(await hol(`bauraum?name=${encodeURIComponent(f.name)}`, f)); });

(async () => {
  A = new Ansicht($('#bild'), $('#schilder'), () => melde('Die 3D-Ansicht startet auf diesem Rechner nicht. Alles andere funktioniert, das Ergebnis lässt sich als STEP und STL sichern.'));
  B = new Aufbau($('#aufbau'), A, nr => hol(`bild?nr=${nr}`), () => 0);
  addEventListener('keydown', e => { if (e.key == ' ' && !B.kasten.hidden && !e.target.closest?.('input:not(#stelle),select,button,summary,label')) { e.preventDefault(); B.t.spiel.click(); } });
  A.klick = i => { if (i < 0 || S.schritt != 'anschluesse') return; S.wahl = i; male(); szene(); $('.zeile.an')?.scrollIntoView({ block: 'nearest' }); };
  $('#heim').onclick = sicher(heim); $('#beispiel').onclick = sicher(async () => aufmachen(await hol('beispiel', {})));
  $('#datei').onclick = e => { if (S.start?.eigen) { e.preventDefault(); waehlen(); } };
  $('#datei').onchange = e => { laden(e.target.files[0]); e.target.value = ''; };
  $('#ablage').onkeydown = e => { if (e.key == 'Enter' || e.key == ' ') { e.preventDefault(); $('#datei').click(); } };
  addEventListener('dragover', e => { e.preventDefault(); $('#ablage').classList.add('drauf'); }); addEventListener('dragleave', e => { if (!e.relatedTarget) $('#ablage').classList.remove('drauf'); });
  addEventListener('drop', e => { e.preventDefault(); $('#ablage').classList.remove('drauf'); laden(e.dataTransfer.files[0]); });
  addEventListener('resize', rand); addEventListener('pagehide', () => { if (S.P) navigator.sendBeacon(`/api/projekt?p=${encodeURIComponent(S.name)}&t=${encodeURIComponent(schluessel)}`, JSON.stringify(S.P)); });
  setInterval(() => hol('puls', {}).catch(() => 0), 60000);
  await sicher(heim)();
  if (S.start?.rechnet) aufmachen(await hol('oeffnen', { name: S.start.rechnet }));
  window.myzel = { S, A, B };
})();
