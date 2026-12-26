import { $, dialog, modal, icon, logo, notify } from './ui.js';

const models = [
  {name:'Search only',detail:'Show matching passages immediately.',image:icon('search')},
  {name:'SmolLM2',id:'SmolLM2-360M-Instruct-q4f32_1-MLC',detail:'360M · ~220 MB download · 580 MB GPU memory',image:icon('layers')},
  {name:'Qwen 2.5',id:'Qwen2.5-0.5B-Instruct-q4f32_1-MLC',detail:'0.5B · ~310 MB download · 1.1 GB GPU memory',image:logo('qwen')}
];

let worker;
function release() {
  worker?.terminate();
  worker = null;
}

// The app serializes questions. One dedicated worker holds one model at a time.
function run(data, progress, signal) {
  return new Promise((resolve,reject) => {
    const target = worker;
    const cancel = () => finish();
    let timer = setTimeout(cancel,180000);
    function finish(result) {
      clearTimeout(timer);
      target.onmessage = target.onerror = null;
      signal?.removeEventListener('abort',cancel);
      if (progress) dialog.removeEventListener('close',cancel);
      if (result) resolve(result);
      else reject(new Error('Model unavailable'));
    }
    target.onerror = cancel;
    target.onmessage = ({data}) => {
      if (progress && 'progress' in data) {
        clearTimeout(timer);
        timer = setTimeout(cancel,180000);
        progress(data.progress);
        return;
      }
      finish(data.answer || data.ready);
    };
    if (progress) dialog.addEventListener('close',cancel);
    signal?.addEventListener('abort',cancel);
    if (signal?.aborted) cancel();
    else target.postMessage(data);
  });
}

export async function generate(report, name, signal) {
  try {
    return {...await run(report,null,signal),model:name,provider:'browser'};
  } catch {
    release();
    if (signal.aborted) throw new Error('Draft stopped. You can still read the matching pages.');
    throw new Error('The model stopped. Search still works. Try reloading the model or choosing a smaller one.');
  }
}

export async function pickModel(current, select) {
  let loading = false;
  modal('Choose a model',`<form id="deviceForm">
    <p>Search the filings or get a draft answer with a page citation. Your question stays on this device.</p>
    ${models.map((m,i)=>`<label class="deviceChoice">${m.image}
      <span>${m.name}<small>${m.detail}</small></span>
      <input type="radio" name="device" value="${i}" ${(current ? current===m.name : !i) ? 'checked' : ''} ${i?'disabled':''}>
    </label>`).join('')}
    <p role="status">Checking WebGPU support…</p>
    <progress hidden max="1" aria-label="Model loading"></progress>
    <button class="primary wide">Use search only</button>
    <button class="wide" data-action="close" type="button" hidden>Cancel download</button>
  </form>`);
  const form = $('#deviceForm'), status = form.querySelector('[role=status]');
  const action = form.querySelector('.primary'), cancel = form.querySelector('[type=button]');
  const bar = form.querySelector('progress');
  const options = [...form.querySelectorAll('input')];
  const selected = () => models[form.elements.device.value];
  const sync = () => {
    const m = selected();
    action.textContent = !m.id ? 'Use search only' : current===m.name ? 'Keep '+m.name : 'Load '+m.name;
  };
  form.onchange = sync;
  sync();
  form.onsubmit = async event => {
    event.preventDefault();
    if (loading) return;
    const m = selected();
    if (!m.id || m.name===current) {
      if (!m.id) { release(); select(''); }
      dialog.close();
      return;
    }
    release();
    select('');
    loading = true;
    action.hidden = true;
    bar.hidden = cancel.hidden = false;
    bar.removeAttribute('value');
    options.forEach(option=>option.disabled=true);
    status.textContent = 'Starting '+m.name+'…';
    const progress = value => {
      bar.value = value;
      status.textContent = value >= 1 ? 'Preparing the model…' : 'Loading '+m.name+' · '+Math.round(value*100)+'%';
    };
    try {
      worker = new Worker('/ui/model-worker.js',{type:'module'});
      await run({load:m.id},progress);
      select(m.name);
      dialog.close();
      notify(m.name+' is ready. Ask a question about the filings.');
    } catch {
      release();
      current = '';
      options.forEach(option=>option.disabled=false);
      action.hidden = false;
      bar.hidden = cancel.hidden = true;
      status.textContent = 'Couldn’t load '+m.name+'. Check your connection and available GPU memory, or use search only.';
      sync();
    } finally { loading = false; }
  };
  let adapter;
  try { adapter = await navigator.gpu?.requestAdapter(); } catch { /* No usable GPU. */ }
  if (!form.isConnected || !dialog.open) return;
  if (adapter) {
    options.forEach(option=>option.disabled=false);
    status.textContent = 'First use downloads files from Hugging Face and GitHub. Your browser may cache them. No API key or usage fees.';
  } else {
    status.textContent = 'WebGPU is unavailable. Try Chrome or Edge with graphics acceleration enabled. Search works on this device.';
  }
}
