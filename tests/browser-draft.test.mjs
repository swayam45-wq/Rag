import test from 'node:test';
import assert from 'node:assert/strict';
import { completionRequest, parseDraft } from '../web/draft.js';

const sources = [
  {id:1,company:'Apple',fiscal_year:2022,passage:'Direct channels accounted for 38% of net sales.'},
  {id:2,company:'Microsoft',fiscal_year:2024,passage:'Total purchase price of $75.4 billion.'}
];
const draft = (source,answer) => parseDraft(JSON.stringify({source,answer}),sources);

test('the prompt and schema use only retrieved pages',()=>{
  const req = completionRequest({question:'What price?',sources:[sources[1]]});
  assert.deepEqual(JSON.parse(req.response_format.schema).properties.source.enum,['0','2']);
  assert.match(req.messages[1].content,/Microsoft FY2024/);
  assert.doesNotMatch(req.messages[1].content,/Apple/);
});

test('a valid citation retains the original source ID',()=>{
  const text = 'Microsoft paid $75.4 billion.';
  assert.deepEqual(draft('2',text),{status:'answered',claims:[{source:2,text}]});
  assert.equal(draft('0','').status,'abstained');
});

test('reject missing pages, mismatched figures and invalid responses',()=>{
  for (const result of [
    draft('1','$75.4 billion.'), draft('2','It was 38%.'),draft('2','$75.4%'),
    draft('2','$75.4 million'),draft('1','-38%'),
    draft('8','Sales rose.'),draft('1','Sales rose [2]'),draft('1',' '),
    parseDraft('incomplete',sources),parseDraft('null',sources)
  ]) assert.equal(result.status,'withheld');
});
