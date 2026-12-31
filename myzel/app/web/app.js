// Urheber: Tristan Glas, © 2026
import { Ansicht, kantig, zerlege } from './ansicht.js';
import { Aufbau } from './aufbau.js';
import { Herstellen } from './herstellen.js';
import { Kosten } from './kosten.js';
import { BAURAUM, ausWinkel, ausX, ausZ, gedreht, heraus, hinein, rund, zuWinkel } from './kos.js';
import { Messen } from './mess.js';
import { Stoffe, abweichung, benenne, rechneZul, uebernimm } from './stoffe.js';
import { ablage, el, glatt, haken, herunter, kopf, kreuz, lies, merkeFeld, mit, pfeil, svg, teil, zahl, zeile } from './teile.js';

const $ = s => document.querySelector(s), schluessel = location.hash.slice(1) || sessionStorage.getItem('myzel') || '';
sessionStorage.setItem('myzel', schluessel);
history.replaceState(null, '', location.pathname);

const fest = (x, n) => Number(x).toLocaleString('de-DE', { maximumFractionDigits: n, minimumFractionDigits: n });
// Kleine Teile in Gramm, sonst stünde da 0,001 kg
const kilo = x => { const [v, e] = x >= .1 ? [x, 'kg'] : [1000 * x, 'g'], n = Math.min(3, Math.max(0, (e == 'kg' ? 3 : 2) - Math.floor(Math.log10(Math.max(v, 1e-9))))); return [fest(v, n), e]; }, gewicht = x => kilo(x).join(' ');

async function hol(weg, inhalt, projekt = S.name) {
  let r;
  try { r = await fetch('/api/' + weg, { method: inhalt === undefined ? 'GET' : 'POST', headers: { 'X-Myzel': schluessel, 'X-Projekt': encodeURIComponent(projekt || '') }, body: inhalt === undefined || inhalt instanceof Blob ? inhalt : JSON.stringify(inhalt) }); }
  catch { throw new Error('Myzel antwortet nicht. Ist das Programm noch offen?'); }
  const d = await r.json(); if (!r.ok) throw new Error(d.fehler || 'Unbekannter Fehler'); return d;
}
let meldeuhr;
// Ein offenes Blatt liegt über allem anderen, die Meldung muss mit hinein. knopf: { text, tu }, zum Beispiel Rückgängig
function melde(t, knopf) { const m = $('#meldung'), wo = $('dialog[open]:not(.geht)') || document.body; if (m.parentNode != wo) wo.append(m); m.replaceChildren(t, ...(knopf ? [el('button', { onclick: () => { m.hidden = true; knopf.tu(); } }, knopf.text)] : [])); m.hidden = true; m.offsetWidth; m.hidden = false; clearTimeout(meldeuhr); meldeuhr = setTimeout(() => m.hidden = true, knopf ? 9000 : 6000); }
const sicher = f => async (...a) => { document.body.classList.add('arbeitet'); try { return await f(...a); } catch (e) { console.error(e); melde(e.message); } finally { document.body.classList.remove('arbeitet'); } };

const S = { start: null, name: null, P: null, schritt: 'bauraum', wahl: null, meldungen: [], ergebnis: null, lauf: null, zeig: { bauraum: true, lasten: true } };
const SCHRITTE = [['bauraum', 'Bauraum'], ['anschluesse', 'Anschlüsse'], ['lasten', 'Lasten'], ['werkstoff', 'Werkstoff'], ['fertigung', 'Fertigung'], ['rechnen', 'Rechnen'], ['ergebnis', 'Ergebnis'], ['kosten', 'Kosten'], ['herstellung', 'Herstellung']];
const NACH = ['ergebnis', 'kosten', 'herstellung'];      // Seiten, die erst mit dem fertigen Teil aufgehen
const dunkel = matchMedia('(prefers-color-scheme: dark)'), BLAU = () => dunkel.matches ? [.27, .49, .86] : [.05, .25, .56], ORANGE = [.88, .40, .08], GRAU = [.60, .62, .66], METALL = [.70, .73, .78], ACHSFARBE = [[.90, .25, .22], [.20, .65, .30], [.10, .45, .90]];
let A, B, W, K, V, H;

/* ---------- Eingabebausteine ---------- */
function feld(o, k, einheit, wie = {}) {
  const i = el('input', { type: 'text', inputMode: 'decimal', value: o[k] == null ? '' : glatt(o[k]), 'aria-label': wie.name || k, placeholder: wie.leer || '' });
  i.onchange = () => {
    const v = lies(i.value, wie.tausender || einheit == 'MPa' || einheit == 'N/mm³'), leer = i.value.trim() === '';
    if (leer && 'leer' in wie) { delete o[k]; i.classList.remove('falsch'); if (k == 'sigma_w') wie.nach?.(); return geaendert(wie.neu); }
    const gut = Number.isFinite(v) && (wie.min == null || v >= wie.min) && (wie.ueber == null || v > wie.ueber) && (wie.max == null || v <= wie.max);
    i.classList.toggle('falsch', !gut);
    if (!gut) return melde(`${wie.name || 'Der Wert'}: Bitte eine passende Zahl eintragen.`);
    o[k] = v; i.value = glatt(v); wie.nach?.(v); geaendert(wie.neu);
  };
  i.onfocus = () => i.select();
  return el('label.zahl', null, i, el('em', null, einheit));
}
function vektor(v, namen, wie = {}) {
  return el('div.drei', null, namen.map((n, k) => {
    const i = el('input.text', { type: 'text', inputMode: 'decimal', value: glatt(v[k]), 'aria-label': `${wie.name || ''} ${n}`.trim() });
    i.onfocus = () => i.select();
    i.onchange = () => { const x = lies(i.value, wie.name == 'Kraft' || wie.name == 'Moment'); i.classList.toggle('falsch', !Number.isFinite(x)); if (!Number.isFinite(x)) return melde(`${wie.name || 'Der Wert'} ${n}: Bitte eine Zahl eintragen.`); v[k] = x; i.value = glatt(x); wie.nach?.(); geaendert(wie.neu); };
    return el('label', null, el('span', null, n), i);
  }));
}
function wahlfeld(paare, wert, nimm, name) {
  const i = Math.max(0, paare.findIndex(([k]) => k === wert));
  return el('div.wahlfeld' + (paare.some(([k]) => k === wert) ? '' : '.offen') + (paare.length > 3 && paare.reduce((s, [, t]) => s + t.length, 0) > 26 ? '.eng' : ''), { role: 'group', 'aria-label': name, 'data-spur': i, style: `--n:${paare.length};--i:${i}` }, paare.map(([k, t]) => el('button', { type: 'button', 'aria-pressed': String(k === wert), onclick: () => { if (k !== wert) tipp(); nimm(k); } }, el('span', null, t))));
}
const schalter = (an, nimm, name) => el('input.schalter', { type: 'checkbox', checked: an, 'aria-label': name, role: 'switch', 'data-spur': +an, onchange: e => { tipp(); nimm(e.target.checked); } });
const auswahl = (paare, wert, nimm, name) => el('select', { 'aria-label': name, onchange: e => nimm(paare[e.target.selectedIndex][0]) }, paare.map(([k, t]) => el('option', { selected: k === wert }, t)));
// Seiten werden bei jeder Änderung neu gebaut. Damit Schieber und Schalter trotzdem gleiten, starten sie dort, wo sie vorher standen
const spuren = new Map();
function gleite(t) {
  const n = {}, los = [];
  for (const e of t.querySelectorAll('[data-spur]')) {
    const name = e.getAttribute('aria-label'), k = `${S.name} ${S.schritt} ${name} ${n[name] = (n[name] || 0) + 1}`, neu = +e.dataset.spur, alt = spuren.get(k); spuren.set(k, neu);
    if (alt == null || alt == neu) continue; const setze = e.type == 'checkbox' ? x => e.checked = !!x : x => e.style.setProperty('--i', x); setze(alt); los.push(() => setze(neu));
  }
  if (los.length) { t.getBoundingClientRect(); getComputedStyle(t.querySelector('[data-spur]')).opacity; requestAnimationFrame(() => los.forEach(f => f())); }
}
// Auf dem Trackpad eines Macs spürt man das Einrasten
const tipp = () => { if (S.start?.mac) hol('haptik', {}).catch(() => 0); };
const SIGN = { gut: '<path d="M6.3 10.3l2.6 2.6 4.9-5.5"/>', offen: '<path d="M10 6v5M10 13.9v.1"/>', nein: '<path d="M7.3 7.3l5.4 5.4M12.7 7.3l-5.4 5.4"/>', ohne: '<path d="M6.9 10h6.2"/>' };
const zeichen = art => svg(`<svg class="zeichen ${art}" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="8.5"/>${SIGN[art]}</svg>`);

/* ---------- Anschlüsse ---------- */
const auf = () => S.P.aufgabe;
// Die Bohrung steht als Nummer dabei. Nur Aufgaben von früher müssen noch über die Lage zugeordnet werden
function passt(a, b) { const d = a.mitte.map((x, k) => x - b.mitte[k]), z = d.reduce((s, x, k) => s + x * b.achse[k], 0), quer = Math.sqrt(Math.max(0, d.reduce((s, x) => s + x * x, 0) - z * z)); return quer < .5 * b.radius && Math.abs(z) < .5 * b.laenge && Math.abs(a.radius / b.radius - 1) < .1; }
const anschlussZu = b => { const nr = S.P.bohrungen.indexOf(b); return auf().anschluesse.find(a => a.bohrung === nr); };
const bohrungZu = a => S.P.bohrungen.find(b => anschlussZu(b) === a);
// Flächen des Bauraums: ganz oder als Kreis um den angeklickten Punkt. S.fw ist die gerade gewählte, als { a } schon gesetzt, sonst { neu }
const flaechen = () => auf().anschluesse.filter(a => a.form == 'flaeche'), gebietVon = a => S.flaechen[a.flaeche];
const wohin = n => { const k = n.map(Math.abs), i = k.indexOf(Math.max(...k)); return k[i] > .999 ? `zeigt nach ${n[i] > 0 ? '+' : '−'}${'XYZ'[i]}` : 'schräg'; };
const cm2 = x => x < 100 ? `${zahl(x, 0)} mm²` : `${zahl(x / 100, x < 1e4 ? 1 : 0)} cm²`, flaechentext = g => `${g.eben ? 'Ebene Fläche, ' + wohin(g.achse) : 'Gewölbte Fläche'}, ${cm2(g.flaeche)}`;
const flaecheBei = t => flaechen().filter(a => a.flaeche == t.id && (!a.radius || Math.hypot(...a.mitte.map((x, k) => x - t.p[k])) < a.radius)).sort((a, b) => (a.radius || 1e9) - (b.radius || 1e9))[0];
function flaecheGewaehlt(t) {
  const drin = flaecheBei(t);
  S.wahl = null; S.fw = drin ? { a: drin } : { neu: t }; frisch = true;
}
const TYPNAME = { lager: 'Lager', last: 'Last', frei: 'Bohrung', behalten: 'Fläche', sperre: 'Freiraum' }, auflage = kante => Math.max(2, Math.min(5, Math.round(kante / 12)));
function flaecheAnlegen(t, typ) {
  const g = S.flaechen[t.id], n = x => +x.toFixed(4), kante = Math.sqrt(g.flaeche);
  const a = { name: freierName(TYPNAME[typ]), typ, form: 'flaeche', flaeche: t.id, mitte: t.p.map(n), achse: t.n.map(x => +x.toFixed(6)), schwerpunkt: g.mitte, radius: null, wand: typ == 'sperre' ? 5 : auflage(kante) };
  auf().anschluesse.push(a); S.fw = { a }; if (typ == 'last') lastDazu(a); lastpunkte(); geaendert(true);
}
const FLAECHENTYP = [['aus', 'Aus'], ['lager', 'Lager'], ['last', 'Last'], ['behalten', 'Behalten'], ['sperre', 'Freihalten']];
function flaecheTyp(a, typ) {
  if (typ == 'aus') S.fw = { neu: { id: a.flaeche, p: a.mitte, n: a.achse } };
  typSetzen(null, a, typ);
}
// Gefüllte Löcher: gehören zum Bauraum, dort darf Material entstehen
const fuellung = b => (auf().sperrzonen_loeschen || []).find(l => l.bohrung === S.P.bohrungen.indexOf(b));
const kreisVor = a => Math.max(1, Math.round(Math.min(.3 * Math.sqrt(gebietVon(a)?.flaeche || 1e4), .12 * A.g)));
function freierName(b) { const n = auf().anschluesse.map(a => a.name); let i = 1; while (n.includes(`${b} ${i}`)) i++; return `${b} ${i}`; }
function anlegen(b, typ) {
  const a = { name: freierName({ lager: 'Lager', last: 'Last', frei: 'Bohrung' }[typ]), typ, mitte: [...b.mitte], achse: [...b.achse], bohrung: S.P.bohrungen.indexOf(b), radius: b.radius, laenge: b.laenge, wand: typ == 'frei' ? 0 : null };
  if (b.halblaenge) { a.halblaenge = b.halblaenge; a.richtung = [...b.richtung]; }
  if (typ != 'frei') a.sitz = 50000;
  auf().anschluesse.push(a); return a;
}
function umbenannt(alt, neu) { for (const l of auf().lasten) l.an = l.an.map(n => n == alt ? neu : n); for (const { aus } of systeme()) for (const k of ['name', 'von', 'nach']) if (aus[k] == alt) aus[k] = neu; }
function typSetzen(b, a, typ) {
  if (b) {
    const rest = (auf().sperrzonen_loeschen || []).filter(l => l !== fuellung(b));
    if (typ == 'zu') rest.push({ mitte: [...b.mitte], achse: [...b.achse], radius: b.radius, bohrung: S.P.bohrungen.indexOf(b) });
    if (rest.length) auf().sperrzonen_loeschen = rest; else delete auf().sperrzonen_loeschen;
  }
  if (typ == 'zu') { if (!a) { geaendert(true); return; } typ = 'aus'; }
  if (typ == 'aus') { auf().anschluesse = auf().anschluesse.filter(x => x !== a); auf().lasten.forEach(l => l.an = l.an.filter(n => n != a.name)); }
  else if (!a) a = anlegen(b, typ);
  else {
    const vor = a.typ, w = TYPNAME; a.typ = typ;
    if (a.name.startsWith(w[vor] + ' ')) { const alt = a.name; a.name = ''; a.name = freierName(w[typ]); umbenannt(alt, a.name); }
    if (vor == 'last' && typ != 'last') auf().lasten.forEach(l => l.an = l.an.filter(n => n != a.name));
    if (typ == 'frei') { delete a.sitz; a.wand = 0; } else if (vor == 'frei') { a.sitz = 50000; a.wand ||= null; }
    if (typ == 'sperre' && vor != 'sperre') a.wand = 5; else if (vor == 'sperre' && typ != 'sperre') a.wand = auflage(Math.sqrt(gebietVon(a)?.flaeche || 1e4));      // hier Abstand, dort Dicke
  }
  if (typ == 'last') lastDazu(a);
  lastpunkte(); geaendert(true);
}
function lastDazu(a) {
  if (!auf().lasten.length) neueLast(); else for (const l of auf().lasten) if (l.auto && !l.an.includes(a.name)) l.an.push(a.name);
  for (const l of auf().lasten) if (l.an.includes(a.name)) koppeln(l);
}
// Hängt eine Last nur an Flächen, verteilt sie sich dort, bis jemand etwas anderes wählt
const anFlaeche = l => lastBohrungen().some(a => a.form == 'flaeche' && l.an.includes(a.name));
function koppeln(l) { if (!l.kopplung && l.an.length && lastBohrungen().filter(a => l.an.includes(a.name)).every(a => a.form == 'flaeche')) l.kopplung = 'verteilt'; }
const KOPPLUNG = [['Über den Sitz:', 'Die Kraft geht durch den Sitz der Bohrung ins Teil.'], ['Verteilt:', 'Die Stelle darf sich verformen. Passt für Druck und weiche Gegenstücke.'], ['Kinematisch:', 'Die Stelle bleibt in sich starr. Passt, wenn ein steifes Teil angeschraubt ist.']];
function kopplung(l) {
  const F = anFlaeche(l), wahl = [...(F ? [] : [['sitz', 'Über den Sitz']]), ['verteilt', 'Verteilt'], ['starr', 'Kinematisch']], k = l.kopplung || (F ? 'starr' : 'sitz');
  return zeile(mit('Kopplung', ...KOPPLUNG.slice(F ? 1 : 0)), auswahl(wahl, k, v => { if (v == 'sitz') delete l.kopplung; else l.kopplung = v; geaendert(true); }, 'Kopplung der Last'));
}
// Ein Klick im Bild für einen Lastfall: S.ziel ist der Lastfall, S.art sagt, was der Klick tut (ausrichten, koppeln, punkt)
const zielt = (l, art) => S.ziel == l && S.art == art;
function ziele(l, art) { if (zielt(l, art)) S.ziel = null; else { S.ziel = l; S.art = art; } male(); szene(); }
const klickzeile = (l, art, text) => el('button.zeile.wahl.tat' + (zielt(l, art) ? '.an' : ''), { 'aria-pressed': String(zielt(l, art)), onclick: () => ziele(l, art) }, el('span', null, zielt(l, art) ? 'Jetzt im Bild anklicken …' : text));
// Eine Fläche, an der keine Last mehr hängt, verschwindet wieder. Ein eingestellter Kreis bleibt stehen
function entkoppeln(l, a) {
  l.an = l.an.filter(n => n != a.name);
  if (a.form == 'flaeche' && !a.radius && !auf().lasten.some(q => q.an.includes(a.name))) auf().anschluesse = auf().anschluesse.filter(q => q !== a);
}
// Angeklickte Bohrung b oder Fläche t an diese eine Last hängen, ein zweiter Klick löst sie wieder
function koppleAn(l, b, t) {
  let a = b ? anschlussZu(b) : flaecheBei(t); if (a && ['lager', 'sperre'].includes(a.typ)) { melde(`„${a.name}“ ist schon ${a.typ == 'lager' ? 'ein Lager' : 'als Freiraum gesperrt'}. Ändern geht unter „Anschlüsse“.`); return false; }
  const vor = auf().lasten.map(q => [q, [...q.an]]);
  if (a?.typ == 'last' && l.an.includes(a.name)) entkoppeln(l, a);
  else {
    if (a?.typ != 'last') { if (b) typSetzen(b, a, 'last'); else if (a) flaecheTyp(a, 'last'); else flaecheAnlegen(t, 'last'); a = b ? anschlussZu(b) : flaecheBei(t); }
    for (const [q, an] of vor) if (q !== l) q.an = an;      // andere Lastfälle behalten ihre Stellen
    if (!l.an.includes(a.name)) l.an.push(a.name); koppeln(l);
  }
  S.fw = null; S.wahl = null; lastpunkte(); return true;
}
// Punkte am Rand einer Stelle, zu denen die Kopplung im Bild Striche zieht
const raender = new WeakMap();
function randpunkte(a) {
  if (a.radius) { const [x, y] = ausZ(einheit(a.achse)); return [...Array(8)].map((_, i) => { const w = i * Math.PI / 4; return a.mitte.map((m, k) => m + a.radius * (Math.cos(w) * x[k] + Math.sin(w) * y[k])); }); }
  const g = gebietVon(a); if (!g) return [a.mitte]; if (raender.has(g)) return raender.get(g);
  const V = A.gebiet(a.flaeche, 0).V, st = Math.max(1, Math.floor(V.length / 3 / 600)), P = []; for (let i = 0; i < V.length; i += 3 * st) P.push(V.slice(i, i + 3));
  const weit = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]), aus = [], d = P.map(p => weit(p, g.mitte)); let j = d.indexOf(Math.max(...d)); d.fill(1 / 0);
  while (aus.length < 10 && d[j] > 1e-6) { aus.push(P[j]); P.forEach((p, i) => d[i] = Math.min(d[i], weit(p, P[j]))); j = d.indexOf(Math.max(...d)); }
  raender.set(g, aus); return aus;
}
const lastBohrungen = () => auf().anschluesse.filter(a => a.typ == 'last');
const mitteAnschluss = a => a.form == 'flaeche' && !a.radius && a.schwerpunkt || a.mitte;
function mitteVon(namen) { const q = lastBohrungen().filter(a => namen.includes(a.name)); return q.length ? [0, 1, 2].map(k => +(q.reduce((s, a) => s + mitteAnschluss(a)[k], 0) / q.length).toFixed(4)) : null; }
function lastpunkte() { for (const l of auf().lasten) if (l.auto) l.punkt = mitteVon(l.an) || l.punkt; systeme().forEach(richteSystem); }
// Kräfte an derselben Stelle, die in Wirklichkeit zugleich wirken, gehören in einen Lastfall. Verschiedene Angriffspunkte geben ein Moment dazu
const zugleich = () => { const [a, ...r] = auf().lasten; return r.length > 0 && r.every(l => ['R', 'spiele'].every(k => l[k] == a[k]) && [...l.an].sort().join('\n') == [...a.an].sort().join('\n')); };
function fasseZusammen() {
  tipp(); const [a, ...r] = auf().lasten, M = [...(a.moment || [0, 0, 0])];
  for (const l of r) { const d = l.punkt.map((x, k) => x - a.punkt[k]), F = l.kraft, m = l.moment || [0, 0, 0]; [0, 1, 2].forEach(k => { const i = (k + 1) % 3, j = (k + 2) % 3; M[k] += m[k] + d[i] * F[j] - d[j] * F[i]; a.kraft[k] += F[k]; }); }
  a.moment = M; auf().lasten = [a]; weisen.set(a, 'anteile'); geaendert(true);
}
function neueLast() { delete S.P.nacheinander; const an = lastBohrungen().map(a => a.name); let i = 1; while (auf().lasten.some(l => l.name == `Lastfall ${i}`)) i++; auf().lasten.push({ name: `Lastfall ${i}`, punkt: mitteVon(an) || [0, 0, 0], auto: true, kraft: [0, 0, 0], moment: [0, 0, 0], an, gewicht: 1, nachweis: true }); koppeln(auf().lasten.at(-1)); }

/* ---------- Speichern ---------- */
let uhr, schreibt = Promise.resolve();
// Neu zeichnen erst, wenn die Maustaste oben ist: sonst verschwindet der Knopf unter dem Zeiger, bevor der Klick zählt
let unten = false, steht = false;
addEventListener('pointerdown', () => unten = true, true); for (const n of ['pointerup', 'pointercancel', 'blur']) addEventListener(n, () => setTimeout(() => unten = false), true);
function bald() { if (steht) return; steht = true; const tu = () => { if (unten) return setTimeout(tu, 20); steht = false; if (S.P) male(); }; setTimeout(tu); }
function geaendert(neu) { if (neu) bald(); szene(); clearTimeout(uhr); uhr = setTimeout(speichern, 250); }
function speichern() { clearTimeout(uhr); const inhalt = JSON.stringify(S.P), name = S.name; return schreibt = schreibt.catch(() => 0).then(async () => { const r = await hol('projekt', new Blob([inhalt]), name); if (S.name != name) return; S.meldungen = r.meldungen; if (JSON.stringify(r.werte) != JSON.stringify(S.werte)) { S.werte = r.werte; if (['anschluesse', 'fertigung', 'werkstoff'].includes(S.schritt)) bald(); } if (S.ergebnis) S.ergebnis.veraltet = r.veraltet; schritteMalen(); hinweiseMalen(); K.frisch(); }).catch(e => melde(e.message)); }

/* ---------- Seiten ---------- */
const hinweisbox = el('div'), fehler = s => S.meldungen.filter(m => m.art == 'fehler' && (!s || m.schritt == s));
function hinweiseMalen() {
  const m = S.schritt == 'rechnen' ? S.meldungen : S.meldungen.filter(m => m.schritt == S.schritt);
  hinweisbox.replaceChildren(...m.map(m => el('div.hinweis' + (m.art == 'fehler' && !m.offen ? '.fehler' : ''), null, el('span', null, m.text, ' ', S.schritt == 'rechnen' && m.art == 'fehler' && el('button.textknopf', { onclick: () => geh(m.schritt) }, 'Öffnen')))));
  const k = $('#starten'); if (k) k.disabled = !!fehler().length;
}
// Was man selten braucht, liegt zugeklappt darunter. Offen bleibt offen, auch wenn die Seite neu gebaut wird
const offen = new Set();
function klapp(k, titel, zwang, ...inhalt) { const [name, wert] = [titel].flat(), d = el('details.mehrteil', { open: zwang || offen.has(k) }, el('summary', null, el('span', null, name), wert != null && el('b', null, wert), pfeil()), inhalt); d.querySelector('summary').onclick = () => d.open ? offen.delete(k) : offen.add(k); return d; }
const RICHTUNG = [['+X', 0, 1], ['−X', 0, -1], ['+Y', 1, 1], ['−Y', 1, -1], ['+Z', 2, 1], ['−Z', 2, -1]];
const systeme = () => auf().systeme || [], systemVon = l => systeme().find(s => s.name == l.system), achsenVon = l => systemVon(l)?.achsen || BAURAUM;
// Kraft oder Moment in den Achsen, die gerade für die Last gelten
function imSystem(l, k) {
  const o = {}, B = achsenVon(l); l[k] ??= [0, 0, 0];
  for (const i of [0, 1, 2]) Object.defineProperty(o, i, { get: () => rund(hinein(B, l[k])[i], 3), set: x => { const q = hinein(B, l[k]); q[i] = x; l[k].splice(0, 3, ...heraus(B, q)); } });
  return o;
}
function vorlage(s) {
  const q = s.aus, an = n => auf().anschluesse.find(a => a.name == n);
  if (q.art == 'bauraum') return BAURAUM;
  if (q.art == 'anschluss') return an(q.name) ? ausZ(an(q.name).achse, an(q.name).form == 'flaeche' && gebietVon(an(q.name))?.eben ? A.kante(an(q.name).flaeche) : null) : s.basis;
  if (q.art == 'linie') { const [a, b] = [q.von, q.nach].map(n => an(n) && mitteAnschluss(an(n))), d = a && b && b.map((x, k) => x - a[k]); return d && Math.hypot(...d) > 1e-6 ? ausX(d) : s.basis; }
  return ausZ(q.achse, q.kante);
}
// Dreht sich das System, dreht sich mit, was darin eingetragen ist
function richteSystem(s) {
  const alt = s.achsen; s.basis = vorlage(s); s.achsen = gedreht(s.basis, s.winkel); if (JSON.stringify(alt) == JSON.stringify(s.achsen)) return;
  for (const l of auf().lasten) if (l.system == s.name) for (const k of ['kraft', 'moment']) if (l[k]) l[k].splice(0, 3, ...heraus(s.achsen, hinein(alt, l[k])));
}
function neuesSystem(l, aus) {
  let i = 1; while (systeme().some(s => s.name == `System ${i}`)) i++; const a = auf().anschluesse.find(a => l.an.includes(a.name)), s = { name: `System ${i}`, aus: aus || (a ? { art: 'anschluss', name: a.name } : { art: 'bauraum' }), winkel: [0, 0, 0], basis: BAURAUM };
  s.basis = vorlage(s); s.achsen = gedreht(s.basis, s.winkel); (auf().systeme ??= []).push(s); l.system = s.name; if (!aus) offen.add('kos ' + s.name);
}
function systemfeld(l) {
  const s = systemVon(l), q = s?.aus, L = auf().anschluesse, wert = q && (q.art == 'anschluss' ? 'a:' + q.name : q.art), nach = () => { richteSystem(s); geaendert(true); };
  const waehl = (name, wert, paare, nimm) => el('select', { 'aria-label': name, onchange: e => { nimm(e.target.value); geaendert(true); } }, paare.map(([k, t]) => el('option', { value: k, selected: k == wert }, t))), stelle = k => waehl(k == 'von' ? 'Linie von' : 'Linie nach', q[k], L.map(a => [a.name, a.name]), v => { q[k == 'von' ? 'nach' : 'von'] == v && ([q.von, q.nach] = [q.nach, q.von]); q[k] = v; richteSystem(s); });
  const nimmVorlage = v => { S.ziel = null; s.aus = v.startsWith('a:') ? { art: 'anschluss', name: v.slice(2) } : v == 'linie' ? { art: 'linie', von: L.find(a => a.typ == 'lager' && !l.an.includes(a.name))?.name || L.find(a => !l.an.includes(a.name)).name, nach: l.an[0] || L.at(-1).name } : { art: 'bauraum' }; richteSystem(s); };
  return [[zeile(mit('Koordinatensystem', 'Die Richtung der Kraft zählt in diesen Achsen. „Richtung an Fläche ausrichten“ legt ein neues an: Fläche oder Bohrung im Bild anklicken, Z zeigt dann heraus oder längs der Bohrung.'), waehl('Koordinatensystem', s?.name || '', [['', 'Bauraum'], ...systeme().map(s => [s.name, s.name]), ['\n', 'Neues System …']], v => { S.ziel = null; if (v == '\n') { neuesSystem(l); S.ziel = l; S.art = 'ausrichten'; } else if (v) l.system = v; else delete l.system; })),
    klickzeile(l, 'ausrichten', 'Richtung an Fläche ausrichten')],
    s && klapp('kos ' + s.name, `${s.name} ausrichten`, false,
      el('div.gruppe', null, zeile(q.art == 'linie' ? 'Vorlage' : 'Z zeigt längs', waehl('Vorlage des Systems', wert, [['bauraum', q.art == 'linie' ? 'Bauraum' : 'Z des Bauraums'], ...L.map(a => ['a:' + a.name, a.name]), L.length > 1 && ['linie', 'Linie zwischen zwei Stellen'], q.art == 'flaeche' && ['flaeche', q.was]].filter(Boolean), nimmVorlage)),
        q.art == 'linie' && [zeile('X zeigt von', stelle('von')), zeile('nach', stelle('nach'))]),
      teil('Drehen in Grad', 'Erst um X, dann um Y, dann um Z, jeweils mit den schon gedrehten Achsen. Die Kraft dreht sich mit.', auf().lasten.filter(x => x.system == s.name).length > 1 && 'Das System gilt auch für andere Lastfälle.'), vektor(s.winkel, ['X', 'Y', 'Z'], { name: 'Drehung um', nach: () => richteSystem(s), neu: true }),
      el('div.gruppe', null, zeile('Name', el('input.text', { value: s.name, 'aria-label': 'Name des Systems', onchange: e => { const n = e.target.value.trim(); if (!n || systeme().some(x => x !== s && x.name == n)) { e.target.value = s.name; return melde('Der Name ist leer oder schon vergeben.'); } auf().lasten.forEach(x => { if (x.system == s.name) x.system = n; }); s.name = n; offen.add('kos ' + n); geaendert(true); } }))),
      el('button.zeile.wahl.tat.weg', { onclick: () => { S.ziel = null; auf().systeme = systeme().filter(x => x !== s); auf().lasten.forEach(x => { if (x.system == s.name) delete x.system; }); geaendert(true); } }, el('span', null, 'System löschen')))];
}
// Wie die Richtung eingetragen wird, und der Winkel in der Ebene, solange die Kraft genau auf Z steht und ihn selbst nicht zeigt
const weisen = new WeakMap(), ebenen = new WeakMap();
function kraftfeld(l) {
  const B = achsenVon(l), b = Math.hypot(...l.kraft), F = hinein(B, l.kraft), im = systemVon(l) ? ` von ${l.system}` : '', da = F.map(x => Math.abs(x) > 1e-6 * b + 1e-5), achse = b && da.filter(x => x).length == 1 ? da.indexOf(true) : -1, setze = v => l.kraft.splice(0, 3, ...heraus(B, v));
  const o = { get b() { return rund(b, 2); }, set b(v) { setze(b ? F.map(x => x * v / b) : [0, 0, -v]); } }, weise = weisen.get(l) || (b && achse < 0 ? 'winkel' : 'achse');
  const w = zuWinkel(F), ebene = w.ebene ?? ebenen.get(l) ?? 0, W2 = { get e() { return rund(ebene, 3); }, set e(v) { ebenen.set(l, v); setze(ausWinkel(b, v, w.heraus)); }, get h() { return rund(w.heraus, 3); }, set h(v) { ebenen.set(l, ebene); setze(ausWinkel(b, ebene, v)); } };
  const [oben, unten] = systemfeld(l);
  return [zeile('Kraft', feld(o, 'b', 'N', { min: 0, name: 'Größe der Kraft', neu: true, tausender: true })),
    el('div.mehr', null, teil('Richtung', `Gemessen in den Achsen${im || ' des Bauraums'}. Der orange Pfeil im Bild zeigt die Kraft.`, ['Winkel:', 'In der Ebene zeigen 0° nach +X und 90° nach +Y, heraus zeigen 90° nach +Z.'], ['Anteile:', 'Die Kraft in N längs jeder Achse.']), wahlfeld([['achse', 'Achse'], ['winkel', 'Winkel'], ['anteile', 'Anteile']], weise, v => { weisen.set(l, v); male(); }, 'Richtung eintragen als'),
      weise == 'achse' && el('div.chips.richtung', { role: 'group', 'aria-label': 'Richtung der Kraft', style: 'margin-top:10px' }, RICHTUNG.map(([t, k, v]) => el('button', { 'aria-pressed': String(achse == k && Math.sign(F[k]) == v), disabled: !b, onclick: () => { tipp(); setze([0, 1, 2].map(i => i == k ? v * b : 0)); geaendert(true); } }, t))),
      weise == 'winkel' && b > 0 && el('div.gruppe', null, zeile('In der XY-Ebene', feld(W2, 'e', '°', { min: -360, max: 360, name: 'Winkel in der XY-Ebene', neu: true })), zeile('Heraus nach Z', feld(W2, 'h', '°', { min: -90, max: 90, name: 'Winkel heraus nach Z', neu: true }))),
      weise == 'anteile' && vektor(imSystem(l, 'kraft'), ['X', 'Y', 'Z'], { name: 'Kraft', neu: true }),
      !b && weise != 'anteile' && el('p.klein', null, 'Erst die Kraft eintragen.')), oben, unten];
}
const SEITEN = {
  bauraum() {
    const b = A.box, d = [0, 1, 2].map(k => b[1][k] - b[0][k]);
    return [kopf('Bauraum', 'In diesem Raum darf das Bauteil wachsen. Lager und Lasten sitzen an seinen Bohrungen oder an beliebigen Flächen.'),
      el('div.gruppe', null, zeile('Größe', el('b', null, d.map(x => zahl(x, 1)).join(' × ') + ' mm')), zeile('Volumen', el('b', null, zahl(S.volumen / 1000, S.volumen < 1e4 ? 3 : 1) + ' cm³')), auf().werkstoff.rho && zeile('Masse, voll', el('b', null, gewicht(S.volumen * auf().werkstoff.rho))), zeile('Bohrungen', el('b', null, String(S.P.bohrungen.length)))),
      weiter('anschluesse')];
  },
  anschluesse() {
    const L = S.P.bohrungen.map((b, i) => ({ b, i, a: anschlussZu(b) })), fremd = auf().anschluesse.filter(a => !bohrungZu(a) && a.form != 'flaeche');
    const reihe = ({ b, i, a }) => {
      const an = S.wahl == i, form = { bohrung: 'Bohrung', langloch: 'Langloch', nut: 'Offene Nut' }[b.form], stuecke = [el('button.zeile.wahl' + (an ? '.an' : ''), { 'aria-expanded': String(an), onclick: () => { S.wahl = an ? null : i; S.fw = null; frisch = !an; male(); szene(); } },
        el('span.punkt.' + (a ? a.typ : 'aus')), el('span', { style: 'flex:1;min-width:0' }, a ? a.name : form, el('small', null, `${a ? form + ', ' : ''}Ø ${zahl(2 * b.radius, 2)} × ${zahl(b.laenge, 1)} mm`)), el('em', null, a ? { lager: 'Lager', last: 'Last', frei: 'Frei' }[a.typ] : fuellung(b) ? 'Gefüllt' : ''), pfeil())];
      if (an) stuecke.push(el('div.mehr' + (frisch ? '.neu' : ''), null, wahlfeld([['aus', 'Aus'], ['lager', 'Lager'], ['last', 'Last'], ['frei', 'Frei'], ...(b.form == 'bohrung' ? [['zu', 'Füllen']] : [])], a ? a.typ : fuellung(b) ? 'zu' : 'aus', t => typSetzen(b, a, t), 'Aufgabe der Bohrung'), a && einzelheiten(a)));
      return stuecke;
    };
    const da = k => auf().anschluesse.some(a => a.typ == k);
    return [kopf('Anschlüsse', ['Lager:', 'Hier wird das Teil festgehalten.'], ['Last:', 'Hier greift die Kraft an.'], ['Frei:', 'Bleibt nur offen, etwa für eine Schraube.'], ['Füllen:', 'Das Loch zählt zum Bauraum, dort darf Material entstehen.'], ['Behalten:', 'Diese Fläche bleibt am Bauteil stehen, auch wenn sie nichts trägt.'], ['Freihalten:', 'Vor dieser Fläche bleibt der Raum leer, dort entsteht kein Material.']),
      !(da('lager') && da('last')) && el('p', null, 'Bohrung oder Fläche im Bild anklicken.'),
      (flaechen().length > 0 || S.fw) && [el('h3', null, 'Flächen'), el('div.gruppe', null, flaechen().map(a => {
        const an = S.fw?.a === a, g = gebietVon(a);
        return [el('button.zeile.wahl' + (an ? '.an' : ''), { 'aria-expanded': String(an), onclick: () => { S.fw = an ? null : { a }; S.wahl = null; frisch = !an; male(); szene(); } }, el('span.punkt.' + a.typ), el('span', { style: 'flex:1;min-width:0' }, a.name, el('small', null, a.radius ? `Kreis Ø ${zahl(2 * a.radius, 1)} mm${g ? ', ' + (g.eben ? wohin(a.achse) : 'gewölbt') : ''}` : g ? flaechentext(g) : 'ganze Fläche')), el('em', null, { sperre: 'Freiraum', behalten: 'Bleibt' }[a.typ] || TYPNAME[a.typ]), pfeil()),
          an && el('div.mehr' + (frisch ? '.neu' : ''), null, wahlfeld(FLAECHENTYP, a.typ, t => flaecheTyp(a, t), 'Aufgabe der Fläche'), flaechendetails(a))];
      }), S.fw?.neu && [el('div.zeile.wahl.an', null, el('span.punkt.aus'), el('span', { style: 'flex:1;min-width:0' }, 'Gewählte Fläche', el('small', null, flaechentext(S.flaechen[S.fw.neu.id])))),
        el('div.mehr' + (frisch ? '.neu' : ''), null, wahlfeld(FLAECHENTYP, 'aus', t => { if (t != 'aus') flaecheAnlegen(S.fw.neu, t); }, 'Aufgabe der Fläche'))])],
      L.length > 0 && [(flaechen().length > 0 || S.fw) && el('h3', null, 'Bohrungen'), el('div.gruppe', null, L.map(reihe))],
      klapp('flaechenliste', 'Alle Flächen', !L.length && !flaechen().length && !S.fw, el('div.gruppe', null, S.flaechen.map((g, id) => ({ g, id })).filter(q => !q.g.bohrung).slice(0, 14).map(({ g, id }) => el('button.zeile.wahl', { onclick: () => { flaecheGewaehlt({ id, p: g.punkt, n: g.achse }); male(); szene(); $('#tafel').scrollTo({ top: 0 }); } }, el('span', { style: 'flex:1;min-width:0' }, g.eben ? `Eben, ${wohin(g.achse)}` : 'Gewölbt'), el('b', null, cm2(g.flaeche)))))),
      fremd.length > 0 && el('div.hinweis', null, `Dazu kommen ${fremd.length} Anschlüsse aus der Aufgabendatei: ${fremd.map(a => a.name).join(', ')}`), hinweisbox, weiter('lasten')];
  },
  lasten() {
    if (!lastBohrungen().length && !auf().lasten.length) return [kopf('Lasten'), el('p', null, 'Klicke im Bild die Fläche oder Bohrung an, auf die die Kraft wirkt.')];
    const mehrere = auf().lasten.length > 1;
    return [kopf('Lasten', 'Jeder Lastfall ist eine Kraft, die am Teil zieht oder drückt. Mehrere Lastfälle wirken nacheinander, das Teil muss jeden einzeln aushalten.'),
      auf().lasten.map((l, i) => { const schwingt = (l.R ?? 1) < 1 || l.eigenR, stellen = lastBohrungen(); return el('div.gruppe', null,
        el('div.zeile', null, el('span', null, el('input.text.titel', { value: l.name, 'aria-label': 'Name des Lastfalls', onchange: e => { l.name = e.target.value.trim() || `Lastfall ${i + 1}`; geaendert(true); } })), mehrere && el('button.textknopf.klein', { onclick: () => { auf().lasten.splice(i, 1); geaendert(true); } }, 'Entfernen')),
        kraftfeld(l),
        stellen.length > 0 && el('div.mehr', null, teil('Wirkt auf', 'An diesen Flächen und Bohrungen geht die Kraft ins Teil. Ein Klick löst oder koppelt eine Stelle.'), el('div.chips', null, stellen.map(a => el('button', { 'aria-pressed': String(l.an.includes(a.name)), onclick: () => { if (l.an.includes(a.name)) entkoppeln(l, a); else { l.an = [...l.an, a.name]; koppeln(l); } lastpunkte(); geaendert(true); } }, a.name)))),
        klickzeile(l, 'koppeln', anFlaeche(l) ? 'Weitere Fläche koppeln' : 'An Fläche koppeln'), anFlaeche(l) && kopplung(l),
        zeile(mit('Angriffspunkt', ['Mitte:', 'Mitte der gekoppelten Stellen.'], ['Frei:', 'Beliebiger Punkt, auch neben dem Teil. Die Kraft wirkt dann über einen Hebel auf die gekoppelten Stellen, das Moment zählt mit.']), auswahl([['mitte', 'Mitte'], ['frei', 'Frei']], l.auto ? 'mitte' : 'frei', v => { l.auto = v == 'mitte'; if (l.auto && zielt(l, 'punkt')) S.ziel = null; lastpunkte(); geaendert(true); }, 'Angriffspunkt der Last')),
        !l.auto && [el('div.mehr', null, vektor(l.punkt, ['X', 'Y', 'Z'], { name: 'Angriffspunkt' })), klickzeile(l, 'punkt', 'Punkt im Bild wählen')],
        zeile(mit('Verlauf', verlaufText(l), !schwingt && 'Schwellend oder wechselnd rechnet Myzel auch die Ermüdung.'), auswahl([[1, 'Ruhend'], [0, 'Schwellend'], [-1, 'Wechselnd'], ['x', 'Eigener Wert']], l.eigenR ? 'x' : [1, 0, -1].includes(l.R ?? 1) ? l.R ?? 1 : 'x', k => { if (k == 'x') { l.eigenR = true; l.R ??= .1; } else { delete l.eigenR; if (k == 1) { delete l.R; delete l.spiele; } else l.R = k; } geaendert(true); }, 'Verlauf der Last')),
        l.eigenR && zeile('Lastverhältnis R', feld(l, 'R', '', { min: -1, max: 1, name: 'Lastverhältnis', neu: true })), schwingt && zeile('Lastwechsel', feld(l, 'spiele', '', { min: 1000, leer: 'dauerfest', name: 'Lastwechsel', neu: true, tausender: true })),
        klapp(`last${i}`, 'Erweitert', (l.moment || []).some(x => x),
          teil('Moment in Nmm', systemVon(l) && `In den Achsen von ${l.system}.`), vektor(imSystem(l, 'moment'), ['X', 'Y', 'Z'], { name: 'Moment' }),
          !anFlaeche(l) && el('div.gruppe.luft', null, kopplung(l)))); }),
      el('div.gruppe', null, el('button.zeile.wahl.tat', { onclick: () => { neueLast(); geaendert(true); } }, el('span', null, 'Weiteren Lastfall hinzufügen')), zugleich() && el('button.zeile.wahl.tat', { onclick: fasseZusammen }, el('span', null, 'Zu einer Last zusammenfassen', el('small', null, 'Jetzt wirken sie nacheinander, nicht zugleich')))), hinweisbox, weiter('werkstoff')];
  },
  werkstoff() {
    const w = auf().werkstoff, V = S.start.werkstoffe, db = abweichung(w, V), v = db?.v, zul = () => rechneZul(w), art = auf().fkm ? 'fkm' : w.sicherheit || w.sigma_zul ? 'eigen' : null, nach = () => benenne(w, V), we = S.start.wechsel[w.gruppe] || {};
    const dichte = { get r() { return w.rho * 1e6; }, set r(v) { w.rho = v / 1e6; } }, eigen = !!w.name?.endsWith('(angepasst)'), st = v?.stufen, schaetz = we.sw ? we.sw * (we.rm && w.Rm ? Math.min(1, w.Rm / we.rm) : 1) : we.fw * w.Rm;
    const aus = { name: v ? v.name + ' (eigen)' : w.name, ...Object.fromEntries(['gruppe', 'E', 'nu', 'rho', 'Rp', 'Rm', 'A', 'sigma_w', 'verfahren'].map(k => [k, w[k]])), ...(v && { art: v.art, nummer: v.nummer }) };
    if (!w.name) return [kopf('Werkstoff'), el('div.gruppe', null, el('button.zeile.wahl', { id: 'stoffwahl', onclick: () => W.zeige() }, el('span', null, 'Werkstoff wählen'), pfeil())), hinweisbox, weiter('fertigung')];
    return [kopf('Werkstoff'),
      el('div.gruppe', null, el('button.zeile.wahl', { id: 'stoffwahl', onclick: () => W.zeige() }, el('span', null, w.name, el('small', null, v ? v.art || S.start.gruppen[v.gruppe] : 'nicht in der Datenbank')), pfeil()),
        st && db.gleich && zeile(mit('Dicke', 'Dicke Querschnitte halten weniger aus. Es zählt das Halbzeug oder die dickste Wand, nicht die dünnste Strebe.'), el('select', { 'aria-label': 'Dicke', onchange: e => { uebernimm(w, v, +e.target.value); geaendert(true); } }, st.map(q => el('option', { value: q.bis, selected: q.bis == (w.dicke ?? st[0].bis) }, `bis ${zahl(q.bis, 1)} mm`))))),
      !(db?.gleich) && el('div.hinweis', null, el('div', null, !v || eigen ? 'Gilt nur in diesem Projekt.' : 'In der Datenbank stehen inzwischen andere Werte.', el('p.wege', null,
        v && el('button.textknopf', { onclick: () => { uebernimm(w, v, w.dicke); geaendert(true); } }, eigen ? 'Zurücksetzen' : 'Werte übernehmen'), (!v || eigen) && el('button.textknopf', { onclick: () => W.zeige({ entwurf: aus }) }, 'In die Datenbank aufnehmen')))),
      klapp('kennwerte', 'Kennwerte', !v || eigen || !w.gruppe || fehler('werkstoff').some(m => !m.offen), el('div.gruppe', null, zeile('E-Modul', feld(w, 'E', 'MPa', { ueber: 0, name: 'E-Modul', nach, neu: true })), zeile('Querkontraktion', feld(w, 'nu', '', { min: 0, max: .49, name: 'Querkontraktion', nach, neu: true })), zeile('Dichte', feld(dichte, 'r', 'g/cm³', { ueber: 0, name: 'Dichte', nach, neu: true })), zeile('Streckgrenze', feld(w, 'Rp', 'MPa', { ueber: 0, name: 'Streckgrenze', nach: () => { nach(); zul(); }, neu: true })), zeile('Zugfestigkeit', feld(w, 'Rm', 'MPa', { ueber: 0, name: 'Zugfestigkeit', nach, neu: true })), zeile('Bruchdehnung', feld(w, 'A', '%', { min: 0, max: 100, leer: 'fehlt', name: 'Bruchdehnung', nach, neu: true })),
        zeile('Gruppe', el('select', { 'aria-label': 'Werkstoffgruppe', onchange: e => { w.gruppe = e.target.value || null; nach(); geaendert(true); } }, !w.gruppe && el('option', { value: '', selected: true }, 'bitte wählen'), Object.entries(S.start.gruppen).map(([k, t]) => el('option', { value: k, selected: k == w.gruppe }, t)))),
        auf().lasten.some(l => l.R != null && l.R < 1) && zeile('Wechselfestigkeit', feld(w, 'sigma_w', 'MPa', { ueber: 0, leer: schaetz > 0 ? zahl(schaetz, 0) : 'fehlt', name: 'Wechselfestigkeit', nach, neu: true })))),
      teil('Nachweis', ['Eigene Sicherheit:', 'Bei 1,5 fängt das Material erst beim 1,5-fachen der Last an, sich bleibend zu verformen.'], ['FKM:', 'Statischer Nachweis nach dem Ablauf der FKM-Richtlinie, an jedem Knoten.'], 'Für einen echten Nachweis zählen die Kennwerte aus dem Werkszeugnis.'),
      wahlfeld([['eigen', 'Eigene Sicherheit'], ['fkm', 'FKM-Nachweis']], art, k => { if (k == 'eigen') { w.sicherheit ||= 1.5; zul(); } if (k == 'fkm') { auf().fkm = { an: true }; if (v && w.A == null && v.A != null) w.A = (st?.find(q => q.bis == w.dicke) || v).A; } else delete auf().fkm; geaendert(true); }, 'Art des Nachweises'),
      art == 'fkm' ? fkmWahl(w) : art && el('div.gruppe', null, w.Rp && zeile(mit('Sicherheitsfaktor', 'Gegen bleibende Verformung. 1,5 ist üblich, wenn Lasten und Werkstoff gut bekannt sind, sonst eher 2.'), feld(w, 'sicherheit', '', { min: 1, name: 'Sicherheitsfaktor', nach: zul, neu: true })),
        zeile('Zulässige Spannung', w.Rp ? el('b', { id: 'zul' }, `${zahl(w.sigma_zul, 0)} MPa`) : feld(w, 'sigma_zul', 'MPa', { ueber: 0, name: 'Zulässige Spannung', neu: true })), knickwahl()),
      art && schwingend(w), hinweisbox, weiter('fertigung')];
  },
  fertigung() {
    const f = auf().fertigung ??= {}, V = S.start.verfahren, { gruppe: g, verfahren: ueblich } = auf().werkstoff, passt = v => v.key == 'frei' || (ueblich?.length ? ueblich.includes(v.key) : !v.gruppen || !g || g == 'sonst' || v.gruppen.includes(g)), v = V.find(v => v.key == f.verfahren), W = S.werte || {};
    const nimm = k => { if (k != v?.key) tipp(); auf().fertigung = { verfahren: k, ...(f.zug && { zug: f.zug }) }; geaendert(true); }, reihe = q => el('button.zeile.wahl' + (q === v ? '.an' : ''), { 'aria-pressed': String(q === v), onclick: () => nimm(q.key) }, el('span', { style: 'flex:1' }, q.titel, q === v && el('small', null, q.kurz)), q === v && haken());
    const da = V.filter(passt), rest = V.filter(q => !passt(q)), zug = f.zug ?? 'auto', eigen = Array.isArray(zug), zahlen = [['wand', 'Mindestwand', 'mm'], ['schraege', 'Formschräge', '°'], ['radius', 'Mindestradius', 'mm'], ['oeffnung', 'Kleinste Öffnung', 'mm']].filter(([k]) => W[k] != null);
    return [kopf('Fertigung', 'Myzel hält Mindestwand, Radien und Formschrägen des Verfahrens von selbst ein.'),
      el('div.gruppe', null, da.map(reihe)),
      rest.length > 0 && klapp('rest', 'Für diesen Werkstoff unüblich', rest.includes(v), el('div.gruppe', null, rest.map(reihe))),
      v?.zug && [teil(v.key == 'fraesen3' ? 'Werkzeugachse' : 'Entformungsrichtung', ['Auto:', 'Myzel nimmt die Richtung, in der am wenigsten aufgefüllt werden muss.'], v.key != 'fraesen3' && ['X, Y, Z:', 'Die beiden Formhälften öffnen sich längs dieser Achse.']), wahlfeld([['auto', 'Auto'], ['x', 'X'], ['y', 'Y'], ['z', 'Z'], ['eigen', 'Eigene']], eigen ? 'eigen' : zug, k => { f.zug = k == 'eigen' ? [0, 0, 1] : k; geaendert(true); }, 'Entformungsrichtung'),
        eigen && vektor(zug, ['X', 'Y', 'Z'], { name: 'Richtung', neu: true })],
      zahlen.length > 0 && v && v.key != 'frei' && [teil('Vorgaben', 'Leere Felder nehmen den Richtwert für diese Bauteilgröße. Im Zweifel zählt, was die Fertigung sagt.', `Richtwerte: ${quelle(W.quelle)}.`), el('div.gruppe', null, zahlen.map(([k, t, e]) => zeile(t, feld(f, k, e, { min: k == 'schraege' ? 0 : .1, max: k == 'schraege' ? 20 : 200, leer: glatt(W[k]), name: t, neu: true }))))],
      hinweisbox, weiter('rechnen')];
  },
  rechnen() {
    if (S.lauf?.projekt == S.name && S.lauf.zustand == 'rechnet') return laufseite();
    const p = S.P;
    const rho = auf().werkstoff.rho, voll = S.volumen * rho; if (!p.leicht && !p.ziel && voll > 0) p.ziel = +(.2 * voll).toPrecision(2);
    return [kopf('Rechnen', 'Dauert je nach Teil einige Minuten bis Stunden. Du siehst zu, wie das Teil wächst. Ein vorhandenes Ergebnis bleibt, bis das neue fertig ist.'), S.lauf?.projekt == S.name && ['fehler', 'abgebrochen'].includes(S.lauf.zustand) && el('div.hinweis.fehler', null, S.lauf.zustand == 'abgebrochen' ? 'Die letzte Rechnung wurde abgebrochen.' : `Die letzte Rechnung ist gescheitert: ${S.lauf.fehler.replace(/[^.!?]$/, '$&.')}`, S.ergebnis ? ' Das vorige Ergebnis ist noch da.' : ''),
      el('div.gruppe', null, ['anschluesse', 'lasten', 'werkstoff', 'fertigung'].map(k => el('button.zeile.wahl', { onclick: () => geh(k) }, el('span', { style: 'flex:1' }, SCHRITTE.find(q => q[0] == k)[1]), el('b' + (fehler(k).length ? '.offen' : ''), null, stand(k)), pfeil()))),
      teil('Gründlichkeit', ['Entwurf:', 'Grobes Netz, zeigt schnell, wohin das Material will. Kein Nachweis.'], ['Standard:', 'Passt für die meisten Teile, geprüft auf zwei Netzen.'], ['Fein:', 'Das leichteste Ergebnis, dauert am längsten.']), wahlfeld([['entwurf', 'Entwurf'], ['standard', 'Standard'], ['fein', 'Fein']], p.stufe, k => { p.stufe = k; geaendert(true); }, 'Gründlichkeit'),
      teil('Gewicht', ['So leicht wie möglich:', 'Myzel sucht von mehreren Anfängen aus und rechnet mit dem leichtesten Teil weiter, das hält.'], ['Zielgewicht:', 'Das Teil wird so schwer und nutzt das Material für möglichst wenig Spannung. Hält es damit nicht, nimmt Myzel das leichteste Teil, das hält.']), wahlfeld([['leicht', 'So leicht wie möglich'], ['ziel', 'Zielgewicht']], p.leicht ? 'leicht' : 'ziel', k => { p.leicht = k == 'leicht'; geaendert(true); }, 'Gewicht'),
      !p.leicht && el('div.gruppe', null, zeile('Zielgewicht', feld(p, 'ziel', 'kg', { name: 'Zielgewicht', ueber: 0, max: voll || 1e6 }))),
      hinweisbox, el('button.knopf.blau.breit', { id: 'starten', style: 'margin-top:16px;position:relative', disabled: !!fehler().length || !p.leicht && !p.ziel, onclick: starten }, S.ergebnis ? 'Neu berechnen' : 'Berechnen')];
  },
  kosten() { return K.seite(); },
  herstellung: () => H.seite(),
  ergebnis() {
    const e = S.ergebnis; if (!e) return [kopf('Ergebnis'), el('p', null, 'Noch nicht gerechnet.')];
    const n = e.nachweis.at(-1), sp = Math.max(...e.nachweis.map(x => x.max), e.feinnetz?.max || 0), genau = x => zahl(x, e.grenze < 100 || (!e.bestanden && Math.round(sp) == Math.round(e.grenze)) ? 1 : 0);      // sonst stünde da „20 von 20“ und trotzdem durchgefallen
    const prozent = x => `${x > 0 && x < .01 ? zahl(100 * x, 2) : fest(100 * x, x < .1 ? 1 : 0)} %`, erm = Math.max(0, ...e.nachweis.map(x => x.ermuedung?.nutzung || 0)), kn = e.knicken, fk = Math.max(0, ...e.nachweis.map(x => x.fkm?.nutzung || 0)), mises = Math.max(...e.nachweis.map(x => x.mises ?? x.max)), ft = e.fertigung;
    const vs = e.verschiebung, weit = x => zahl(x, x < .1 ? 4 : x < 10 ? 2 : 1);
    const wert = x => el('b', null, erm > 0 || fk > 0 ? `${prozent(x / e.grenze)} ausgelastet` : `${zahl(x, 0)} MPa`);      // bei schwingender Last ist x eine Auslastung mal Grenze, keine Spannung
    const last = [fk > 0 ? { t: 'Festigkeit', x: fk, s: `nach FKM, Gesamtsicherheit ${zahl(e.fkm.j_ges, 2)}` } : { t: 'Festigkeit', x: mises / e.grenze, s: `${genau(mises)} von ${genau(e.grenze)} MPa` }, erm > 0 && { t: 'Ermüdung', x: erm }, kn && { t: 'Knicken', x: kn.faktor ? kn.soll / kn.faktor : 0, s: kn.faktor ? `${zahl(kn.faktor, kn.faktor < 10 ? 2 : 0)}-fache Last, gefordert ${zahl(kn.soll, 2)}-fach` : 'nichts steht unter Druck' }, vs && { t: 'Verschiebung', x: vs.ist / vs.max, s: `${weit(vs.ist)} von höchstens ${weit(vs.max)} mm${vs.ort == 'last' ? ' am Lastpunkt' : ''}${vs.min > 0 && vs.ist < vs.min ? `, steifer als die gewünschten ${weit(vs.min)} mm` : ''}` }].filter(Boolean);
    const [w, u] = kilo(e.masse), voll = S.volumen * auf().werkstoff.rho, offen = ft?.punkte.filter(p => p.gut === false).length || 0;
    const rat = e.bestanden ? '' : e.voll_weg ? `Selbst der volle Bauraum gibt ${weit(e.voll_weg)} von erlaubten ${weit(vs.max)} mm nach. Es hilft mehr Bauraum, ein steiferer Werkstoff oder eine größere erlaubte Verschiebung.` : e.voll ? `Selbst der volle Bauraum käme ${e.voll.stelle ? `bei ${e.voll.stelle} ` : ''}auf ${fk > 0 ? prozent(e.voll.max / e.grenze) : `${zahl(e.voll.max, 0)} von ${genau(e.grenze)} MPa`}. ${e.voll.haelt ? 'Dort ist fast kein Spielraum, sicher hält es erst mit' : 'Halten wird es nur mit'} mehr Platz an dieser Stelle, einer längeren oder größeren Bohrung, einem festeren Werkstoff oder weniger Last.` : e.stufe == 'entwurf' ? 'Beim Entwurf ist das normal, mit Standard oder Fein weiterrechnen.' : e.stelle ? `Die Spitze sitzt an der Bohrung ${e.stelle}. Dort hilft eine längere oder dickere Bohrung mehr als zusätzliche Masse.` : 'Ein größerer Bauraum oder ein festerer Werkstoff helfen.';
    const datei = (f, t, kl) => el(kl ? 'a.knopf' + kl : 'a.zeile.wahl', { href: `/api/datei?name=${encodeURIComponent(f.name)}&p=${encodeURIComponent(S.name)}&t=${encodeURIComponent(schluessel)}${f.name.endsWith('.html') ? '&zeigen=1' : ''}`, ...(f.name.endsWith('.html') ? { target: '_blank' } : { download: '' }), onclick: e => { if (S.start.eigen) { e.preventDefault(); f.name.endsWith('.html') ? sicher(hol)('zeigen', { name: f.name }) : sichern(f.name); } } }, t);
    const heisst = f => ({ step: f.name.includes('_rohteil') ? 'STEP als Rohteil' : 'STEP sichern', stl: 'STL für den Druck', html: '3D-Bericht' })[f.name.split('.').pop()], haupt = e.dateien.find(f => f.name == 'bauteil.step');
    return [e.veraltet && el('div.hinweis.fehler', { style: 'margin-top:0' }, el('span', null, 'Eingaben geändert. ', el('button.textknopf', { onclick: () => geh('rechnen') }, 'Neu berechnen'))),
      el('div.masse', null, el('strong', null, w, el('em', null, u)), !e.veraltet && voll > e.masse && el('p', null, e.ziel && e.masse > 1.03 * e.ziel ? `Ziel ${gewicht(e.ziel)} nicht erreicht, leichter hält es nicht` : `${zahl(100 * (1 - e.masse / voll), 0)} % leichter als der Bauraum`)),
      el('div.urteil' + (e.bestanden ? '' : '.nein'), null, zeichen(e.bestanden ? 'gut' : 'nein'), el('span', null, e.bestanden ? 'Hält' : 'Grenze überschritten', rat && el('small', null, rat))),
      el('div.gruppe', { style: 'margin-top:14px' }, last.map(l => el('div.stufe' + (l.x > 1 ? '.nein' : ''), null, el('div', null, el('span', null, l.t, l.s && el('small', null, l.s)), el('b', null, prozent(l.x))), el('div.balken', { style: `--w:${Math.min(100, 100 * l.x / 1.2).toFixed(1)}`, title: 'Der Strich ist die Grenze' }, el('i'))))),
      haupt && datei(haupt, 'STEP sichern', '.blau.breit.haupt'),
      el('div.gruppe', null, e.dateien.filter(f => f !== haupt && !f.name.endsWith('.inp')).map(f => datei(f, [el('span', null, heisst(f)), herunter()], '')), e.dateien.some(f => f.name.endsWith('.inp')) && el('button.zeile.wahl', { onclick: fkmBericht }, el('span', null, 'FKM-Bericht als PDF'), herunter()), e.dateien.some(f => f.name.endsWith('.inp')) && el('button.zeile.wahl', { onclick: femWaehlen }, el('span', null, 'Input für FEM-Programme'), pfeil()), el('button.zeile.wahl', { onclick: sicher(() => hol('ordner', {})) }, el('span', null, 'Ordner öffnen'), pfeil())),
      V.seite(),
      ft && klapp('fertigungspruefung', ['Fertigung', offen ? `${offen} offen` : 'erfüllt'], offen > 0, el('div.gruppe', null, ft.punkte.map(p => { const s = [p.soll && p.gut != null && `Vorgabe ${p.soll}.`, p.text].filter(Boolean); return el('div.zeile', null, zeichen(p.gut === false ? 'offen' : p.gut ? 'gut' : 'ohne'), el('span', { style: 'flex:1;min-width:0' }, p.gut === false ? [p.titel, el('small', null, s.join(' '))] : mit(p.titel, ...s)), el('b', null, p.wert)); })), offen > 0 && ft.marken.length > 0 && el('p.klein', null, '„Fertigung“ unter dem Bild zeigt die Stellen.')),
      e.ringe?.length > 0 && !e.veraltet && klapp('ringe', ['Noch leichter', `bis ${gewicht(e.ringe.reduce((s, r) => s + Math.max(r.spart, r.fenster || 0), 0))}`], false, el('div.gruppe', null, e.ringe.flatMap(r => ringtipps(r)))),
      klapp('nachweis', 'Nachweis', false, el('div.gruppe', null, zeile('Höchste Spannung', el('b', null, `${genau(mises)} MPa`)), zeile('Größte Verschiebung', el('b', null, `${fest(n.weg?.max ?? n.u, (n.weg?.max ?? n.u) < .1 ? 4 : 2)} mm`)), zeile(mit('99 % liegen unter', 'Spitzen an einzelnen Knoten zählen hier nicht mit.'), wert(n.p99)), e.nachweis.map(x => zeile(`Netz ${zahl(x.netz, 1)} mm`, wert(x.max))), e.feinnetz && zeile(mit('Netzkontrolle', `Viel feineres Netz mit ${zahl(e.feinnetz.netz, 1)} mm. Die Spitze ändert sich um ${zahl(100 * e.feinnetz.aenderung, 1)} %.`), wert(e.feinnetz.max)), e.gegenprobe && zeile(mit('CalculiX', 'Gegenprobe mit einem unabhängigen Programm.'), wert(e.gegenprobe.max)), e.flaeche?.kehle && zeile('Kleinster Kehlradius', el('b', null, `${zahl(e.flaeche.kehle, 1)} mm`)), zeile('Lagersitz', el('b', null, e.sitz == 'starr' ? 'starr' : 'elastisch')),
        e.fkm && zeile(mit('FKM-Kennwerte', fkmSatz(e.fkm), e.fkm.wand && `Dickste Stelle ${zahl(e.fkm.wand, 1)} mm.`), el('b', null, `Sicherheit ${zahl(e.fkm.j_ges, 2)}`)), ermuedungText(n), zeile('Rechenzeit', el('b', null, dauer(e.dauer))))),
      n.faelle?.length > 1 && klapp('faelle', ['Lastfälle', String(n.faelle.length)], false, el('div.gruppe', null, n.faelle.map((f, i) => el('div.zeile', null, el('span', null, f.name || `Lastfall ${i + 1}`, el('small', null, [`${fest(f.u, 2)} mm`, f.fkm != null && `FKM ${zahl(100 * f.fkm, 0)} %`, f.nutzung > 0 && `Ermüdung ${zahl(100 * f.nutzung, 0)} %`, f.knickfaktor && `Knicken ${zahl(f.knickfaktor, 1)}-fach`].filter(Boolean).join(', '))), el('b', null, `${zahl(f.mises ?? f.max, 0)} MPa`)))))];
  },
};
function verlaufText(l) {
  const R = l.R ?? 1; if (R >= 1) return 'Die Last steht still oder kommt nur selten vor.';
  const n = l.spiele ? `${zahl(l.spiele, 0)}-mal` : 'beliebig oft'; if (R == 0) return `Die Last geht ${n} von null auf den vollen Wert und zurück.`; if (R == -1) return `Die Last wirkt ${n} abwechselnd in beide Richtungen, jedes Mal in voller Höhe.`;
  return `Die Last pendelt ${n} zwischen dem ${zahl(R, 2)}-fachen und dem vollen Wert.`;
}
const folgenwahl = d => zeile(mit('Folgen bei Bruch', 'Je schlimmer ein Bruch wäre, desto mehr Sicherheit rechnet Myzel ein.'), auswahl([['hoch', 'Verletzte möglich'], ['mittel', 'Teurer Schaden'], ['gering', 'Verschmerzbar']], d.folgen || 'hoch', k => { d.folgen = k; geaendert(true); }, 'Schadensfolgen'));
const pruefwahl = (d, w) => S.start.guss.includes(w.gruppe) && zeile(mit('Gussprüfung', 'Zerstörungsfrei heißt geröntgt oder mit Ultraschall. Dann darf das Teil höher belastet werden.'), auswahl([['nein', 'Keine'], ['ja', 'Zerstörungsfrei'], ['hochwertig', 'Hochwertig']], d.geprueft || 'nein', k => { d.geprueft = k; geaendert(true); }, 'Gussstück geprüft'));
const knickwahl = () => [zeile(mit('Knicken prüfen', 'So weit muss die rechnerische Knicklast über der Last liegen. Krumme Stäbe und Gussfehler senken sie in Wirklichkeit, unter 3 wird es knapp.'), schalter(!!auf().knicken, v => { auf().knicken = v ? 3 : 0; geaendert(true); }, 'Knicken nachweisen')), !!auf().knicken && zeile('Knicksicherheit', feld(auf(), 'knicken', '', { min: 1, name: 'Sicherheit gegen Knicken', neu: true })), wegwahl()];
const wegwahl = () => { const v = auf().verschiebung;
  return [zeile(mit('Verschiebung begrenzen', 'So weit darf sich das Teil unter Last höchstens bewegen. Reicht die Festigkeit dafür nicht, wird es steifer und schwerer.'), schalter(!!v, an => { if (an) auf().verschiebung = { max: null }; else delete auf().verschiebung; geaendert(true); }, 'Verschiebung begrenzen')),
    v && [zeile('Höchstens', feld(v, 'max', 'mm', { ueber: 0, leer: 'offen', name: 'Größte Verschiebung', neu: true })), zeile(mit('Mindestens', 'Freiwillig, für Teile, die nachgeben sollen. Myzel macht das Teil dann weicher, solange es hält. Sicher eingehalten wird nur „Höchstens“.'), feld(v, 'min', 'mm', { min: 0, leer: 'egal', name: 'Kleinste Verschiebung', neu: true })),
      zeile(mit('Gemessen', ['Überall:', 'Die Stelle, die sich am weitesten bewegt.'], ['Lastpunkt:', 'Nur der Punkt, an dem die Kraft angreift.']), auswahl([['ueberall', 'Überall'], ['last', 'Am Lastpunkt']], v.ort || 'ueberall', k => { if (k == 'last') v.ort = k; else delete v.ort; geaendert(true); }, 'Ort der Verschiebung'))]]; };
function fkmWahl(w) {
  const f = auf().fkm, d = auf().ermuedung ??= {}, q = S.werte?.fkm, z = (x, k = 2) => zahl(x, k);
  if (w.gruppe && !S.start.fkm.includes(w.gruppe)) return el('div.gruppe', null, knickwahl());      // die Meldung darunter sagt, warum
  return [el('div.gruppe', null, folgenwahl(d), zeile(mit('Volle Last', 'Tritt die höchste Last nur selten auf, genügt weniger Sicherheit.'), auswahl([['oft', 'Oft'], ['selten', 'Selten']], f.selten ? 'selten' : 'oft', k => { if (k == 'selten') f.selten = true; else delete f.selten; geaendert(true); }, 'Häufigkeit der Höchstlast')), pruefwahl(d, w), knickwahl(),
      q && [zeile('Gesamtsicherheit', el('b', null, z(q.j_ges))), zeile(mit('Zulässige Spannung', fkmSatz(q)), el('b', null, `${z(q.zul, 0)} MPa`))]),
    klapp('fkm', 'Beiwerte', f.js != null || f.kp != null || f.jges != null, el('div.gruppe', null, zeile('Unsicherheit der Last', feld(f, 'js', '', { min: 1, max: 10, leer: '1', name: 'Lastfaktor', neu: true })), zeile('Plastische Formzahl', feld(f, 'kp', '', { min: 1, max: 3, leer: '1', name: 'Plastische Formzahl', neu: true })), zeile('Eigene Gesamtsicherheit', feld(f, 'jges', '', { min: 1, max: 20, leer: 'nach FKM', name: 'Gesamtsicherheit', neu: true }))))];
}
function fkmSatz(q) {
  const z = (x, k = 2) => zahl(x, k);
  return `${z(q.Rp, 0)} MPa Streckgrenze${q.K_dp * q.K_A < .9995 ? ` mal ${z(q.K_dp * q.K_A)} für Größe und Walzrichtung` : ''}, mal Stützzahl ${z(q.n_pl)}, geteilt durch ${z(q.j_ges)} ergibt ${z(q.sigma_SK / q.j_ges, 0)} MPa. ` + (q.sigma_SK / q.j_ges > q.zul + .5 ? `Gerechnet wird mit ${z(q.zul, 0)} MPa, damit das Teil elastisch bleibt. ` : '')
    + (q.eigen ? 'Die Gesamtsicherheit ist von Hand eingetragen.' : `Die Gesamtsicherheit kommt aus Last ${z(q.j_S)}, ${q.j_G > 1 ? `Guss ${z(q.j_G)}, ` : ''}Bruch ${z(q.j_m)} und Fließen ${z(q.j_p)}${q.dj > 0 ? `, dazu ${z(q.dj)} für geringe Dehnung` : ''}.`) + (q.f_sigma > 1 ? ` Druck zählt nur 1/${z(q.f_sigma)}.` : '');
}
function schwingend(w) {
  if (!auf().lasten.some(l => (l.R ?? 1) < 1)) return null;
  const d = auf().ermuedung ??= {}, rz = S.werte?.rz ?? 200;
  return [teil('Schwingende Last', 'Örtlicher Nachweis nach dem Ablauf der FKM-Richtlinie. Die Stützwirkung im Kerbgrund kommt aus dem gerechneten Spannungsgefälle.'),
    el('div.gruppe', null, !auf().fkm && [folgenwahl(d), pruefwahl(d, w)], zeile(mit('Regelmäßige Inspektion', 'Wer Risse rechtzeitig findet, braucht weniger Sicherheit.'), schalter(!!d.inspektion, v => { d.inspektion = v; geaendert(true); }, 'Regelmäßige Inspektion')), zeile('Rauheit Rz', feld(d, 'rz', 'µm', { ueber: 0, max: 1000, leer: glatt(rz), name: 'Rauheit', neu: true })))];
}
function ermuedungText(n) {
  const w = Object.values(n.ermuedung?.werte || {}), q = w[0]; if (!q) return null; const z = (x, k = 2) => zahl(x, k);
  return zeile(mit('Ermüdungskennwerte', `Wechselfestigkeit ${z(q.sigma_w, 0)} MPa, Rauheit Rz ${z(q.Rz, 0)} µm mit Faktor ${z(q.K_R)}, Mittelspannungsempfindlichkeit ${z(q.M)}, Sicherheit ${z(q.j)}. Ertragbar sind an der Oberfläche ${w.map(q => `${z(q.oberspannung, 0)} MPa bei R = ${z(q.R, 2)}`).filter((t, i, a) => a.indexOf(t) == i).join(' und ')}.${q.eigen ? ' Die Wechselfestigkeit ist die beim Werkstoff hinterlegte.' : ''}${w.some(q => q.geschaetzt) ? ` ${q.eigen ? 'Die übrigen Kennwerte sind' : 'Kennwerte'} aus Versuchen in der Literatur, nicht aus der Richtlinie.` : ''}`), el('b', null, `Sicherheit ${z(q.j)}`));
}
const weiter = s => el('button.knopf.blau.breit.weiter', { onclick: () => geh(s) }, 'Weiter');
let frisch = false;
function flaechendetails(a) {
  const ganz = () => { a.radius = null; lastpunkte(); geaendert(true); }, kreis = () => { a.radius = kreisVor(a); lastpunkte(); geaendert(true); };
  return el('div', null, teil('Bereich', a.typ == 'sperre' ? 'Ein Kreis hält nur die Stelle frei, auf die du geklickt hast.' : a.typ == 'behalten' ? 'Mit einem Kreis bleibt nur die Stelle stehen, auf die du geklickt hast.' : 'Ein Kreis macht das Bauteil leichter, wenn nicht die ganze Fläche gebraucht wird. Er sitzt dort, wo du geklickt hast.', a.typ == 'lager' && 'Ein Lager an einer Fläche ist fest eingespannt, es hält Verschiebungen und Drehungen.'), wahlfeld([['ganz', 'Ganze Fläche'], ['kreis', 'Kreis']], a.radius ? 'kreis' : 'ganz', v => v == 'ganz' ? ganz() : kreis(), 'Bereich'),
    a.radius ? [el('h3', null, 'Mitte des Kreises'), vektor(a.mitte, ['X', 'Y', 'Z'], { name: 'Mitte', nach: () => { const q = gebietVon(a) && A.lot(a.flaeche, a.mitte); if (q) { a.mitte.splice(0, 3, ...q.p.map(x => +x.toFixed(4))); a.achse = q.n.map(x => +x.toFixed(6)); } lastpunkte(); }, neu: true })] : null,
    el('div.gruppe', null, a.radius && zeile('Radius', feld(a, 'radius', 'mm', { ueber: 0, name: 'Radius', neu: true })), zeile('Name', namensfeld(a)), a.typ == 'sperre' ? zeile(mit('Abstand', 'So weit hält das Bauteil von dieser Fläche Abstand. Die Ringe um Lager und Schrauben bleiben ganz.'), feld(a, 'wand', 'mm', { ueber: 0, name: 'Abstand zur Fläche' })) : zeile(mit(a.typ == 'behalten' ? 'Dicke' : 'Auflage', 'So viel Material bleibt unter der Fläche mindestens stehen.'), feld(a, 'wand', 'mm', { min: .5, name: 'Dicke der Auflage' }))));
}
const namensfeld = a => el('input.text', { value: a.name, 'aria-label': 'Name', onchange: e => { const alt = a.name, n = e.target.value.trim(); if (!n || auf().anschluesse.some(x => x !== a && x.name == n)) { e.target.value = alt; return melde('Der Name ist leer oder schon vergeben.'); } a.name = n; umbenannt(alt, n); geaendert(true); } });
/* Vorschläge für einen Lagerring, der kaum trägt: Fenster hinein oder kürzer. Beides ändert erst die Aufgabe, das Ergebnis bleibt stehen. */
const AUSSPAREN = 'Zwei Bunde an den Enden und Stege dazwischen bleiben, dazwischen ist der Ring offen. Die Bohrung behält Länge und Maß. Das Lager liegt dann nur noch auf einem Teil der Fläche an, ein Presssitz hält entsprechend weniger. Kläre das mit dem Lagerhersteller.';
function ringtipps(r) {
  const a = auf().anschluesse.find(a => a.name == r.name);
  const tipp = (titel, klein, knopf, k, neu, text, info) => el('div.zeile', null, el('span', { style: 'flex:1;min-width:0' }, mit(titel, ...info), el('small', null, klein)), el('button.textknopf', { onclick: () => { const alt = a[k]; a[k] = neu; geaendert(true); melde(`${text} Zum Übernehmen neu berechnen.`, { text: 'Rückgängig', tu: () => { a[k] = alt; geaendert(true); } }); } }, knopf));
  const last = `Der Ring wiegt ${gewicht(r.masse)} und trägt höchstens ${zahl(r.spannung, 0)} MPa.`;
  return !a ? [] : [r.fenster > 0 && !a.aussparen && tipp(`${r.name} aussparen`, `spart bis ${gewicht(r.fenster)}`, 'Aussparen', 'aussparen', true, `${r.name} bekommt Fenster im Ring.`, [last, AUSSPAREN]),
    r.spart > 0 && a.laenge > r.kurz && tipp(`${r.name} kürzen`, `${zahl(r.laenge, 0)} auf ${zahl(r.kurz, 0)} mm, spart bis ${gewicht(r.spart)}`, 'Kürzen', 'laenge', r.kurz, `${r.name} ist jetzt ${zahl(r.kurz, 0)} mm lang.`, [last, `Kürzen geht nur, wenn dein Lager mit ${zahl(r.kurz, 0)} mm auskommt.`])].filter(Boolean);
}
function einzelheiten(a) {
  const st = a.sitz == null ? 'starr' : a.sitz == 50000 ? 'buchse' : 'eigen', stuecke = [];
  if (a.typ == 'lager') stuecke.push(teil('Lagerart', ['Drehbar:', 'Hält alle Verschiebungen, dreht frei um die Bohrungsachse.'], ['Fest eingespannt:', 'Hält auch die Drehungen.']), wahlfeld([[true, 'Drehbar'], [false, 'Fest eingespannt']], a.dreht !== false, v => { a.dreht = v; geaendert(true); }, 'Lagerart'));
  if (a.typ != 'frei') stuecke.push(teil('Sitz', 'So nachgiebig ist, was in der Bohrung steckt.'), wahlfeld([['starr', 'Starr'], ['buchse', 'Stahlbuchse'], ['eigen', 'Eigene Härte']], st, v => { if (v == 'starr') delete a.sitz; else a.sitz = v == 'buchse' ? 50000 : 10000; geaendert(true); }, 'Sitz'));
  return el('div', null, stuecke, el('div.gruppe', null, zeile('Name', namensfeld(a)), a.typ != 'frei' && st == 'eigen' && zeile('Bettung', feld(a, 'sitz', 'N/mm³', { ueber: 0, name: 'Bettung' })), zeile(mit('Mindestwand', 'So dick ist der Ring um die Bohrung wenigstens. Wo er mehr braucht, legt Myzel von selbst Material an. Leer richtet er sich nach Verfahren und Durchmesser.'), feld(a, 'wand', 'mm', { min: 0, leer: a.typ == 'frei' ? '0' : S.werte?.ringe?.[a.name] != null ? glatt(S.werte.ringe[a.name]) : 'auto', name: 'Mindestwand', neu: true })), S.werte?.fenster?.includes(a.name) && zeile(mit('Ring aussparen', AUSSPAREN), schalter(!!a.aussparen, v => { if (v) a.aussparen = true; else delete a.aussparen; geaendert(true); }, 'Ring aussparen')), zeile('Radius', feld(a, 'radius', 'mm', { ueber: 0, name: 'Radius' })), zeile('Länge', feld(a, 'laenge', 'mm', { ueber: 0, name: 'Länge' })), zeile('Fase', feld(a, 'fase', 'mm', { min: 0, leer: 'auto', name: 'Fase' }))));
}
const dauer = s => s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${zahl(s / 3600, 1)} h`;

/* ---------- Rechenlauf ---------- */
function laufseite() {
  const L = S.lauf, u = 2 * Math.PI * 74;
  return [el('h2', null, 'Myzel wächst'), svg(`<svg class="ring" viewBox="0 0 168 168" role="img" aria-label="Fortschritt"><circle class="g" cx="84" cy="84" r="74"/><circle class="v" id="ring" cx="84" cy="84" r="74" stroke-dasharray="${u}" stroke-dashoffset="${u * (1 - L.zeigt)}"/><text x="84" y="93" id="prozent">${Math.floor(100 * L.zeigt)} %</text><text x="84" y="114" id="zeit">${dauer(L.t)}</text></svg>`),
    el('div.gruppe', { id: 'stand', hidden: !B.liste.length }, zeile('Masse jetzt', el('b', { id: 'masse' }, masse()))), el('button.knopf.rot.breit', { style: 'margin-top:14px', onclick: sicher(() => hol('stopp', {})) }, 'Abbrechen'), !S.start.menue && el('button.textknopf.mitte', { onclick: () => protokoll() }, 'Protokoll')];
}
const masse = () => { const b = B.liste.at(-1); return b ? gewicht(b.masse / 1000) : ''; };
// Eine Frage mit zwei Antworten. Liefert den Wert der gedrückten Antwort, beim Schließen null
const frage = (titel, text, antworten) => new Promise(fertig => {
  const zu = w => { k.classList.add('geht'); setTimeout(() => { k.close(); k.remove(); }, 170); fertig(w); };
  const k = el('dialog.frage', { 'aria-label': titel }, el('h2', null, titel), el('p', null, text), antworten.map(([w, t, s], i) => el('button.knopf.breit' + (i ? '' : '.blau'), { onclick: () => zu(w) }, t, el('small', null, s))), el('button.textknopf', { onclick: () => zu(null) }, 'Abbrechen'));
  k.addEventListener('cancel', e => { e.preventDefault(); zu(null); }); document.body.append(k); k.showModal();
});
// Dateien, die erst beim Holen entstehen. Fehlt etwas, kommt die Meldung statt eines leeren Downloads
async function erzeuge(name) {
  if (S.start.eigen) return sichern(name);
  const r = await fetch(`/api/datei?name=${name}&p=${encodeURIComponent(S.name)}&t=${encodeURIComponent(schluessel)}`); if (!r.ok) throw new Error((await r.json()).fehler);
  const a = el('a', { href: URL.createObjectURL(await r.blob()), download: decodeURIComponent(r.headers.get('Content-Disposition').split("''")[1]) }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 6e4);
}
// Der Nachweis rechnet noch einmal und zeichnet alle Ansichten, das dauert ein paar Sekunden
async function fkmBericht(e) {
  const k = e.currentTarget, t = k.querySelector('span'), alt = t.textContent; if (k.disabled) return;
  k.disabled = true; t.textContent = 'FKM-Bericht entsteht …';
  try { await sicher(erzeuge)('fkm.pdf'); } finally { k.disabled = false; t.textContent = alt; }
}
// Das fertige Rechenmodell mit Netz, Lagern und Lasten für ein anderes Programm
function femWaehlen() {
  const zu = () => { k.classList.add('geht'); setTimeout(() => { k.close(); k.remove(); }, 170); };
  const nimm = async p => { zu(); await erzeuge(`fem_${p.key}`); };
  const k = el('dialog.frage.fem', { 'aria-label': 'Input für FEM-Programme' }, el('h2', null, 'Input für FEM-Programme'), el('p', null, 'Netz, Werkstoff, Lager und Lasten in mm, N und MPa.'), el('div.gruppe', null, S.start.fem.map(p => el('button.zeile.wahl', { onclick: sicher(() => nimm(p)) }, el('span', null, p.titel, p.text && el('small', null, p.text)), herunter()))), el('button.textknopf', { onclick: zu }, 'Abbrechen'));
  k.addEventListener('cancel', e => { e.preventDefault(); zu(); }); k.addEventListener('click', e => { if (e.target == k) zu(); }); document.body.append(k); k.showModal(); k.tabIndex = -1; k.focus();      // sonst trägt der erste Eintrag von selbst einen Rahmen
}
const starten = sicher(async () => {
  if (zugleich() && !S.P.nacheinander && !fehler().length) {
    const w = await frage('Wirken die Kräfte gleichzeitig?', `${auf().lasten.length} Lastfälle greifen an derselben Stelle an. Zusammen belasten sie das Teil stärker als jeder für sich.`, [['zugleich', 'Gleichzeitig', 'Ein Lastfall mit allen Kräften'], ['nacheinander', 'Nacheinander', 'Das Teil hält jede Kraft nur einzeln aus']]);
    if (!w) return; if (w == 'zugleich') fasseZusammen(); else S.P.nacheinander = true;
  }
  await speichern(); if (fehler().length) return geh('rechnen'); await hol('rechnen', {}); S.ergebnis = null; verfolge(); geh('rechnen'); });
function verfolge() { if (S.lauf?.zustand == 'rechnet') return; S.lauf = { projekt: S.name, zustand: 'rechnet', n: 0, anteil: 0, zeigt: 0, tempo: 0, seit: 0, bei: 0, t: 0, erst: true }; B.leere(); B.live = true; horch(S.lauf); laufe(S.lauf); }
// Der Rechenkern meldet sich nur alle paar Sekunden bis Minuten. Dazwischen läuft die Anzeige im gemessenen Tempo weiter, nie mehr als einen Schritt voraus
function laufe(L) {
  let vor = 0, uhr = 0;
  const schritt = t => {
    if (S.lauf !== L || L.zustand != 'rechnet') return; const dt = Math.min(1, (t - vor) / 1000 || 0); vor = t;
    const ziel = Math.min(.995, L.anteil + Math.min(L.tempo * (t - L.seit) / 1000, L.sprung || 0)), v = Math.max(L.tempo, (ziel - L.zeigt) / 2.5); L.zeigt = Math.max(L.zeigt, Math.min(ziel, L.zeigt + v * dt));
    if (t - uhr > 90 && S.name == L.projekt) {
      uhr = t; const p = `${Math.floor(100 * L.zeigt)} %`, setz = (k, x) => { const e = $(k); if (e && e.textContent != x) e.textContent = x; };
      if ($('#ring')) { $('#ring').style.strokeDashoffset = 2 * Math.PI * 74 * (1 - L.zeigt); setz('#prozent', p); setz('#zeit', dauer(L.t + (t - L.da) / 1000 || 0)); } setz('#los', `Rechnet, ${p}`); setz('#tab-rechnen small', p);
    }
    requestAnimationFrame(schritt);
  };
  requestAnimationFrame(schritt);
}
function weiterBis(L, a, t) { if (a <= L.anteil) return; if (L.seit) { const v = (a - L.anteil) / Math.max(.3, t - L.bei); L.tempo = L.tempo ? .7 * L.tempo + .3 * v : v; L.sprung = Math.max(.6 * (L.sprung || 0), a - L.anteil); } L.anteil = a; L.bei = t; L.seit = performance.now(); }
// Was der Rechenkern schreibt. Am Mac im Menü Hilfe
const protokoll = sicher(async () => {
  if (!S.P || $('#protokoll')) return; const name = S.name, text = el('pre', { tabindex: 0 }), k = el('dialog', { id: 'protokoll', 'aria-label': 'Protokoll' }, el('div.kopf', null, el('h2', null, 'Protokoll'), el('button.klein-rund', { 'aria-label': 'Schließen', onclick: () => k.close() }, kreuz())), text);
  const hole = async () => { const { zeilen } = await hol('protokoll', undefined, name), da = text.scrollTop + text.clientHeight > text.scrollHeight - 20; const t = zeilen.length ? zeilen.join('\n') : 'Noch keine Rechnung.'; if (text.textContent != t) { text.textContent = t; if (da) text.scrollTop = 1e9; } };
  await hole(); document.body.append(k); k.showModal(); text.scrollTop = 1e9; kopfzeile(); const takt = setInterval(() => { if (S.lauf?.zustand == 'rechnet' && S.lauf.projekt == name) hole().catch(() => 0); }, 1500);
  k.addEventListener('click', e => { if (e.target == k) k.close(); }); k.addEventListener('close', () => { clearInterval(takt); k.remove(); kopfzeile(); });
});
async function horch(L) {
  let aus = 0;
  while (S.lauf === L) {
    try {
      const r = await hol(`stand?ab=${L.n}`); aus = 0; L.n = r.n; L.projekt = r.projekt; const bilder = [];
      for (const z of r.zeilen) { if (z.t != null) L.t = z.t; if (z.t != null) L.da = performance.now(); if (z.phase) weiterBis(L, z.anteil, z.t); if (z.vorschau?.nr) bilder.push({ ...z.vorschau, t: z.t }); if (z.fehler) L.fehler = z.fehler; }
      if (r.zeilen.length < 500) L.zustand = r.zustand;
      if (L.erst) { L.zeigt = L.anteil; if (r.zeilen.length < 500) L.erst = false; }
      if (S.name == L.projekt && bilder.length) { if (B.dazu(bilder)) szene(); if ($('#masse')) { $('#masse').textContent = masse(); $('#stand').hidden = false; } }
      if (L.zustand != 'rechnet') { fertig(L); return; }
    } catch (e) { if (++aus == 5) melde(e.message); }
    await new Promise(f => setTimeout(f, 350));
  }
}
async function fertig(L) {
  if (S.name != L.projekt) return melde(L.zustand == 'fertig' ? `${L.projekt}: Rechnung fertig.` : `${L.projekt}: ${L.fehler || 'abgebrochen'}`);
  const e = (await hol('ergebnis', undefined, L.projekt)).ergebnis; if (S.name != L.projekt) return; S.ergebnis = e; K.frisch();
  if (L.zustand == 'fertig') { await ergebnisLaden(); if (S.name == L.projekt) geh('ergebnis'); return; }
  B.leere(); A.setze('form', null); geh('rechnen'); if (L.zustand == 'fehler') melde(L.fehler); if (e) { await ergebnisLaden(); await verlaufLaden(); }
}
async function verlaufLaden() { const n = S.name, r = await hol('verlauf'); if (S.name == n && !B.liste.length) { B.dazu(r.bilder); szene(); } }
async function ergebnisLaden() { A.setze('form', null); A.setze('verschoben', null); if (!S.ergebnis) return; const n = S.name, d = await hol('ergebnisnetz'); if (S.name != n || !S.ergebnis) return; S.skala = [0, 1]; V.leere(); if (S.zeig.weg) V.lade(); A.netz('spannung', d, { farbe: METALL }); const { s, k, ...o } = d; A.netz('form', o, { farbe: METALL }); S.zeig.spannung ??= true;
  A.setze('knick', null); if (k) { const P = zerlege(d.p, Float32Array), K = zerlege(k, Float32Array), g = .06 * A.g; for (let i = 0; i < P.length; i++) P[i] += g * K[i]; A.netz('knick', { ...o, p: P }, { farbe: [.98, .55, .16] }); } }

/* ---------- 3D ---------- */
function szene() {
  if (!S.P) return;
  const in3 = S.schritt, rechnet = S.lauf?.zustand == 'rechnet' && S.lauf.projekt == S.name, fertigTeil = !!S.ergebnis && NACH.includes(in3), waechst = rechnet && in3 == 'rechnen', leiste = B.liste.length > 0 && (waechst || (fertigTeil && !!S.zeig.aufbau)), form = fertigTeil || leiste;
  B.sichtbar(leiste, waechst); rand(); if (leiste && (B.live || !A.teile.has('bau'))) B.zeige(B.live ? B.liste.length - 1 : Math.max(0, B.i)); A.zeige('bau', leiste); A.zeige('weg', leiste && B.farbig);
  A.zeige('raum', !form); A.zeige('hauch', form && S.zeig.bauraum && (!fertigTeil || leiste)); A.zeige('kanten', S.zeig.bauraum && (!fertigTeil || leiste));
  const knickt = fertigTeil && !leiste && !!S.zeig.knick && A.teile.has('knick'), weg = fertigTeil && !leiste && !knickt && V.an && A.teile.has('verschoben'); A.zeige('knick', knickt); A.zeige('verschoben', weg); A.zeige('form', fertigTeil && !leiste && !knickt && !weg && !S.zeig.spannung); A.zeige('spannung', fertigTeil && !leiste && !knickt && !weg && S.zeig.spannung);
  const her = in3 == 'herstellung' && !!H.bild; for (const k of A.teile.keys()) if (k.startsWith('h_')) A.zeige(k, her); if (her) for (const k of ['form', 'spannung', 'knick', 'verschoben', 'hauch', 'kanten']) A.zeige(k, false);
  const messung = weg && !her ? V.marken(A.g) : { kugeln: [], schilder: [] }; A.koerper('messpunkte', messung.kugeln, dunkel.matches ? [.95, .96, .98] : [.12, .13, .16]);
  const an = auf().anschluesse, zyl = a => Ansicht.zylinder(a.mitte, einheit(a.achse), a.radius * .985, a.laenge * 1.02, a.halblaenge ? { l: a.halblaenge, d: a.richtung } : null), z = S.zeig.lasten && !fertigTeil;
  const flach = a => a.radius ? Ansicht.zylinder(a.mitte, einheit(a.achse), a.radius, (gebietVon(a)?.eben ?? true ? .008 : .03) * A.g) : A.gebiet(a.flaeche, .003 * A.g), form3 = a => a.form == 'flaeche' ? flach(a) : zyl(a);
  A.koerper('lager', z ? an.filter(a => a.typ == 'lager').map(form3) : [], BLAU(), .92); A.koerper('last', z ? an.filter(a => a.typ == 'last').map(form3) : [], ORANGE, .92); A.koerper('sperre', z ? an.filter(a => a.typ == 'sperre').map(form3) : [], dunkel.matches ? [.93, .30, .32] : [.77, .07, .16], .92); A.koerper('behalten', z ? an.filter(a => a.typ == 'behalten').map(form3) : [], dunkel.matches ? [.25, .76, .45] : [.10, .55, .30], .92);
  const hell = in3 == 'anschluesse' && S.fw?.neu ? [S.fw.neu.id] : in3 == 'lasten' ? [...new Set(auf().lasten.map(l => systemVon(l)?.aus.id).filter(i => i != null))] : [];
  A.koerper('neuflaeche', hell.map(i => A.gebiet(i, .003 * A.g)), dunkel.matches ? [.55, .74, 1] : [.10, .42, .92], in3 == 'lasten' ? .35 : .75);
  const offen = in3 == 'anschluesse' ? S.P.bohrungen.filter(b => !fuellung(b) && (!anschlussZu(b) || anschlussZu(b).typ == 'frei')) : [];
  A.koerper('gefuellt', (S.P?.bohrungen || []).filter(b => z && fuellung(b)).map(b => zyl(b)), GRAU, 1);
  A.koerper('offen', offen.map(b => zyl({ ...b, radius: b.radius * 1.005 })), GRAU, .55);
  const w = in3 == 'anschluesse' && S.wahl != null ? S.P.bohrungen[S.wahl] : null; A.koerper('gewaehlt', w ? [-1, 1].map(r => Ansicht.reif(w.mitte.map((x, k) => x + r * w.achse[k] * w.laenge * .51), w.achse, w.radius + .012 * A.g, .005 * A.g, w.halblaenge ? { l: w.halblaenge, d: w.richtung } : null)) : [], dunkel.matches ? [.55, .74, 1] : [.10, .42, .92]);
  const P = [], schild = [], g = A.g, fmax = Math.max(1e-9, ...auf().lasten.map(l => Math.hypot(...l.kraft)));
  if (z) for (const l of auf().lasten) {
    const F = Math.hypot(...l.kraft), M = Math.hypot(...(l.moment || [0, 0, 0]));
    if (F > 0) { const e = einheit(l.kraft), lang = g * (.12 + .14 * F / fmax); P.push(Ansicht.pfeil(l.punkt, l.punkt.map((x, k) => x + lang * e[k]), g * .0062)); schild.push({ p: l.punkt.map((x, k) => x + (lang + .03 * g) * e[k]), text: `${zahl(F, 0)} N`, art: 'last' }); }
    if (M > 0) P.push(Ansicht.ring(l.punkt, einheit(l.moment), g * .07, g * .005));
  }
  A.koerper('pfeile', P, ORANGE);
  // Kopplung: Striche vom Angriffspunkt zu den Stellen, sobald eine Fläche dranhängt oder der Punkt frei liegt
  const N = z && in3 == 'lasten' ? auf().lasten.filter(l => anFlaeche(l) || !l.auto) : [], stab = (p, q) => { const d = q.map((x, k) => x - p[k]), L = Math.hypot(...d); return L > 1e-3 * g ? Ansicht.zylinder(p.map((x, k) => (x + q[k]) / 2), d.map(x => x / L), .002 * g, L) : null; };
  A.koerper('kopplung', N.flatMap(l => [Ansicht.kugel(l.punkt, .009 * g), ...lastBohrungen().filter(a => l.an.includes(a.name)).flatMap(a => randpunkte(a).map(q => stab(l.punkt, q)))]).filter(Boolean), ORANGE, .8);
  const K = z && in3 == 'lasten' ? auf().lasten.filter((l, i, L) => systemVon(l) && !L.slice(0, i).some(q => q.system == l.system && q.punkt.join() == l.punkt.join())) : [];
  [0, 1, 2].forEach(k => A.koerper('kos' + k, K.map(l => Ansicht.pfeil(l.punkt, l.punkt.map((x, i) => x + .17 * g * achsenVon(l)[k][i]), .0042 * g)), ACHSFARBE[k])); for (const l of K) [0, 1, 2].forEach(k => schild.push({ p: l.punkt.map((x, i) => x + .195 * g * achsenVon(l)[k][i]), text: 'XYZ'[k], art: 'achse' }));
  const ft = fertigTeil && !leiste && !her && S.zeig.fertigung ? S.ergebnis.fertigung : null, art = a => ft ? ft.marken.filter(m => a.includes(m.art)).map(m => Ansicht.kugel(m.ort, .016 * g)) : [];
  A.koerper('speiser', art(['speiser']), [.95, .55, .10], .9); A.koerper('maengel', art(['wand', 'hinterschnitt']), [.90, .16, .20], .9); ft?.marken.forEach(m => schild.push({ p: m.ort, text: m.text, art: m.art == 'speiser' ? 'speiser' : 'mangel' }));
  const zug = ft?.zug || (in3 == 'fertigung' && S.start.verfahren.find(v => v.key == auf().fertigung?.verfahren)?.zug ? { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] }[auf().fertigung.zug] || (Array.isArray(auf().fertigung.zug) && Math.hypot(...auf().fertigung.zug) > 0 ? einheit(auf().fertigung.zug) : null) : null);
  const o = ft?.teilung?.ort || A.box[0].map((x, k) => (x + A.box[1][k]) / 2); A.koerper('zug', zug ? [1, -1].map(r => Ansicht.pfeil(o.map((x, k) => x + r * .22 * g * zug[k]), o.map((x, k) => x + r * .42 * g * zug[k]), .006 * g)) : [], [.45, .35, .85]);
  A.koerper('teilung', zug && (ft?.teilung?.eben ?? true) ? [Ansicht.zylinder(o, zug, .42 * g, .002 * g)] : [], [.45, .35, .85], .16);
  if (z && (in3 == 'anschluesse' || in3 == 'lasten')) an.filter(a => a.typ != 'frei').forEach(a => schild.push({ p: mitteAnschluss(a).map((x, k) => x + a.achse[k] * ((a.laenge || 0) / 2 + .02 * g)), text: a.name, art: a.typ }));
  if (!fertigTeil) { const [lo, hi] = A.box, o = lo.map((x, k) => x - .06 * g); [0, 1, 2].forEach(k => { const e = [0, 0, 0]; e[k] = 1; A.koerper('achse' + k, [Ansicht.pfeil(o, o.map((x, i) => x + .11 * g * e[i]), .0028 * g)], ACHSFARBE[k]); schild.push({ p: o.map((x, i) => x + .135 * g * e[i]), text: 'XYZ'[k], art: 'achse' }); }); } else [0, 1, 2].forEach(k => A.setze('achse' + k, null));
  A.beschrifte([...messung.schilder, ...schild]);
  A.waehlbar = in3 == 'anschluesse' || S.ziel || in3 == 'lasten' && !auf().lasten.length ? S.P.bohrungen : [];
  $('#skala').hidden = !(fertigTeil && !leiste && !her && (S.zeig.spannung || weg) && !knickt); if (fertigTeil) skala();
  blickMalen(leiste);
}
// Farbskala: die obere Hälfte ziehen verschiebt die obere Grenze, die untere Hälfte die untere. Doppelklick stellt sie zurück
function skala() {
  const E = S.ergebnis, k = $('#skala'), [u, o] = S.skala ||= [0, 1];
  if (V.an && A.teile.has('verschoben') && !S.zeig.knick) {      // Verschiebung in mm, bei einem Anteil auch negativ
    const w = V.bis - V.von, st = Math.min(4, Math.max(0, 2 - Math.floor(Math.log10((o - u) * w)))); A.smin = u * w; A.smax = o * w;
    k.replaceChildren(el('i'), el('div', null, ...[1, .75, .5, .25, 0].map(q => el('span', null, `${zahl(V.von + (u + q * (o - u)) * w, st)}${q == 1 ? ' mm' : ''}`)))); return A.neu();
  }
  const anteil = E.nachweis.some(x => x.ermuedung || x.fkm), f = anteil ? 100 : E.grenze, st = (o - u) * f < 8 ? ((o - u) * f < .8 ? 2 : 1) : 0;
  A.smin = u * E.grenze; A.smax = o * E.grenze; k.replaceChildren(el('i'), el('div', null, ...[1, .75, .5, .25, 0].map(q => el('span', null, `${zahl((u + q * (o - u)) * f, st)}${anteil ? ' %' : q == 1 ? ' MPa' : ''}`)))); A.neu();
}
function skalaZiehen() {
  const k = $('#skala'); let z = null;
  k.onpointerdown = e => { if (e.button) return; const r = k.getBoundingClientRect(); z = { y: e.clientY, h: r.height, oben: e.clientY < r.top + r.height / 2, von: [...S.skala] }; k.setPointerCapture(e.pointerId); e.preventDefault(); };
  k.onpointermove = e => { if (!z || !S.ergebnis) return; const d = (e.clientY - z.y) / z.h, [u, o] = z.von; S.skala = z.oben ? [u, Math.min(10, u + Math.max(.01, (o - u) * Math.exp(-1.8 * d)))] : [Math.max(0, Math.min(o - .01, u - d * (o - u))), o]; skala(); };
  k.onpointerup = k.onpointercancel = () => { z = null; }; k.ondblclick = () => { S.skala = [0, 1]; skala(); };
}
const einheit = v => { const l = Math.hypot(...v) || 1; return v.map(x => x / l); };
let blickwas = '';
function blickMalen(leiste) {
  const E = NACH.includes(S.schritt) && !(S.schritt == 'herstellung' && H.bild) && S.ergebnis, um = k => () => { S.zeig[k] = !S.zeig[k]; szene(); }, dreh = r => () => { tipp(); A.richtung(r); };
  const L = [...['X', 'Y', 'Z'].map(r => [r, null, dreh(r), `Blick längs ${r}`]), ['Schräg', null, dreh('iso')], ['Einpassen', null, () => A.mitte()], !H.zeigt && null, leiste && ['Änderungen', B.farbig, () => { B.faerbe(!B.farbig); szene(); }], E && B.liste.length > 0 && ['Aufbau', !!S.zeig.aufbau, () => { S.zeig.aufbau = !S.zeig.aufbau; if (S.zeig.aufbau) B.i = -1; szene(); if (S.zeig.aufbau) B.spiele(); }],
    E && !leiste && E.fertigung && ['Fertigung', !!S.zeig.fertigung, um('fertigung')], E && !leiste && A.teile.has('knick') && ['Knickform', !!S.zeig.knick, um('knick')], E && !leiste && ['Verschiebung', V.an, () => { if (!V.an) { S.zeig.knick = false; S.skala = [0, 1]; } else S.skala = [0, 1]; V.zeige(!V.an); }], E && !leiste ? ['Spannung', !!S.zeig.spannung && !V.an, () => { S.skala = [0, 1]; if (V.an) { S.zeig.spannung = true; V.zeige(false); } else um('spannung')(); }] : !H.zeigt && ['Bauraum', S.zeig.bauraum, um('bauraum')]].filter(x => x !== false && x !== undefined);
  const was = L.map(x => x ? x[0] : '|').join(); if (was != blickwas) $('#blick').replaceChildren(...L.map(x => x ? el('button', { title: x[3] || null }, x[0]) : el('i'))); blickwas = was;      // stehen bleiben, solange es dieselben Knöpfe sind: sonst bricht das Zurückfedern ab
  L.forEach((x, i) => { if (!x) return; const b = $('#blick').children[i]; b.onclick = x[2]; x[1] == null ? b.removeAttribute('aria-pressed') : b.setAttribute('aria-pressed', String(!!x[1])); });
}
function rand() { const schmal = innerWidth <= 760; A.rand = schmal ? { l: 0, r: 0, o: 166, u: innerHeight * .52 + (S.P && !B.kasten.hidden ? 100 : 8) } : { l: S.P ? (innerWidth <= 900 ? 358 : 402) : 0, r: 20, o: 76, u: S.P && !B.kasten.hidden ? 160 : 70 }; A.neu(); }

/* ---------- Rahmen ---------- */
// Unter jedem Schritt steht, was dort gerade gilt
function stand(k) {
  const n = fehler(k).length, a = auf(), gesetzt = a.anschluesse.filter(a => a.typ != 'frei').length, F = a.lasten.map(l => Math.hypot(...l.kraft)), M = Math.max(0, ...a.lasten.map(l => Math.hypot(...(l.moment || [0])))), kraft = F => F < 1000 ? `${zahl(F, 0)} N` : `${zahl(F / 1000, F < 1e5 ? 1 : 0)} kN`, laeuft = S.lauf?.zustand == 'rechnet' && S.lauf.projekt == S.name;
  if (n) return { anschluesse: gesetzt ? 'unvollständig' : 'noch keine', lasten: a.lasten.length ? 'unvollständig' : 'noch keine', werkstoff: fehler(k).every(m => m.offen) && (a.werkstoff.name ? 'Nachweis offen' : 'noch offen'), fertigung: fehler(k).every(m => m.offen) && 'noch offen' }[k] || 'bitte prüfen';
  return { bauraum: `${zahl(S.volumen / 1000, S.volumen < 1e4 ? 2 : 0)} cm³`, anschluesse: gesetzt ? `${gesetzt} gesetzt` : 'noch keine', lasten: F.length > 1 ? `${F.length} Fälle` : F[0] > 0 ? kraft(F[0]) : M > 0 ? `${zahl(M / 1000, 0)} Nm` : 'noch keine', werkstoff: a.werkstoff.name, fertigung: S.start.verfahren.find(v => v.key == a.fertigung?.verfahren)?.titel || 'noch offen',
    rechnen: laeuft ? `${Math.floor(100 * S.lauf.zeigt)} %` : { entwurf: 'Entwurf', standard: 'Standard', fein: 'Fein' }[S.P.stufe], ergebnis: S.ergebnis ? (S.ergebnis.veraltet ? 'veraltet' : gewicht(S.ergebnis.masse)) : 'offen', kosten: K.stand(), herstellung: H.stand() }[k];
}
function schritteMalen() {
  const N = $('#schritte');
  if (!N.children.length) N.append(el('i.daumen'), ...SCHRITTE.map(([k, t]) => el('button', { role: 'tab', id: 'tab-' + k, onclick: () => geh(k) }, el('span', null, el('b', null, t), el('small')))));
  for (const [k] of SCHRITTE) { const b = $('#tab-' + k), s = b.querySelector('small'), t = stand(k); b.setAttribute('aria-selected', String(k == S.schritt)); b.disabled = NACH.includes(k) && !S.ergebnis; if (s.textContent != t) s.textContent = t; b.title = t; s.classList.toggle('offen', fehler(k).length > 0 || (k == 'ergebnis' && !!S.ergebnis && (S.ergebnis.veraltet || !S.ergebnis.bestanden))); }
  daumen();
  const L = S.lauf?.zustand == 'rechnet' && S.lauf.projekt == S.name; $('#los').textContent = L ? `Rechnet, ${stand('rechnen')}` : 'Berechnen'; $('#los').onclick = L ? () => geh('rechnen') : () => fehler().length ? (geh(fehler()[0].schritt), melde(fehler()[0].text)) : geh('rechnen');
}
function daumen() {
  const b = $('#tab-' + S.schritt), d = $('.daumen'); if (!b || !b.offsetWidth) return; d.style.width = `${b.offsetWidth}px`; d.style.transform = `translateX(${b.offsetLeft}px)`; if (innerWidth <= 760) b.scrollIntoView({ block: 'nearest', inline: 'center' });
  if (S.start?.mac) kopfzeile();
}
// Am Mac sind Kopfzeile und Titelleiste eins: wo kein Knopf ist, lässt sich das Fenster ziehen
let leiste = '', kopfuhr = null, meldet = false, nochmal = false;
window.vollbild = v => { document.body.classList.toggle('voll', v); if (S.P) daumen(); kopfzeile(); };      // ruft das Mac-Fenster: im Vollbild fehlen die drei Knöpfe
// Die Menüleiste am Mac fragt hier, was gerade geht, und ruft window.menue
const menuestand = () => ({ projekt: !!S.P, ergebnis: !!S.ergebnis && !!S.P, rechnet: S.lauf?.zustand == 'rechnet', seite: S.schritt, dialog: !!document.querySelector('dialog[open]') });
async function kopfzeile() { if (!S.start?.mac && !S.start?.menue) return; if (meldet) { nochmal = true; return; } const r = [...document.querySelectorAll('body>header>*,dialog[open]')].map(e => e.getBoundingClientRect()).filter(r => r.width && r.top < 72).map(r => [Math.floor(r.left), Math.ceil(r.right)]), m = menuestand(), t = JSON.stringify([r, m]); if (t == leiste) return; meldet = true; try { await hol('kopf', { belegt: r, menue: m }); leiste = t; } catch { } meldet = false; if (nochmal) { nochmal = false; kopfzeile(); } }      // immer nur eine Meldung unterwegs, sonst überholt eine alte die neue
let gemalt;
function male() {
  const t = $('#tafel'), y = t.scrollTop, zurueck = gemalt == S.schritt ? merkeFeld(t) : null;
  if (S.schritt == 'kosten') K.frisch(); if (S.schritt == 'herstellung' && !H.d && !H.fehler) H.frisch();
  t.replaceChildren(...SEITEN[S.schritt]().flat(9).filter(Boolean)); t.scrollTop = y; schritteMalen(); hinweiseMalen(); gleite(t); rollt(); gemalt = S.schritt; frisch = false;
  zurueck?.();      // wer mit der Tabulatortaste arbeitet, bleibt an seiner Stelle
}
const quelle = t => t.replace(/\[B\]/g, 'Bralla').replace(/\[P\]/g, 'Batesville Products').replace(/\[H\]/g, 'Protolabs Network').replace(/\[F\]/g, 'FKM-Richtlinie').replace(/(Bralla|Products|Network|Richtlinie)( Tab\.)/g, '$1,$2');
const rollt = () => { const t = $('#tafel'); t.classList.toggle('oben', t.scrollTop > 6); t.classList.toggle('rollt', t.scrollTop + t.clientHeight < t.scrollHeight - 4); };
let seitenuhr;
function geh(s) {
  const T = $('#tafel'), i = k => SCHRITTE.findIndex(q => q[0] == k); if (s != S.schritt) { T.classList.remove('wechselt'); T.offsetWidth; T.style.setProperty('--seite', i(s) < i(S.schritt) ? -1 : 1); T.classList.add('wechselt'); clearTimeout(seitenuhr); seitenuhr = setTimeout(() => T.classList.remove('wechselt'), 1100); }
  const her = H.zeigt; S.schritt = s; S.ziel = null; T.scrollTop = 0; male(); szene(); if (s == 'herstellung') { H.frisch(); if (H.zeigt) H.einpassen(); } else if (her) H.zurueck();
}

function aufmachen(d) {
  $('#meldung').hidden = true; K.leere(); H.leere();
  S.name = d.name; S.P = d.projekt; S.meldungen = d.meldungen; S.werte = d.werte; S.ergebnis = d.ergebnis; S.wahl = S.fw = null; S.flaechen = d.netz.flaechen; S.zeig = { bauraum: true, lasten: true };
  for (const a of auf().anschluesse) if (a.bohrung == null && a.form != 'flaeche') { const i = S.P.bohrungen.findIndex((b, i) => passt(a, b) && !auf().anschluesse.some(x => x.bohrung === i)); if (i >= 0) a.bohrung = i; }
  document.body.classList.remove('leer'); $('.marke span').textContent = d.name; document.title = `${d.name} | Myzel`;
  for (const k of [...A.teile.keys()]) A.setze(k, null);
  const V = zerlege(d.netz.p, Float32Array), I = zerlege(d.netz.i, Uint32Array), h = kantig(V, I); A.gebiete = { V, I, F: zerlege(d.netz.f, Uint32Array) };
  for (const b of S.P.bohrungen) S.flaechen.forEach(g => { if (g.eben) return; const q = g.punkt.map((x, k) => x - b.mitte[k]), l = q.reduce((s, x, k) => s + x * b.achse[k], 0), r = Math.sqrt(Math.max(0, q.reduce((s, x) => s + x * x, 0) - l * l)); if (Math.abs(l) <= b.laenge / 2 && Math.abs(r - b.radius) < .03 * b.radius + .02) g.bohrung = true; });
  let v = 0; for (let i = 0; i < I.length; i += 3) { const [a, b, c] = [I[i] * 3, I[i + 1] * 3, I[i + 2] * 3]; v += V[a] * (V[b + 1] * V[c + 2] - V[b + 2] * V[c + 1]) - V[a + 1] * (V[b] * V[c + 2] - V[b + 2] * V[c]) + V[a + 2] * (V[b] * V[c + 1] - V[b + 1] * V[c]); }
  S.volumen = Math.abs(v) / 6;
  A.setze('raum', { P: h.P, Q: h.Q, farbe: [.80, .84, .90], deckt: .30 }); A.setze('hauch', { P: h.P, Q: h.Q, farbe: [.72, .75, .80], deckt: .10 }); A.setze('kanten', { P: h.L, Q: h.L, farbe: [.45, .48, .54], deckt: .55, linien: true });
  A.einpassen(V); A.richtung('iso', true); B.leere(); rand();
  if (d.rechnet) { S.lauf = null; verfolge(); } else if (S.ergebnis) verlaufLaden().catch(() => 0);
  if (S.ergebnis) sicher(async () => { await ergebnisLaden(); szene(); })();
  geh(d.rechnet ? 'rechnen' : S.ergebnis ? 'ergebnis' : 'bauraum'); K.frisch();
}
async function heim() {
  if (S.P) await speichern(); S.P = S.name = null; B.leere(); B.sichtbar(false); document.body.classList.add('leer'); $('.marke span').textContent = 'Myzel'; document.title = 'Myzel'; $('#skala').hidden = true;
  for (const k of [...A.teile.keys()]) A.setze(k, null); A.beschrifte([]); A.waehlbar = [];
  S.start = await hol('start'); document.body.classList.toggle('mac', !!S.start.mac); document.body.classList.toggle('eigen', !!S.start.eigen); document.body.classList.toggle('menue', !!S.start.menue); if (S.start.mac || S.start.menue) { kopfzeile(); kopfuhr ??= setInterval(kopfzeile, 500); }
  $('#projekte').replaceChildren(...(S.start.projekte.length ? [el('h3', null, 'Projekte'), el('div.gruppe', null, S.start.projekte.map(p => el('button.zeile.wahl', { onclick: sicher(async () => aufmachen(await hol('oeffnen', { name: p.name }))) }, el('span', { style: 'flex:1;min-width:0' }, p.name, el('small', null, new Date(p.zeit * 1000).toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' }))), p.name == S.start.rechnet ? el('b', null, 'rechnet …') : p.masse && el('b', null, gewicht(p.masse)), pfeil())))] : []));
}
// Im eigenen Fenster öffnet Myzel die Dateidialoge des Systems. Die bleiben beliebig lange offen, darum wird nachgefragt statt gewartet
async function dialog(was) { const { nr } = await hol('dialog', was); for (;;) { const r = await hol(`dialog?nr=${nr}`); if (r.fehler) throw new Error(r.fehler); if (r.fertig) return r.wert; } }
const waehlen = sicher(async () => { const d = await dialog({ art: 'bauraum' }); if (d) aufmachen(d); });
const sichern = sicher(async name => { const p = await dialog({ art: 'sichern', name }); if (p) melde(`Gesichert: ${p}`); });
const laden = sicher(async f => { if (!f) return; if (/\.json$/i.test(f.name)) return W.hole(f); if (!/\.(stp|step|stl|mycel)$/i.test(f.name)) throw new Error('Bitte eine STEP-, STL- oder Mycel-Datei wählen.'); if (S.P) await speichern(); aufmachen(await hol(`${/\.mycel$/i.test(f.name) ? 'projektdatei' : 'bauraum'}?name=${encodeURIComponent(f.name)}`, f)); });
// Das ganze Projekt als eine Datei. Im Browser landet sie bei den Downloads
const ablegen = sicher(async unter => {
  if (!S.P) return; await speichern();
  if (!S.start.eigen) return el('a', { href: `/api/projektdatei?p=${encodeURIComponent(S.name)}&t=${encodeURIComponent(schluessel)}`, download: '' }).click();
  const p = await dialog({ art: 'projekt_sichern', unter }); if (p) melde(`Gesichert: ${p}`);
});

(async () => {
  skalaZiehen();
  A = new Ansicht($('#bild'), $('#schilder'), fehlt => { $('#ohnebild').hidden = !fehlt; });
  B = new Aufbau($('#aufbau'), A, nr => hol(`bild?nr=${nr}`), () => 0);
  K = new Kosten({ S, hol, melde, feld, klapp, wahlfeld, geaendert, bald, speichern, tipp, sicher, sichern, schritte: schritteMalen, verweis: n => `/api/datei?name=${n}&p=${encodeURIComponent(S.name)}&t=${encodeURIComponent(schluessel)}` });
  W = new Stoffe({ S, hol, melde, dialog, tipp, sicher, verweis: a => `/api/${a}?t=${encodeURIComponent(schluessel)}`, nimm: (v, dicke) => { uebernimm(auf().werkstoff, v, dicke); geaendert(true); }, nach: () => { if (S.P) { bald(); K.frisch(); } } });
  addEventListener('keydown', e => { if (e.key == ' ' && !B.kasten.hidden && !W.k.open && !e.target.closest?.('input:not(#stelle),select,button,summary,label')) { e.preventDefault(); B.t.spiel.click(); } });
  H = new Herstellen({ S, A: () => A, hol, melde, feld, klapp, wahlfeld, auswahl, schalter, geaendert, bald, szene, tipp, sicher, sichern, speichern, zeichen, schritte: schritteMalen, verweis: n => `/api/datei?name=${n}&p=${encodeURIComponent(S.name)}&t=${encodeURIComponent(schluessel)}` });
  V = new Messen({ S, A: () => A, hol, melde, klapp, wahlfeld, auswahl, schalter, vektor, geaendert, bald, szene, tipp, oeffne: k => offen.add(k) });
  A.klick = (i, wo) => {
    if (S.schritt == 'herstellung') return; if (NACH.includes(S.schritt)) return V.klick(wo);
    if (S.schritt == 'lasten' && (S.ziel || !auf().lasten.length)) {
      const b = S.P.bohrungen[i], t = b ? null : wo(); if (!b && !t) return;
      if (!S.ziel) { neueLast(); if (!koppleAn(auf().lasten[0], b, t)) { auf().lasten = []; return; } tipp(); return geaendert(true); }
      if (S.art == 'koppeln') { if (!koppleAn(S.ziel, b, t)) return; S.ziel = null; tipp(); return geaendert(true); }
      if (S.art == 'punkt') { S.ziel.auto = false; S.ziel.punkt = (b ? b.mitte : t.p).map(x => rund(x, 3)); S.ziel = null; tipp(); return geaendert(true); }
      const s = systemVon(S.ziel), aus = { art: 'flaeche', achse: b ? [...b.achse] : t.n.map(x => rund(x, 9)), was: b ? 'angeklickte Bohrung' : 'angeklickte Fläche' }; if (t) aus.id = t.id; if (t && S.flaechen[t.id].eben) aus.kante = A.kante(t.id)?.map(x => rund(x, 9)); if (s) { s.aus = aus; s.winkel = [0, 0, 0]; richteSystem(s); } else neuesSystem(S.ziel, aus);      // ein neues System dreht die schon eingetragene Kraft nicht
      weisen.set(S.ziel, 'achse'); S.ziel = null; tipp(); return geaendert(true); }
    const t = i < 0 && ['anschluesse', 'lasten'].includes(S.schritt) ? wo() : null; if (i < 0 && !t) return;
    if (t && S.schritt == 'lasten') return melde(`Erst „${auf().lasten.some(anFlaeche) ? 'Weitere' : 'An'} Fläche koppeln“ anklicken, dann die Fläche.`);      // wer schon Kräfte einträgt, soll nicht zu den Anschlüssen springen
    if (t) flaecheGewaehlt(t); else { S.wahl = i; S.fw = null; }
    male(); szene(); $('.zeile.an')?.scrollIntoView({ block: 'nearest' }); };
  $('#heim').onclick = sicher(heim); $('#stoffauf').onclick = () => W.zeige(); $('#beispiel').onclick = sicher(async () => aufmachen(await hol('beispiel', {})));
  $('#ablegen').append(ablage()); $('#ablegen').onclick = () => ablegen(false);
  addEventListener('keydown', e => { if ((e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() == 's' && !S.start?.menue) { e.preventDefault(); if (S.P && !document.querySelector('dialog[open]')) { document.activeElement?.blur?.(); ablegen(e.shiftKey); } } });      // am Mac hat die Menüleiste diese Taste
  $('#datei').onclick = e => { if (S.start?.eigen) { e.preventDefault(); waehlen(); } };
  $('#datei').onchange = e => { laden(e.target.files[0]); e.target.value = ''; };
  $('#ablage').onkeydown = e => { if (e.key == 'Enter' || e.key == ' ') { e.preventDefault(); $('#datei').click(); } };
  addEventListener('dragover', e => { e.preventDefault(); $('#ablage').classList.add('drauf'); }); addEventListener('dragleave', e => { if (!e.relatedTarget) $('#ablage').classList.remove('drauf'); });
  addEventListener('drop', e => { e.preventDefault(); $('#ablage').classList.remove('drauf'); laden(e.dataTransfer.files[0]); });
  $('#tafel').onscroll = rollt; dunkel.addEventListener('change', () => { szene(); if (S.start?.mac) { leiste = ''; kopfzeile(); } });      // beim Wechsel setzt macOS auch die Fensterknöpfe zurück
  addEventListener('pointerdown', e => {      // ein kurzer Klick soll man sehen: gedrückt bleibt es mindestens 120 ms
    const b = e.button == 0 && e.target.closest?.('button,.knopf,#ablage,.schalter'); if (!b || b.disabled) return; b.classList.add('druck'); const t0 = performance.now(), los = () => { removeEventListener('pointerup', los, true); removeEventListener('pointercancel', los, true); setTimeout(() => b.classList.remove('druck'), Math.max(0, 120 - performance.now() + t0)); };
    addEventListener('pointerup', los, true); addEventListener('pointercancel', los, true);
  }, true); addEventListener('touchstart', () => 0, { passive: true });
  addEventListener('resize', () => { rand(); if (S.P) { daumen(); rollt(); } else if (S.start?.mac) kopfzeile(); }); addEventListener('pagehide', () => { if (S.P) navigator.sendBeacon(`/api/projekt?p=${encodeURIComponent(S.name)}&t=${encodeURIComponent(schluessel)}`, JSON.stringify(S.P)); });
  addEventListener('contextmenu', e => { if (S.start?.eigen && !e.target.closest?.('input,textarea,pre')) e.preventDefault(); });      // „Neu laden“ hat in einem Programm nichts verloren
  // Datei, die im Finder mit Myzel geöffnet oder aufs Dock-Symbol gezogen wurde
  new MutationObserver(kopfzeile).observe(W.k, { attributes: true, attributeFilter: ['open'] });      // die Menüleiste sofort freigeben oder sperren
  const gebracht = sicher(async () => { if (S.P) await speichern(); const d = await hol('gebracht', {}); if (d.projekt) { if (W.k.open) W.k.close(); aufmachen(d); } });
  const tun = { oeffnen: () => waehlen(), projekte: heim, beispiel: () => $('#beispiel').click(), sichern: () => sichern('bauteil.step'), projekt_sichern: () => ablegen(false), projekt_unter: () => ablegen(true), kostenblatt: async () => { await speichern(); return sichern('kostenblatt.csv'); }, rechnen: () => $('#los').click(), stopp: () => hol('stopp', {}), werkstoffe: () => W.zeige(), protokoll, einpassen: () => A.mitte(), gebracht };
  window.menue = sicher(async was => { const [a, k] = was.split(':'); document.activeElement?.blur?.(); await (a == 'seite' ? geh(k) : tun[a]()); kopfzeile(); });
  setInterval(() => hol('puls', {}).catch(() => 0), 60000);
  await sicher(heim)(); if (S.start?.werkstoffmeldung) melde(S.start.werkstoffmeldung);
  if (S.start?.rechnet) aufmachen(await hol('oeffnen', { name: S.start.rechnet }));
  window.myzel = { S, A, B, W, K }; if (S.start?.eigen) await gebracht();
})();
