// Browser-only hybrid search. Compute BM25 and latent similarity on the same
// set of pages, fuse their ranks, then select a matching span from each page.
const stop = new Set(('the and with for are has more than their our its was were did how much many have from those these '+
  'what where when which why while this that can into through about does who them had during year fiscal annual '+
  'report reports reported according filing company provide total show give compare growths').split(' '));
const tokens = text => text.toLowerCase().replace(/(?<=\d),(?=\d)/g,'')
  .match(/[a-z][a-z0-9]{2,}|\d+(?:\.\d+)?%?/g)?.filter(t=>!stop.has(t)) || [];
const unique = values => [...new Set(values)];
const decode = encoded => Int8Array.from(atob(encoded), ch=>ch.charCodeAt(0));
const sum = values => values.reduce((a,b)=>a+b,0);
const unit = vector => {
  const length = Math.hypot(...vector)||1;
  return Float32Array.from(vector,n=>n/length);
};
const normal = text => text.replace(/\s+/g,' ').trim();
let loading;

async function load() {
  const [docs,data] = await Promise.all(['documents','search'].map(async name=>{
    const response = await fetch('/data/'+name+'.json');
    if (!response.ok) throw new Error('Could not load the filings. Retry the search.');
    return response.json();
  }));
  const {dim} = data;
  const wordVectors = decode(data.wordVectors), pageVectors = decode(data.pageVectors);
  const row = (matrix,i) => unit(matrix.subarray(i*dim,(i+1)*dim));
  const vectors = new Map(data.terms.map((term,i)=>[term,row(wordVectors,i)]));
  const df = new Map(), pages = [], byId = new Map();
  for (const doc of docs) {
    for (let number=1; number<=doc.pages; number++) {
      const i = pages.length;
      const text = data.pages[i], words = tokens(text), tf = new Map();
      for (const term of words) tf.set(term,(tf.get(term)||0)+1);
      for (const term of tf.keys()) df.set(term,(df.get(term)||0)+1);
      const page = {doc,number,text,tf,length:words.length,vector:row(pageVectors,i)};
      pages.push(page);
      byId.set(doc.id+'#'+number,page);
    }
  }
  const avg = sum(pages.map(p=>p.length))/pages.length;
  const idf = term => Math.log((pages.length+1)/((df.get(term)||0)+0.5));
  return {docs,pages,byId,avg,idf,vectors,dim};
}

function bestSpan(text, terms, idf) {
  const flat = normal(text);
  const words = [...flat.matchAll(/\S+/g)];
  let best = {score:-1,passage:flat.slice(0,500)};
  for (let i=0;i<words.length;i+=24) {
    const from = words[i].index;
    const to = words[i+70]?.index ?? flat.length;
    const passage = flat.slice(from,to).trim();
    const present = new Set(tokens(passage));
    const hits = terms.filter(t=>present.has(t));
    const score = sum(hits.map(idf)) + hits.length * .5 +
      Math.min(2,(passage.match(/\d[\d,.]*%|\$[\d,.]+/g)||[]).length)*.3;
    if (score>best.score) {
      const previous = flat.lastIndexOf('. ',from);
      const next = flat.indexOf('. ',to);
      const low = from-previous<180 && previous>=0 ? previous+2 : from;
      const high = next>=0 && next-to<180 ? next+1 : to;
      best = {score,passage:flat.slice(low,high).trim()};
    }
    if (i+70>=words.length) break;
  }
  return best;
}

function search(index,{question,document_ids}) {
  const {docs,pages,avg,idf,vectors,dim} = index;
  const raw = unique(tokens(question));
  const names = new Set(docs.flatMap(d=>[d.company.toLowerCase(),d.id.split('-')[0].toLowerCase()]));
  const issuers = raw.filter(t=>names.has(t));
  const years = unique([...question.matchAll(/\b(?:fy\s*)?(20\d{2})\b/gi)].map(m=>+m[1]));
  const terms = raw.filter(t=>!names.has(t) && !/^(?:fy)?20\d{2}$/.test(t));
  const query = new Float32Array(dim);
  for (const term of terms) {
    const v = vectors.get(term);
    if (v) for (let i=0;i<dim;i++) query[i]+=v[i]*idf(term);
  }
  const q = unit(query);
  const ranked = [];
  for (const page of pages) {
    const {doc,tf,vector,length} = page;
    if (!length || (document_ids && !document_ids.includes(doc.id))) continue;
    if (issuers.length && !issuers.some(t=>doc.company.toLowerCase()===t || doc.id.toLowerCase().startsWith(t+'-'))) continue;
    if (years.length===1 && years[0]>=2022 && years[0]<=2024 && !document_ids && doc.fiscal_year!==years[0]) continue;
    let bm25=0, cosine=0;
    for (const term of terms) {
      const n=tf.get(term)||0;
      bm25+=idf(term)*2.2*n/(n+1.2*(.25+.75*length/avg));
    }
    if (!bm25) continue;
    for (let i=0;i<dim;i++) cosine+=q[i]*vector[i];
    ranked.push({page,bm25,cosine,score:0});
  }
  for (const field of ['bm25','cosine']) {
    if (field==='cosine' && !q.some(Boolean)) continue;
    ranked.sort((a,b)=>b[field]-a[field]);
    ranked.forEach((r,i)=>{r.score+=(field==='bm25'?2:1)/(20+i);});
  }
  const candidates = ranked.sort((a,b)=>b.score-a.score).slice(0,48);
  for (const hit of candidates) {
    const span=bestSpan(hit.page.text,terms,idf);
    hit.passage=span.passage;
    hit.score+=span.score*.009;
  }
  candidates.sort((a,b)=>b.score-a.score);
  const sources = candidates.slice(0,5).map(({page:{doc,number},passage},i)=>({
    id:i+1,document_id:doc.id,company:doc.company,fiscal_year:doc.fiscal_year,
    page:number,passage,pdf_url:doc.url+'#page='+number
  }));
  return {question,sources};
}

self.onmessage = async ({data:{id,action,data}}) => {
  try {
    loading ??= load().catch(error=>{loading=null;throw error;});
    const index = await loading;
    const result = action==='page' ? index.byId.get(data.document+'#'+data.number)?.text : search(index,data);
    if (result===undefined) throw new Error('Page unavailable.');
    self.postMessage({id,result});
  } catch (error) { self.postMessage({id,error:error.message}); }
};
