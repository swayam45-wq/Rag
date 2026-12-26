export const $ = selector => document.querySelector(selector);
export const browserEdition = document.documentElement.dataset.edition === 'browser';
export const esc = value => String(value ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'})[c]);
export const icon = name => `<svg aria-hidden="true"><use href="/ui/assets/icons.svg#${name}"/></svg>`;
export const logo = name => `<img alt="" src="/ui/assets/${esc(name)}.svg" width="20" height="20">`;
export const button = (action, symbol, label, key='') =>
  `<button type="button" class="icon" data-action="${action}" data-key="${esc(key)}" aria-label="${label}" title="${label}">${icon(symbol)}</button>`;

export async function request(url, data) {
  if (browserEdition) return (await import('./browser.js')).browserRequest(url, data);
  const response = await fetch(url, data ? {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(data)
  } : {});
  if (!response.ok) {
    let detail = (await response.json().catch(() => ({}))).detail;
    if (Array.isArray(detail)) detail = detail.map(d => d.msg || d.error).join(' ');
    throw new Error(detail || `Request failed (${response.status}).`);
  }
  return response.headers.get('content-type').startsWith('image/') ? response.blob() : response.json();
}
export const dialog = $('#dialog');
export function modal(title, content, style='') {
  dialog.className = style;
  dialog.innerHTML = `<div class="modalTop"><h2 id="dialogTitle">${esc(title)}</h2>
    ${button('close','x','Close')}</div><div class="modalBody">${content}</div>`;
  if (!dialog.open) dialog.showModal();
}
let timer;
export function notify(message) {
  $('#toast').textContent = message;
  $('#toast').hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => $('#toast').hidden = true, 4000);
}
