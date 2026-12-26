import { $, esc, icon, logo, button, dialog, modal, request, browserEdition } from './ui.js';

let current, page, source, zoom, url, version = 0;
function release() {
  version++;
  if (url) URL.revokeObjectURL(url);
  url = null;
}
dialog.addEventListener('close',release);
dialog.addEventListener('keydown', e => {
  if (!dialog.classList.contains('reader') || e.target.matches('input') || e.altKey || e.metaKey || e.ctrlKey) return;
  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
    e.preventDefault();
    movePage(e.key === 'ArrowLeft' ? -1 : 1);
  }
});

export function preview(doc, citation) {
  current = doc;
  source = citation;
  page = source?.page || 1;
  zoom = 100;
  modal(doc.company+' · FY'+doc.fiscal_year,`
    <div class="readerBar">
      ${button('page','chevron-left','Previous page',-1)}
      <input id="number" aria-label="Page number" type="number" min="1" max="${doc.pages}"> / ${doc.pages}
      ${button('page','chevron-right','Next page',1)}
      <span></span>${button('zoom','zoom-out','Zoom out',-25)}<output id="scale">100%</output>${button('zoom','zoom-in','Zoom in',25)}
      <a id="openPdf" target="_blank" rel="noopener" aria-label="Open original PDF" title="Open original PDF">${icon('external-link')}</a>
    </div>
    ${citation ? `<details><summary>Read the passage from page ${citation.page}</summary><p>${esc(citation.passage)}</p>
      <button type="button">Return to page ${citation.page}</button></details>` : ''}
    <div id="paper"></div>`, 'reader');
  $('#number').onchange = e => {
    const next = +e.target.value;
    if (Number.isInteger(next) && next >= 1 && next <= doc.pages) movePage(next-page);
    else e.target.value = page;
  };
  dialog.querySelector('details button')?.addEventListener('click', () => {
    dialog.querySelector('details').open = false;
    movePage(source.page - page);
  });
  renderPage();
}
export function movePage(step) {
  page = Math.max(1, Math.min(current.pages, page + Number(step)));
  renderPage();
}
export function zoomPage(step) {
  zoom = Math.max(75, Math.min(250, zoom+Number(step)));
  $('#scale').textContent = zoom+'%';
  $('#paper').style.setProperty('--zoom', zoom+'%');
  dialog.querySelector('[data-action="zoom"][data-key="-25"]').disabled = zoom === 75;
  dialog.querySelector('[data-action="zoom"][data-key="25"]').disabled = zoom === 250;
}
async function renderPage() {
  release();
  const id = version, paper = $('#paper');
  paper.innerHTML = '<p>Opening page…</p>';
  $('#number').value = page;
  $('#openPdf').href = current.pdf_url+'#page='+page;
  dialog.querySelector('[data-action="page"][data-key="-1"]').disabled = page === 1;
  dialog.querySelector('[data-action="page"][data-key="1"]').disabled = page === current.pages;
  try {
    const blob = await request('/documents/'+current.id+'/pages/'+page,
      {passage: page === source?.page ? source.passage : ''});
    if (id !== version) return;
    if (browserEdition) {
      const text = blob.replace(/\s+/g,' ').trim();
      const match = page===source?.page ? source.passage : '';
      const start = match ? text.indexOf(match) : -1;
      const body = start<0 ? esc(blob) : esc(text.slice(0,start)) +
        '<mark>'+esc(match)+'</mark>'+esc(text.slice(start+match.length));
      paper.innerHTML = `<section class="pageText"><div>Extracted text · Page ${page} · <a href="${esc($('#openPdf').href)}" target="_blank" rel="noopener">Open original PDF</a></div>
        <p>${body || 'No text could be extracted from this page. Open the original PDF to view it.'}</p></section>`;
      paper.scrollTo(0,0);
      paper.querySelector('mark')?.scrollIntoView({block:'center'});
      return;
    }
    url = URL.createObjectURL(blob);
    paper.innerHTML = `<img src="${url}" alt="${current.company} filing, page ${page}">`;
    paper.scrollTo(0,0);
  } catch (error) { if (id === version) paper.textContent = error.message; }
}

const methods = {
  dense:'Fixed · Dense', 'fixed-bm25':'Fixed · BM25', 'fixed-hybrid':'Fixed · Hybrid',
  'fixed-rerank':'Fixed · Reranked', structured:'Structured · Dense',
  'structured-bm25':'Structured · BM25', 'structured-hybrid':'Structured · Hybrid',
  'structured-rerank':'Structured · Reranked'
};
const pct = value => (Math.round(value*1000)/10)+'%';
const decimal = value => value == null ? '—' : value.toFixed(3);
const labels = {'llama3:latest':'Llama 3','mistral:latest':'Mistral'};

function testBreakdown(retrieval, models, judge, group) {
  const base = retrieval['structured-hybrid'];
  const reranked = retrieval['structured-rerank'];
  const outcomes = {answered:'Shown',abstained:'Declined',withheld:'Blocked',error:'Error'};
  const acquisition = models.map(([,run])=>run.results.find(row=>row.id==='FL-008'));
  const columns = models.map(([name])=>`<th scope="col">${esc(labels[name]||name)}</th>`).join('');
  return `<p class="evalNote">Scores cover answers shown to the reader. A dash means there was no answer to score. Faithfulness measures how many statements the passages support. Relevance measures how closely a question inferred from the answer matches the original question.</p>
    <details class="pilot"><summary>What happened on each question?</summary>
      <p>Each row shows whether structured hybrid search found every required filing in five pages, before and after reranking. Both models saw the original five passages.</p>
      <div class="breakdown"><table>
      <thead><tr><th scope="col">ID</th><th scope="col">Hybrid</th><th scope="col">Reranked</th>${columns}</tr></thead>
      <tbody>${base.results.map(row => {
        const other = reranked.results.find(item=>item.id===row.id);
        return `<tr><th scope="row">${esc(row.id)}</th><td>${row.all_at_5?'Yes':'No'}</td><td>${other.all_at_5?'Yes':'No'}</td>
          ${models.map(([,run])=>`<td>${outcomes[run.results.find(item=>item.id===row.id).status]}</td>`).join('')}</tr>`;
      }).join('')}</tbody></table></div>
    </details>
    <details class="pilot"><summary>Why were drafts blocked?</summary>
      <p>Some drafts failed the initial citation or figure checks. Others passed those checks but failed a later check for scope or support in the cited passage.</p>
      <div class="breakdown"><table><thead><tr><th scope="col">Blocked drafts</th>${columns}</tr></thead>
      <tbody>${group('Failed initial checks',r=>r.outcomes.withheld-r.blocked_drafts.count)}
        ${group('Failed later checks',r=>r.blocked_drafts.count)}
        ${group('Draft faithfulness',r=>decimal(r.blocked_drafts.faithfulness))}
        ${group('Draft relevance',r=>decimal(r.blocked_drafts.answer_relevancy))}</tbody></table></div>
      <p class="evalNote">${models.some(([,r])=>r.blocked_drafts.faithfulness!=null) ?
        `Ragas scored only the drafts that failed later checks. The local judge (${esc(judge)}) could use all five passages. A high score does not establish that the cited passage supports the whole answer.` :
        'This report covers the answers shown to the reader. Rejected drafts have no quality scores.'}</p>
      ${acquisition.every(row=>row?.status==='withheld' && row.entailment_scores?.[0]<0.02) ?
        `<b>FL-008 · Microsoft’s Activision Blizzard acquisition</b>
        <p>Both models cited page 79 and gave the date and price stated there. The verifier scored each draft below 0.02 on its first claim. It required 0.75 to let a claim through.</p>
        <button class="primary" data-action="acquisition">Check Microsoft’s filing · Page 79</button>` : ''}
    </details>`;
}

function replaySummary(replay) {
  if (!replay) return '';
  const {test_replay: test, unsupported, controls} = replay;
  return `<section class="replay">
    <h2>What changed after the test?</h2>
    <p>The updated verifier accepted <strong>${test.after} of ${test.attempts} drafts</strong>, up from ${test.before}. It checks a shorter passage when the evidence is clear. The support threshold stays at ${replay.threshold}.</p>
    <p>It accepted ${controls.after} of ${controls.attempts} positive controls and ${unsupported.after} of ${unsupported.attempts} unsupported responses. This replay reused known drafts. Acceptance alone doesn’t establish accuracy.</p>
    <a class="reportLink" href="/evaluations/verifier" download="verifier-replay.json">${icon('download')} Download verifier replay (JSON)</a>
  </section>`;
}

export async function evaluations() {
  const root = $('#page');
  root.innerHTML = `<h1>Evaluation results</h1>
    <div class="splitChoice" role="group" aria-label="Question set">
      <button data-split="test" aria-pressed="true">Held-out test</button>
      <button data-split="dev" aria-pressed="false">Development</button>
    </div><div id="results">Loading the saved benchmark…</div>`;
  const results = $('#results');
  const choices = [...root.querySelectorAll('[data-split]')];
  let active;
  async function show(choice) {
    active = choice;
    for (const el of choices) el.setAttribute('aria-pressed',String(el===choice));
    const test = choice.dataset.split === 'test';
    const url = test ? '/evaluations/test' : '/evaluations';
    results.textContent = 'Loading the saved benchmark…';
    try {
      const [report, replay] = await Promise.all([request(url),
        test ? request('/evaluations/verifier').catch(()=>null) : null]);
      report.replay = replay;
      if (results.isConnected && active===choice) renderEvaluation(results, report, test, url);
    } catch (error) { if (active===choice) results.textContent = error.message; }
  }
  for (const choice of choices) choice.onclick = () => show(choice);
  await show(choices[0]);
}

function renderEvaluation(results, {retrieval, generation, ragas, judge, replay}, test, url) {
    const names = Object.values(methods);
    const runs = Object.keys(methods).map(name => retrieval[name]);
    const count = test ? runs[0].results.length : Object.keys(runs[0].scores).length;
    const models = Object.entries(generation);
    const pilot = models.map(([,r])=>r.results.find(item=>item.id==='FL-001'));
    const group = (label,read) => `<tr><th scope="row">${label}</th>${models.map(([,run])=>'<td>'+read(run)+'</td>').join('')}</tr>`;
    results.innerHTML = `<p>${browserEdition ? 'These results cover the full local pipeline. The browser demo uses a smaller search index. ' : ''}${test ? `We set aside ${count} questions until all eight search methods were fixed.` : `We used ${count} questions to compare search methods during development.`} Each search returned five pages.</p>
      <div class="chartHead"><h2>Which search found the evidence?</h2><select id="metric" aria-label="Retrieval metric">
        <option value="recall_at_5">Evidence recall</option><option value="precision_at_5">Page precision</option>
        <option value="complete">All filings found</option>
        ${test ? '<option value="quotes">All excerpts found</option>' : ''}
      </select></div>
      <p id="finding" role="status"></p>
      <div id="chart"></div><p id="definition"></p>
      ${replaySummary(replay)}
      <h2>${test ? 'What did the original verifier show?' : 'How did the local models answer?'}</h2>
      <p>${test ? `Both models saw the same passages from structured hybrid search without reranking. All ${count} questions have answers in the filings.` : 'Each model saw the same pages for two answerable questions and five unsupported ones. This pilot is too small to rank the models.'}</p>
      <table><thead><tr><th scope="col">Measure</th>${models.map(([name]) =>
        `<th scope="col">${logo(name.startsWith('llama')?'meta':'mistral')}${esc(labels[name]||name)}</th>`).join('')}</tr></thead>
      <tbody>${group('Questions answered',run=>run.answered+' / '+run.answerable)}
        ${test ? group('Model declined',run=>run.outcomes.abstained)+
          group('Verifier blocked',run=>run.outcomes.withheld)+
          group('Run errors',run=>run.outcomes.error)+
          group('Faithfulness',run=>decimal(run.answered_only.faithfulness))+
          group('Answer relevance',run=>decimal(run.answered_only.answer_relevancy)) :
          group('Expected figures included',run=>pct(run.answered_only.figure_recall))+
          group('Similarity to reference answer',run=>decimal(run.answered_only.semantic_similarity))+
          group('Model declined to answer',run=>run.unsupported_outcomes.abstained+' / '+run.unsupported)+
          group('Verifier blocked the answer',run=>run.unsupported_outcomes.withheld+' / '+run.unsupported)}
      </tbody></table>
      ${test ? testBreakdown(retrieval, models, judge, group) : ''}
      ${pilot.every(r=>r?.response) ? `<details class="pilot"><summary>Example · Apple’s FY2022 sales channels</summary>
        <p>Both models cited the right page. Only one reported both percentages.</p>
        ${pilot.map((r,i)=>`<b>${esc(labels[models[i][0]]||models[i][0])}</b><p>${esc(r.response)}</p>`).join('')}
        <button class="primary" data-action="pilot">Check Apple’s filing · Page 5</button></details>` : ''}
      <a class="reportLink" href="${url}" download="phase-${test?11:8}.json">${icon('download')} Download Ragas ${esc(ragas)} results (JSON)</a>`;
    const metric = results.querySelector('#metric');
    if (browserEdition) {
      const downloads = { '/evaluations':'dev', '/evaluations/test':'test', '/evaluations/verifier':'verifier' };
      for (const el of results.querySelectorAll('a.reportLink')) {
        el.href = '/data/'+downloads[el.getAttribute('href')]+'.json';
      }
    }
    metric.onchange = () => {
      const complete = run => Object.values(run.scores || run.results).filter(r => r.recall === 1).length;
      const scores = runs.map(run => metric.value==='complete' ? complete(run)/count :
        metric.value==='quotes' ? run.all_quotes_at_5/count : run[metric.value]);
      $('#chart').innerHTML = scores.map((score,i) => `<div class="bar ${score === Math.max(...scores)?'best':''}">
        ${names[i]}<span><i style="width:${pct(score)}"></i></span><b>${pct(score)}</b></div>`).join('');
      const winner = scores.indexOf(Math.max(...scores));
      if (['complete','quotes'].includes(metric.value)) {
        const quotes = metric.value==='quotes';
        const best = names.filter((_,i)=>scores[i]===scores[winner]);
        $('#finding').textContent = best.join(' and ')+' found '+(quotes?'all reference excerpts':'every required filing')+
          ' for '+Math.round(scores[winner]*count)+' of '+count+' questions.';
        $('#definition').textContent = quotes ?
          'The selected passages must contain the exact reference wording. A matching page alone can miss the sentence or table row.' :
          'A comparison counts only when the first five pages include a matching page from each company.';
        return;
      }
      const recall = metric.value === 'recall_at_5';
      const [passages, method] = names[winner].split(' · ');
      const search = method==='Reranked' ? 'Hybrid search with reranking' :
        method==='BM25' ? 'BM25 search' : method+' search';
      const subject = search + (passages==='Fixed' ? ' on fixed windows' : ' on structured passages');
      $('#finding').textContent = subject +
        (recall ? ' recovered '+pct(scores[winner])+' of the evidence on average. It found every required filing for '+complete(runs[winner])+' of '+count+' questions.' :
          ' had the highest page precision at '+pct(scores[winner])+'.');
      $('#definition').textContent = recall ?
        'Recall gives partial credit when a question needs more than one filing. Finding one of two required filings earns 50%.' :
        'Precision is the share of the five pages that matched the reference list. If one page is listed, the highest possible score for that question is 20%.';
    };
    if (results.isConnected) metric.onchange();
}
