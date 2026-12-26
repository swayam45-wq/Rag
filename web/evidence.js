import { esc, icon, logo, button, notify } from './ui.js';

export const reference = source => source.company+' FY'+source.fiscal_year+', p. '+source.page;

// Pick a contiguous part of the passage, with the most matching terms near its middle.
// Only the original text is shown. Term highlighting does not imply verification.
function excerpt(text, question) {
  const skip = new Set('what when where which would about much many reported report with from their that were year through'.split(' '));
  const terms = new Set((question.toLowerCase().match(/[\p{L}\d]+%?/gu) || [])
    .filter(term => !skip.has(term) && (term.length >= 4 || /\d/.test(term))));
  const matches = [...text.matchAll(/[\p{L}\d]+%?/gu)].filter(m => terms.has(m[0].toLowerCase()));
  // Score at sentence boundaries first so an excerpt does not stop just before a figure.
  const segments = [...text.matchAll(/(?:^|(?<=[.!?])\s+)(\S.*?)(?=(?<!\bInc)(?<!\bCorp)(?<!\bLtd)(?<!\b[A-Z])[.!?]\s|$)/gu)];
  let start = 0, end = Math.min(text.length,360), best = -1;
  const consider = (low,high) => {
    const words = matches.filter(m => m.index >= low && m.index < high).map(m => m[0].toLowerCase());
    const figures = text.slice(low,high).match(/\d[\d,.]*%|\$[\d,.]+/g) || [];
    const score = new Set(words).size + Math.min(2,figures.length)*.35;
    if (score > best) { start = low; end = high; best = score; }
  };
  for (const part of segments) {
    if (part[0].length > 420) continue;
    const at = part.index + part[0].length - part[1].length;
    consider(at,Math.min(text.length,at+part[1].length+1));
  }
  if (!segments.length || best < 2) {
    for (const m of matches) {
      const low = Math.max(0,text.lastIndexOf(' ',Math.max(0,m.index-85))+1);
      const next = text.indexOf(' ',low+340);
      consider(low,next<0 ? text.length : next);
    }
  }
  return (start ? '…' : '') + text.slice(start,end).split(/([\p{L}\d]+%?)/gu)
    .map(word => terms.has(word.toLowerCase()) ? '<mark>'+esc(word)+'</mark>' : esc(word)).join('') +
    (end < text.length ? '…' : '');
}

export function evidenceRows(report, turn, inspected) {
  if (!report.sources.length) return '<p class="empty">No matching passages. Try a product, a figure or a topic, or broaden the filing selection.</p>';
  const verified = new Map();
  for (const answer of report.answers || []) {
    if (answer.status !== 'answered') continue;
    for (const claim of answer.claims) verified.set(claim.source,claim.text);
  }
  const pages = report.sources.slice().sort((a,b) => Number(verified.has(b.id))-Number(verified.has(a.id)));
  const first = inspected ?? pages[0]?.id;
  const group = (title, rows) => rows.length ? `<div class="sourceGroup"><h3>${title}</h3>${rows.map(s =>
    `<details data-ref="${s.id}" ${s.id === first ? 'open' : ''}>
      <summary><span class="rank">${s.id}</span>${logo(s.company)}<b>${esc(s.company)}</b> FY${s.fiscal_year}
        <span class="pageTag">Page ${s.page}</span>${icon('chevron-down')}</summary>
      <blockquote>${excerpt(s.passage, verified.get(s.id)||report.question)}</blockquote>
      <div class="excerptActions"><button data-action="source" data-key="${turn}-${s.id}">${icon('book-open')}Open page ${s.page}</button>
        ${button('copySource','copy','Copy passage and reference',turn+'-'+s.id)}</div>
    </details>`).join('')}</div>` : '';
  return group('Cited pages',pages.filter(s => verified.has(s.id))) +
    group(verified.size ? 'Other search results' : 'Matching pages',pages.filter(s => !verified.has(s.id)));
}

export function modelAnswer(a, turn, index, sources, label, image) {
  const answered = a.status === 'answered';
  const message = a.status === 'abstained' && a.provider === 'browser' ? 'The model couldn’t find a clear answer. Check the matching pages below.' :
    a.status === 'abstained' ? 'These pages don’t contain enough information to answer. Try a different year or company.' :
    a.status === 'withheld' ? 'FinLens couldn’t confirm the answer in the filing. '+a.reason : a.error;
  return `<article><div class="model">${image}${esc(label)}
    <span>${(a.generation_ms/1000).toFixed(1)} s</span></div>
    ${answered ? a.claims.map(c => {
      const s = sources.find(s => s.id === c.source);
      return `<p>${esc(c.text)} <button class="cite" data-action="source" data-key="${turn}-${c.source}"
        title="Open ${esc(reference(s))}" aria-label="Open ${esc(reference(s))}">${c.source}</button></p>`;
    }).join('') : '<p>'+esc(message)+'</p>'}
    <div class="resultStatus">${answered ? (a.provider === 'browser' ? 'On-device draft · Check the cited page' : icon('circle-check')+'Citations checked') +
      button('copyAnswer','copy','Copy answer with citations',turn+'-'+index) :
      {abstained:'Insufficient evidence',withheld:'Answer withheld',error:'Model unavailable'}[a.status]}</div></article>`;
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    notify('Copied with source details.');
  } catch {
    notify('Clipboard unavailable. Select the text to copy it.');
  }
}
