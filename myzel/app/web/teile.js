// Kleine Helfer, die mehrere Teile der Oberfläche brauchen

// el('div.klasse', {onclick, ...}, kinder...)
export function el(was, a, ...kinder) {
  const [tag, ...kl] = was.split('.'), e = document.createElement(tag);
  if (kl.length) e.className = kl.join(' ');
  for (const [k, v] of Object.entries(a || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e[k] = v; else if (k in e && k != 'list' && typeof v != 'string') e[k] = v; else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kinder.flat(9).filter(k => k != null && k !== false));
  return e;
}
export const svg = s => { const t = document.createElement('template'); t.innerHTML = s.trim(); return t.content.firstChild; };
export const zahl = (x, n = 2) => Number(x).toLocaleString('de-DE', { maximumFractionDigits: n });
export const glatt = x => Number(x).toLocaleString('de-DE', { maximumFractionDigits: 6, useGrouping: false });
// "12.000" heißt bei Kräften zwölftausend, bei Maßen zwölf. Stehen Punkt und Komma da, trennt das hintere die Nachkommastellen
export const lies = (s, tausender) => { s = String(s).trim().replace(/[\s']/g, '').replace('−', '-'); if (tausender && /^[-+]?[1-9]\d{0,2}(\.\d{3})+$/.test(s)) s = s.replace(/\./g, ''); if (s.includes(',')) s = s.lastIndexOf('.') > s.lastIndexOf(',') ? s.replace(/,/g, '') : s.replace(/\./g, '').replace(',', '.'); return s === '' ? NaN : Number(s); };
export const zeile = (name, ...r) => el('div.zeile', null, el('span', null, name), ...r);
// Wer beim Neuzeichnen in einem Feld stand, soll danach im selben stehen. Der Name zählt vor der Stelle, denn es können Zeilen dazugekommen sein
export function merkeFeld(kasten) {
  const alle = () => [...kasten.querySelectorAll('input,select,textarea,button,a')], alt = document.activeElement, nr = alle().indexOf(alt), name = alt?.getAttribute?.('aria-label');
  return () => { if (nr < 0) return; const L = alle(), gleich = name ? L.filter(e => e.getAttribute('aria-label') == name) : [], neu = gleich.length == 1 ? gleich[0] : L[nr]; if (neu?.tagName == alt.tagName) neu.focus({ preventScroll: true }); };
}
const strich = (kl, feld, dicke, d) => svg(`<svg class="${kl}" viewBox="0 0 ${feld}" fill="none" stroke="currentColor" stroke-width="${dicke}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`);
export const pfeil = () => strich('pfeil', '9 14', 2, 'M2 2l5 5-5 5'), haken = () => strich('haken', '16 16', 2.2, 'M3 8.5l3.4 3.4L13 4.6');
export const plus = () => strich('bild', '16 16', 2, 'M8 2.5v11M2.5 8h11'), kreuz = () => strich('bild', '16 16', 2, 'M3.6 3.6l8.8 8.8M12.4 3.6l-8.8 8.8'), zurueck = () => strich('bild', '16 16', 2.1, 'M10.4 2.6L5 8l5.4 5.4'), lupe = () => strich('bild', '16 16', 1.7, 'M11 11l3.2 3.2M12 7a5 5 0 1 1-10 0 5 5 0 0 1 10 0z');
