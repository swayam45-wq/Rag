import { CreateMLCEngine } from './webllm.js';
import { completionRequest, parseDraft } from './draft.js';

let engine;
self.onmessage = async ({data}) => {
  try {
    if (data.load) {
      engine = await CreateMLCEngine(data.load, {
        initProgressCallback: ({progress}) => self.postMessage({progress})
      });
      self.postMessage({ready:true});
      return;
    }
    const start = performance.now();
    const result = await engine.chat.completions.create(completionRequest(data));
    const answer = parseDraft(result.choices[0].message.content,data.sources);
    self.postMessage({answer:{...answer,generation_ms:performance.now()-start}});
  } catch (err) {
    console.warn('FinLens browser model failed', err.name);
    self.postMessage({error:true});
  }
};
