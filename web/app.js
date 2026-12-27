import { $, esc, logo, icon, button, dialog, modal, notify, request, browserEdition } from './ui.js';
import { preview, movePage, zoomPage, evaluations } from './reader.js';
import { evidenceRows, modelAnswer, copyText, reference } from './evidence.js';
import { drawMarket } from './skyline.js';

const examples = [
  ['Apple', 'What share of Apple’s FY2022 sales came from direct channels?'],
  ['NVIDIA', 'How much did NVIDIA’s Data Center revenue grow in FY2024?'],
  ['Microsoft', 'Why did Microsoft’s gaming revenue decline in FY2023?'],
  ['Amazon', 'How did Amazon’s Graviton4 compare with Graviton3 in 2023?'],
  ['Alphabet', 'What drove Google Cloud’s growth in 2023?'],
  ['Apple', 'How did Apple’s Services and Products gross margins compare in FY2024?'],
  ['Microsoft', 'What did Microsoft pay for Nuance in FY2022?'],
  ['Amazon', 'How many Rivian shares did Amazon hold at the end of 2022?'],
  ['Alphabet', 'How much did Alphabet report in employee severance and related charges for 2023?'],
  ['NVIDIA', 'What did NVIDIA write off when the Arm deal ended in FY2023?']
];
const input = $('textarea');
const chats = [];
let active = null, busy = false, view = 'chat', offset = 0;
let connected = false;
const librarySelection = { company:'', year:'' };
let docs = [], scope = [], info, health, model = '', second = '', mode = 'local';
const ticker = d => d.id.split('-')[0];
const companies = () => docs.filter((doc, i) => docs.findIndex(d => d.company === doc.company) === i);
const display = name => ({'llama3:latest':'Llama 3', 'mistral:latest':'Mistral',
  'qwen3:8b':'Qwen 3 · 8B', gpt:'GPT', claude:'Claude'})[name] || name.replace(/:latest$/, '');
const mark = name => logo(({llama:'meta', mistral:'mistral', qwen:'qwen', gpt:'openai',
  claude:'claude'})[name.match(/^[a-z]+/i)?.[0]?.toLowerCase()] || 'ollama');
const isComparing = () => Boolean(second || mode === 'compare');
const showing = () => scope.length ? docs.filter(d => scope.includes(d.id)) : docs;
const doc = id => docs.find(d => d.id === id);
const mobile = matchMedia('(max-width: 760px)');
const isHosted = () => ['gpt','claude','compare'].includes(mode);
const range = data => {
  const years = data.map(d => d.fiscal_year);
  return years.length ? 'FY'+ [...new Set([Math.min(...years),Math.max(...years)])].join('–') : '';
};

for (const el of document.querySelectorAll('[data-icon]'))
  el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon));
drawMarket($('#skyline'),true);
if (browserEdition) {
  for (const brand of document.querySelectorAll('.brand,.mobileBrand')) {
    const home = document.createElement('a');
    home.href = '/';
    home.className = 'homeLink';
    home.append(brand.querySelector('img'), 'FinLens');
    for (const node of [...brand.childNodes]) if (node.nodeType === Node.TEXT_NODE) node.remove();
    brand.prepend(home);
  }
  $('[data-action=new]').innerHTML = icon('plus') + 'New search <kbd>Ctrl K</kbd>';
  $('[data-action=chat]').innerHTML = icon('messages-square') + 'Filing search';
  $('#pageName').textContent = 'Filing search';
  $('#compare').hidden = true;
}

async function initialize() {
  try {
    [docs, health, info] = await Promise.all(['/documents','/health','/models'].map(path => request(path)));
    connected = true;
    const available = info.local_models;
    if (!available.includes(model)) {
      model = available.includes(info.default_local_model) ? info.default_local_model : available[0] || '';
      second = '';
      mode = model && health.verifier_ready ? 'local' : 'search';
    }
    if (!health.verifier_ready) mode = 'search';
    if (mode !== 'local' || !available.includes(second)) second = '';
    $('#count').textContent = docs.length;
    $('#companies').innerHTML = companies().map(d => `
      <button data-action="company" data-key="${d.company}">${logo(d.company)}${d.company}
        <span class="ticker">${ticker(d)}</span></button>`).join('');
    $('.statusLight').classList.toggle('ready', health.search_ready && (browserEdition || !!model && health.verifier_ready));
    updateTools();
  } catch {
    connected = false;
    $('.statusLight').classList.remove('ready');
    $('#send').disabled = true;
    $('#system').textContent = 'System offline';
    notify(browserEdition ? 'Could not load the filing library. Refresh to try again.' : 'Could not connect to FinLens. Check the local server.');
  }
}
function updateTools() {
  const selectedDocs = showing();
  const firms = [...new Set(selectedDocs.map(d => d.company))];
  const owner = firms.length === 1 ? firms[0] : firms.length + ' companies';
  const count = selectedDocs.length;
  const subject = count === 1 ? owner+'’s '+range(selectedDocs)+' report' : count+' annual reports from '+owner;
  $('#summary').textContent = browserEdition && !model ? `Search ${subject} or choose a model for a cited answer.` :
    mode === 'search' ? `Search ${subject}. Read matching passages without generating an answer.` :
    `Search ${subject}. See the pages behind each answer.`;
  $('#system').textContent = !connected ? 'System offline' : !health?.search_ready ? 'Index unavailable' :
    browserEdition ? (model ? 'On-device AI' : 'Browser demo') : isHosted() ? 'Paid model selected' : mode === 'search' ? 'Local search' : 'Running locally';
  $('#compare').setAttribute('aria-pressed', isComparing());
  const primary = mode === 'local' ? model : mode === 'compare' ? 'claude' : mode;
  const other = mode === 'compare' ? 'gpt' : second;
  const selected = mode === 'search' ? icon('search') + 'Search only' :
    mark(primary) + esc(display(primary)) + (other ? ' + ' + esc(display(other)) : '');
  $('#modelButton').innerHTML = (browserEdition ? icon(model ? 'layers' : 'search')+(model || 'Choose model') : selected) + icon('chevron-down');
  if (browserEdition) {
    const label = model ? 'Ask about company filings' : 'Search company filings';
    $('#intro label').textContent = label;
    input.setAttribute('aria-label',label);
    $('#modelButton').disabled = busy;
    $('.footnote').textContent = model ? 'On-device drafts can be wrong. Check figures and units in the original PDF.' :
      'Results are excerpts from public filings. Open the original PDF to check tables and figures.';
  }
  const scopeLabel = !scope.length ? 'All '+docs.length+' filings' : scope.length === 1 ? scope[0] :
    new Set(showing().map(d => d.company)).size === 1 ? showing()[0].company : scope.length + ' filings';
  $('#scopeButton').innerHTML = icon('layers') + scopeLabel + icon('chevron-down');
  $('#send').disabled = busy || !connected || !health?.search_ready;
  $('#send span').textContent = busy ? 'Working' : mode === 'search' ? 'Search' : isComparing() ? 'Compare' : 'Ask';
  $('#send').title = busy ? 'Wait for the current request to finish.' : $('#send span').textContent;
  input.placeholder = !health?.search_ready ? 'Search index unavailable. Check system settings.' :
    mode === 'search' ? 'Search for a phrase, figure or product…' : 'Ask about revenue, margins, risks or strategy…';
  const matches = examples.map((_,i) => i)
    .filter(i => showing().some(d => d.company === examples[i][0] && examples[i][1].includes(d.fiscal_year)));
  const options = matches.map((_,i) => matches[(i + offset) % matches.length]);
  $('#suggestions').hidden = !!active || !options.length;
  $('[data-action=shuffle]').hidden = options.length < 2;
  const html = options.slice(0,4).map(i => {
    const [name,question] = examples[i];
    const year = question.match(/20\d{2}/)[0];
    return `<div class="sample"><div class="sampleRow">
      <button data-action="example" data-key="${i}" title="Edit this question">
        ${logo(name)}<span>${question}</span></button>
      <button class="previewQuestion" data-action="quick" data-key="${i}" aria-expanded="false"
        aria-controls="quick${i}" aria-label="Preview matching pages for ${name}, FY${year}" title="Preview matching pages">
        FY${year}${icon('chevron-down')}</button></div>
      <div class="quick" id="quick${i}" hidden></div></div>`;
  }).join('');
  const examplesKey = options.slice(0,4).join(',')+'|'+scope.join(',');
  if ($('#examples').dataset.key !== examplesKey) {
    $('#examples').innerHTML = html;
    $('#examples').dataset.key = examplesKey;
  }
}
function navigation(open, focus=true) {
  document.body.classList.toggle(mobile.matches ? 'navOpen' : 'collapsed', mobile.matches ? open : !open);
  $('#menu').setAttribute('aria-expanded', open);
  $('#sidebar').inert = !open;
  $('#workspace').inert = mobile.matches && open;
  if (mobile.matches && focus) (open ? $('[data-action=closeNav]') : $('#menu')).focus();
}
mobile.addEventListener('change', () => {
  document.body.classList.remove('collapsed','navOpen');
  navigation(!mobile.matches, false);
});
navigation(!mobile.matches, false);
function show(page) {
  view = page;
  if (mobile.matches) navigation(false);
  $('#chat').hidden = page !== 'chat';
  $('#page').hidden = page === 'chat';
  $('#compare').hidden = browserEdition || page !== 'chat';
  $('#pageName').textContent = {chat:browserEdition?'Filing search':'Research chat',library:'Filing library',metrics:'Evaluation results'}[page];
  for (const el of document.querySelectorAll('nav button'))
    el.classList.toggle('current', el.dataset.action === page);
  $('#main').scrollTop = 0;
  for (const company of document.querySelectorAll('#companies button')) company.classList.remove('current');
  if (page === 'chat') renderChat();
}
function startChat(ids=[]) {
  active = null;
  scope = ids;
  input.value = '';
  input.style.height = '';
  show('chat');
  input.focus();
}
function library(company=librarySelection.company) {
  show('library');
  $('#page').innerHTML = `<h1>Filing library</h1>
    <p>Choose reports to search together, or open a filing to read it page by page.</p>
    <div class="filters"><select id="issuer" aria-label="Filter by company"><option value="">All companies</option>
    ${companies().map(d => `<option>${d.company}</option>`).join('')}</select>
    <select id="year" aria-label="Filter by fiscal year"><option value="">All years</option>
    ${[...new Set(docs.map(d => d.fiscal_year))].sort().reverse().map(y => `<option>${y}</option>`).join('')}</select>
    <button class="primary" data-action="askSelection">Ask about selection</button></div>
    <div id="libraryCount" role="status"></div><div id="reports"></div>`;
  $('#issuer').value = company;
  $('#year').value = librarySelection.year;
  $('#issuer').onchange = $('#year').onchange = renderLibrary;
  renderLibrary();
}
function filtered() {
  return docs.filter(d => (!$('#issuer').value || $('#issuer').value === d.company)
    && (!$('#year').value || +$('#year').value === d.fiscal_year));
}
function renderLibrary() {
  librarySelection.company = $('#issuer').value;
  librarySelection.year = $('#year').value;
  const reports = filtered();
  for (const company of document.querySelectorAll('#companies button'))
    company.classList.toggle('current',company.dataset.key === $('#issuer').value);
  $('#libraryCount').textContent = reports.length+' of '+docs.length+' reports · '+reports.reduce((sum,d)=>sum+d.pages,0).toLocaleString('en-US')+' pages';
  $('[data-action=askSelection]').disabled = !reports.length;
  $('[data-action=askSelection]').textContent = reports.length===1 ? 'Ask about this filing' : 'Ask across '+reports.length+' filings';
  if (browserEdition) $('[data-action=askSelection]').textContent = reports.length===1 ? 'Search this filing' : 'Search '+reports.length+' filings';
  $('#reports').innerHTML = reports.map(d => `<div class="filing">
    <button data-action="read" data-key="${d.id}">${logo(d.company)}
    <b>${d.company}</b> FY${d.fiscal_year}<span>${d.pages} pages</span>${icon('book-open')}</button>
    ${button('askDoc',browserEdition?'search':'message-square',(browserEdition?'Search ':'Ask about ')+d.company+' FY'+d.fiscal_year,d.id)}</div>`).join('') ||
    '<p>No reports match both filters. Choose a different year or company.</p>';
}
function selectScope() {
  modal('Choose filings', `<form id="scopeForm"><label class="option"><input type="checkbox" id="all" ${scope.length ? '' : 'checked'}>All ${docs.length} filings</label>
    ${companies().map(c => `<div class="issuer">${logo(c.company)}${c.company}</div><div class="years">${docs.filter(d => d.company === c.company).map(d =>
      `<label><input type="checkbox" name="filing" value="${d.id}" ${!scope.length || scope.includes(d.id) ? 'checked' : ''}>FY${d.fiscal_year}</label>`).join('')}</div>`).join('')}
    <button class="primary wide">Use selected filings</button></form>`);
  const choices = [...dialog.querySelectorAll('[name=filing]')];
  $('#scopeForm').onchange = e => {
    if (e.target === $('#all')) choices.forEach(box => box.checked = e.target.checked);
    const count = choices.filter(box => box.checked).length;
    $('#all').checked = count === choices.length;
    $('#all').indeterminate = count > 0 && count < choices.length;
    $('#scopeForm button').disabled = !count;
    $('#scopeForm button').textContent = count ? 'Use '+count+(count===1?' filing':' filings') : 'Choose at least one filing';
  };
  $('#scopeForm').onchange({target:null});
  $('#scopeForm').onsubmit = e => {
    e.preventDefault();
    scope = $('#all').checked ? [] : new FormData(e.target).getAll('filing');
    dialog.close();
    updateTools();
  };
}
function chooseModels(compare=false) {
  if (browserEdition) return import('./browser-models.js').then(({pickModel})=>pickModel(model, name=>{
    model = name;
    mode = name ? 'browser' : 'search';
    updateTools();
  })).catch(()=>notify('Could not open model settings. Refresh to retry.'));
  if (!info) return initialize();
  const names = health.verifier_ready ? info.local_models : [];
  const options = selected => names.map(m => `<option value="${esc(m)}" ${selected === m ? 'selected' : ''}>${esc(display(m))}</option>`).join('');
  const methods = [
    ['local','Local model', !!names.length], ['pair','Compare local models',names.length>1],
    ['search','Search only',true], ['claude','Claude · paid',health.verifier_ready && info.hosted.claude],
    ['gpt','GPT · paid',health.verifier_ready && info.hosted.gpt], ['compare','Claude + GPT · paid',health.verifier_ready && info.compare]
  ];
  modal('Answer settings',`<form id="modelsForm">
    <label>How should FinLens respond?<select id="method">${methods.map(([id,name,enabled]) =>
      `<option value="${id}" ${enabled ? '' : 'disabled'}>${name}${enabled ? '' : ' (unavailable)'}</option>`).join('')}</select></label>
    <label id="firstLabel">Local model<select id="first">${options(model)}</select></label>
    <label id="secondLabel">Compare with<select id="second">${options(second || names.find(n => n !== model))}</select></label>
    <p id="hint"></p><button class="primary wide">Apply selection</button></form>`);
  const method = $('#method'), first = $('#first'), other = $('#second');
  method.value = compare && names.length > 1 ? 'pair' : second ? 'pair' : mode;
  function sync() {
    const pair = method.value === 'pair';
    $('#firstLabel').hidden = !(pair || method.value === 'local');
    $('#secondLabel').hidden = !pair;
    if (pair && other.value === first.value) other.value = names.find(n => n !== first.value);
    for (const option of other.options) option.disabled = option.value === first.value;
    $('#hint').textContent = !health.verifier_ready ? 'The verifier is offline. Prepare it and restart the server to enable answers.' :
      compare && names.length < 2 && !info.compare ?
      'To compare answers, install two local models in Ollama. Then refresh the connection in settings.' :
      pair ? 'Both models read the same pages. They run one at a time, so a comparison can take a few minutes.' :
      method.value === 'local' ? 'Ollama runs on this computer. Your question stays here.' :
      method.value === 'search' ? 'See matching pages without asking a model to write an answer.' :
      'Hosted models send your question and excerpts to the provider and may incur charges.';
  }
  method.onchange = first.onchange = sync;
  sync();
  $('#modelsForm').onsubmit = e => {
    e.preventDefault();
    mode = method.value === 'pair' ? 'local' : method.value;
    model = first.value;
    second = method.value === 'pair' ? other.value : '';
    dialog.close();
    updateTools();
  };
}
async function quickLook(key) {
  const toggle = document.querySelector(`[data-action="quick"][data-key="${key}"]`);
  const target = $('#quick'+key);
  const opening = target.hidden;
  target.hidden = !opening;
  toggle.setAttribute('aria-expanded',opening);
  if (!opening || target.children.length) return;
  const [company,question] = examples[key];
  const filing = showing().find(d => d.company===company && question.includes(d.fiscal_year));
  target.textContent = 'Searching '+filing.id+'…';
  try {
    const found = await request('/search', {question,document_ids:[filing.id]});
    if (!target.isConnected) return;
    target.innerHTML = `<div class="quickInfo">Preview from ${company}’s FY${filing.fiscal_year} filing</div>` +
      evidenceRows({...found,sources:found.sources.slice(0,2)},'q'+key,found.sources[0]?.id);
    target.results = found.sources;
  } catch (error) { target.textContent = error.message; }
}

function lookup(key) {
  const [turn,id] = key.split('-');
  const sources = turn.startsWith('q') ? $('#quick'+turn.slice(1)).results : active[turn].report.sources;
  return sources.find(s => s.id === Number(id));
}

function renderChat() {
  $('#recent').innerHTML = chats.length ? '<div class="group">'+(browserEdition?'Recent searches':'Recent chats')+'</div>' + chats.map((chat,i) =>
    `<button class="${chat===active && view==='chat'?'current':''}" data-action="history" data-key="${i}" title="${esc(chat[0].question)}">${icon('message-square')}<span>${esc(chat[0].question)}</span></button>`).join('') : '';
  $('#intro').hidden = !!active;
  $('#thread').hidden = !active;
  $('#chat').classList.toggle('started', !!active);
  const thread = $('#thread');
  const oldTop = thread.scrollTop;
  const same = thread.chat === active;
  thread.chat = active;
  const turns = (active || []).map((entry, i) => {
    let turn = entry.turn;
    if (turn && turn.revision === entry.revision) return turn;
    const open = turn?.querySelector('details') && [...turn.querySelectorAll('details[open]')].map(d=>d.dataset.ref);
    const {report,question,error,pending} = entry;
    const answers = report?.answers || [];
    const html = answers.map((a,index) => modelAnswer(a,i,index,report.sources,display(a.model),
      a.provider === 'browser' ? icon('layers') : mark(a.provider === 'local' ? a.model : a.provider))).join('');
    turn = turn || document.createElement('section');
    turn.className = 'turn';
    turn.innerHTML = `<h2>${esc(question)}</h2>
      ${error ? `<div class="error" role="alert">${esc(error)} <button data-action="exampleText" data-key="${i}">Edit question</button></div>` : ''}
      ${pending ? `<p class="waiting">${icon('refresh-cw')}${esc(pending)} <span id="elapsed"></span>
        ${entry.controller ? '<button data-action="stopDraft" data-key="'+i+'">Stop</button>' : ''}</p>` : ''}
      ${html ? '<div class="answers">'+html+'</div>' : ''}
      ${report ? '<div class="sources">'+evidenceRows(report,i)+'</div>' : ''}`;
    if (open && !answers.length) {
      for (const details of turn.querySelectorAll('details')) details.open = open.includes(details.dataset.ref);
    }
    entry.turn = turn;
    turn.revision = entry.revision;
    return turn;
  });
  if (!same) thread.replaceChildren(...turns);
  else for (const turn of turns) if (!turn.isConnected) thread.append(turn);
  updateTools();
  const latest = turns.at(-1);
  if (latest && (!same || active.at(-1).revision === 0)) thread.scrollTop = latest.offsetTop - thread.offsetTop - 22;
  else thread.scrollTop = oldTop;
}
function fill(value) {
  input.value = value;
  input.focus();
  input.dispatchEvent(new Event('input'));
}
input.oninput = () => {
  input.style.height = '';
  input.style.height = Math.min(156, input.scrollHeight) + 'px';
};
input.onkeydown = e => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $('#compose').requestSubmit();
  }
};
$('#compose').onsubmit = async e => {
  e.preventDefault();
  const question = input.value.trim();
  if (!question || busy || !connected || !health?.search_ready) return input.focus();
  if (isHosted() && !confirm('Send this question and filing excerpts to hosted providers? This may cost money.')) return;
  const data = {question};
  if (scope.length) data.document_ids = scope;
  const searching = mode === 'search';
  if (!searching && !browserEdition) {
    data.provider = mode;
    if (isHosted()) data.allow_paid = true;
    else data.local_model = model;
    if (second) data.second_local_model = second;
  }
  const generating = isComparing() ? 'Comparing both models on these pages' :
    'Writing an answer with ' + display(mode === 'local' || browserEdition ? model : mode);
  const entry = {question, pending:browserEdition?'Searching the filings in your browser':'Searching the selected filings', scope, revision:0};
  if (!active) { active = []; chats.unshift(active); }
  active.push(entry);
  busy = true;
  input.value = '';
  input.style.height = '';
  renderChat();
  const start = Date.now();
  const timer = setInterval(() => {
    if ($('#elapsed')) $('#elapsed').textContent = Math.floor((Date.now()-start)/1000)+'s';
  },1000);
  try {
    // Browser drafts cite these search results. The Python API returns its own sources.
    const search = scope.length ? {question,document_ids:data.document_ids} : {question};
    entry.report = await request('/search',search);
    if (!searching && (!browserEdition || entry.report.sources.length)) {
      if (browserEdition) entry.controller = new AbortController();
      entry.pending = generating;
      entry.revision++;
      renderChat();
      if (browserEdition) {
        const {generate} = await import('./browser-models.js');
        try { entry.report.answers = [await generate(entry.report,model,entry.controller.signal)]; }
        catch (error) { model = ''; mode = 'search'; throw error; }
      } else entry.report = await request('/ask',data);
    }
  } catch (err) {
    entry.error = err.message === 'Failed to fetch' ? 'Connection lost. Check that FinLens is running, then try again.' : err.message;
    if (active?.includes(entry) && !input.value) {
      input.value = question;
      input.dispatchEvent(new Event('input'));
    }
  } finally {
    busy = false;
    clearInterval(timer);
    delete entry.controller;
    entry.pending = '';
    entry.revision++;
    renderChat();
  }
};

function settings() {
  if (browserEdition) return modal('About the browser demo',`<p>Search combines BM25 keyword matches with semantic similarity learned from the filings. It ranks passages on your device. Your questions stay in this tab.</p>
    <p>Choose a model to draft answers on a WebGPU device. Always check the cited page. The evaluation reports cover the local Python pipeline, which also supports claim verification and model comparison.</p>
    <a class="reportLink" href="https://github.com/swayam45-wq/Rag" target="_blank" rel="noopener">Open the project on GitHub ${icon('external-link')}</a>
    <button class="wide" data-action="clear" ${busy || !chats.length ? 'disabled' : ''}>Clear search history</button>`);
  modal('System settings',`<p>Hybrid search · ${connected && health?.search_ready ? 'Ready' : 'Unavailable'}</p>
    <p>Claim verification · ${connected && health?.verifier_ready ? 'Ready' : 'Unavailable'}</p>
    <p>Local models · ${connected ? esc(info.local_models.map(display).join(', ') || 'Start Ollama and install a model.') : 'Connection lost. Check the local server.'}</p>
    <p>Chats stay in memory until you reload this page.</p>
    <button class="primary wide" data-action="refresh">Refresh connection</button>
    <button class="wide" data-action="clear" ${busy || !chats.length ? 'disabled' : ''}>Clear chat history</button>`);
}
const actions = {
  new: () => startChat(), toggleNav: () => navigation($('#sidebar').inert),
  closeNav: () => navigation(false), close: () => dialog.close(),
  library: () => library(), company: key => library(key),
  metrics: () => { show('metrics'); evaluations(); },
  read: key => preview(doc(key)), askDoc: key => startChat([key]),
  pilot: () => preview(doc('AAPL-2022'), {page:5,passage:'direct and indirect distribution channels accounted for 38% and 62%, respectively, of total net sales'}),
  acquisition: () => preview(doc('MSFT-2024'), {page:79,passage:'On October 13, 2023, we completed our acquisition of Activision Blizzard, Inc. (“Activision Blizzard”) for a total purchase price of $75.4 billion, consisting primarily of cash.'}),
  askSelection: () => startChat(filtered().length === docs.length ? [] : filtered().map(d => d.id)),
  models: () => chooseModels(), scope: selectScope,
  stopDraft: key => active[key].controller?.abort(),
  compare: () => {
    if (view !== 'chat') return;
    if (isComparing()) { second = ''; mode = model ? 'local' : 'search'; updateTools(); }
    else chooseModels(true);
  },
  shuffle: () => { offset += $('#examples').childElementCount < 4 ? 1 : 3; updateTools(); },
  example: key => fill(examples[key][1]), exampleText: key => fill(active[key].question),
  history: key => {active = chats[key]; scope = active.at(-1).scope; input.value = ''; input.style.height=''; show('chat');},
  chat: () => { show('chat'); input.focus(); },
  quick: quickLook,
  source: key => {
    const source = lookup(key);
    preview(doc(source.document_id), source);
  },
  copySource: key => {
    const source=lookup(key);
    copyText(source.passage+'\n'+reference(source)+'\n'+doc(source.document_id).url+'#page='+source.page);
  },
  copyAnswer: key => {
    const [turn,index] = key.split('-');
    const {question,report} = active[turn];
    const answer = report.answers[index];
    copyText(question+'\n'+display(answer.model)+'\n'+answer.claims.map(c => {
      const s = report.sources.find(s=>s.id===c.source);
      return c.text+' ['+reference(s)+']\n'+doc(s.document_id).url+'#page='+s.page;
    }).join('\n'));
  },
  page: movePage, zoom: zoomPage, settings,
  refresh: async () => { await initialize(); settings(); },
  clear: () => { if (confirm(browserEdition?'Clear all searches in this tab?':'Clear all chats in this tab?')) { chats.length=0; dialog.close(); startChat(); } },
  help: () => browserEdition ? modal('Search annual reports',`<p>Try a company, a fiscal year and a topic such as “Apple FY2024 gross margin”. Use the filing selector to narrow your sources.</p>
    <p>Open a result to read the extracted page. The arrow in the reader opens the original PDF. Check column headings and units there.</p>
    <p>Enter searches. Ctrl or ⌘ + K starts a new search.</p>`) : modal('Using FinLens',`<p>Include the company and fiscal year in each question. FinLens starts a fresh search each time and doesn’t send previous messages to the model.</p>
    <p>Select a suggested question to edit it. Expand the row to preview pages from that filing.</p>
    <p>Click a numbered citation to open the PDF. Use the left and right arrow keys to change pages.</p>
    <p>Local answers can take a few minutes. Choose Search only in the model menu to read matches immediately.</p>
    <p>Enter sends. Shift + Enter adds a line. Ctrl or ⌘ + K starts a new chat.</p>`)
};
document.addEventListener('click', e => {
  const control = e.target.closest('[data-action]');
  if (control) actions[control.dataset.action](control.dataset.key);
});
$('#shade').onclick = actions.closeNav;
document.addEventListener('keydown', e => {
  if (dialog.open) return;
  if (e.key === 'Escape' && mobile.matches) navigation(false);
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); startChat(); }
});
dialog.addEventListener('click', e => {
  if (e.target === dialog && !dialog.matches(':hover')) dialog.close();
});
async function openLandingLink() {
  if (!connected || !location.hash) return;
  const params = new URLSearchParams(location.hash.slice(1));
  const file = doc(params.get('read'));
  if (file) return preview(file);
  if (params.has('company') && docs.some(d => d.company === params.get('company'))) {
    return library(params.get('company'));
  }
  if (params.has('library')) return library();
  if (params.has('metrics')) return actions.metrics();
  if (params.has('models')) return chooseModels();
  if (params.has('revenue')) {
    try {
      const rows = await (await fetch('/ui/revenue.json')).json();
      const symbol = params.get('revenue').split('-')[0];
      const row = rows.find(r=> r.id === symbol+'-2024');
      if (row) return preview(doc(row.id),{page:row.page,passage:row.row});
    } catch { notify('Could not load the revenue table. Try the filing library.'); }
    return;
  }
  if (!params.has('source') && !params.has('example')) return;
  try {
    const samples = await (await fetch('/ui/samples.json')).json();
    const sample = samples.find(s => s.id === (params.get('source') || params.get('example')));
    if (!sample) return;
    if (params.has('source')) return preview(doc(sample.id), {page:sample.page,passage:sample.quote});
    startChat([sample.id]);
    fill(sample.question);
    $('#compose').requestSubmit();
  } catch { notify('Could not open that example. Try a search instead.'); }
}
initialize().then(() => { if (browserEdition) openLandingLink(); });
