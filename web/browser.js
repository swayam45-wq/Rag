// Only the static build loads this adapter. No question or chat is sent to a server.
const reports = new Map([['/documents','documents'],['/evaluations','dev'],
  ['/evaluations/test','test'],['/evaluations/verifier','verifier']]);
let worker, serial = 0;
const pending = new Map();

function query(action, data) {
  if (!worker) {
    worker = new Worker('/ui/search-worker.js');
    worker.onmessage = ({data:{id, result, error}}) => {
      const request = pending.get(id);
      pending.delete(id);
      if (error) request.reject(new Error(error));
      else request.resolve(result);
    };
    worker.onerror = () => {
      for (const request of pending.values()) request.reject(new Error('Search could not start. Reload this page.'));
      pending.clear();
      worker.terminate();
      worker = null;
    };
  }
  return new Promise((resolve,reject) => {
    const id = ++serial;
    pending.set(id,{resolve,reject});
    worker.postMessage({id,action,data});
  });
}

export async function browserRequest(path, data) {
  if (path==='/health') return {search_ready:true,verifier_ready:false};
  if (path==='/models') return {local_models:[],hosted:{},compare:false};
  if (path==='/search') return query('search', data);
  const page = path.match(/^\/documents\/([A-Z]+-\d+)\/pages\/(\d+)$/);
  if (page) return query('page',{document:page[1],number:Number(page[2])});
  if (!reports.has(path)) throw new Error('This feature requires the local edition of FinLens.');
  const response = await fetch('/data/'+reports.get(path)+'.json');
  if (!response.ok) throw new Error('Could not load the saved data. Please retry.');
  const result = await response.json();
  if (path==='/documents') return result.map(doc=>({...doc, pdf_url:doc.url}));
  return result;
}
