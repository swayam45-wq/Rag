import {drawMarket} from './skyline.js';
const $ = selector => document.querySelector(selector);
const all = selector => [...document.querySelectorAll(selector)];
const motion = matchMedia('(prefers-reduced-motion: reduce)');
drawMarket($('.markets canvas'));
const chart = $('.markets'), pointer = $('.crosshair');
chart.addEventListener('pointermove',e=>{
  if (e.pointerType!=='mouse' || motion.matches || document.body.classList.contains('paused')) return;
  const bounds = chart.getBoundingClientRect();
  pointer.style.left = (e.clientX-bounds.x)+'px';
  pointer.style.top = ((e.clientY-bounds.y)/bounds.height*100)+'%';
});
const fiscal = $('#fiscal');
function setYear() {
  const year = fiscal.value.slice(-4);
  for (const link of all('.strip a')) {
    const values = link.querySelectorAll('[data-year]');
    values.forEach(v=>v.hidden=v.dataset.year!==year);
    link.title = link.dataset.company+' · '+fiscal.value+' revenue and year-over-year change. Open the FY2024 report on page '+link.dataset.page+'.';
    const value = link.querySelector('[data-year]:not([hidden])');
    const amount = value.firstChild.textContent.slice(1,-1);
    link.setAttribute('aria-label',link.dataset.company+' '+fiscal.value+' revenue, '+amount+' billion dollars, '+value.lastChild.textContent+' year over year. Open page '+link.dataset.page+' of the FY2024 report.');
    link.href='/app#revenue='+link.dataset.symbol+'-'+year;
  }
}
fiscal.onchange = setYear;
setYear();
const pause = $('#motion');
pause.onclick = () => {
  const frozen = document.body.classList.toggle('paused');
  pause.title = frozen ? 'Play animation' : 'Pause animation';
  pause.setAttribute('aria-label',pause.title);
  pause.querySelector('path').setAttribute('d',frozen?'M5 3l12 7-12 7Z':'M5 4h3v12H5zm7 0h3v12h-3z');
};
const menu = $('#nav'), toggle = $('#toggle');
function menuState(open) {
  toggle.setAttribute('aria-expanded',open);
  menu.classList.toggle('open',open);
}
toggle.onclick = () => {
  menuState(!menu.classList.contains('open'));
  if (menu.classList.contains('open')) menu.querySelector('a').focus();
};
document.addEventListener('click',e=>{if (!toggle.contains(e.target)) menuState(false);});
document.addEventListener('focusin',e=>{if (!e.target.closest('header')) menuState(false);});
document.addEventListener('keydown',e=>{
  if (e.key === 'Escape' && menu.classList.contains('open')) {
    menuState(false);
    toggle.focus();
  }
});

function reveal(el) {
  if (motion.matches || document.body.classList.contains('paused')) return;
  el.animate([{opacity:.45,transform:'translateY(8px) rotateX(-4deg)'},{opacity:1,transform:'none'}],
    {duration:420,easing:'cubic-bezier(.2,.7,.2,1)'});
}
function press(buttons,selected) {
  buttons.forEach((button,i)=>button.setAttribute('aria-pressed',i===selected));
}

const trace = [
  'FinLens reads your question and uses the company and fiscal year to narrow the search.',
  'BM25 looks for exact terms on each page. A rare product name can count more than a common word like “sales”.',
  'A second search uses patterns learned from the filings to find pages with related language.',
  'FinLens combines both rankings, gives extra weight to keyword matches and looks for passages where your terms appear together.',
  'Up to five pages appear with matching text. If you choose a browser model, it can cite one of those pages in a draft.'
];
const nodes = all('.pipeline button');
$('.trace').textContent = trace[0];
nodes.forEach((node,i)=>node.onclick = () => {
  press(nodes,i);
  $('.trace').textContent = trace[i];
  reveal($('.trace'));
});

const steps = all('.steps button'), choices = all('.samples button');
const next = $('#advance'), source = $('#source'), quote = $('#excerpt'), draft = $('#draft');
let step = 0, index = 0;
function walkthrough(samples) {
  let play;
  // A short, user-initiated walkthrough. Any manual choice takes over.
  $('.tour').onclick = () => {
    show(0);
    if (motion.matches || document.body.classList.contains('paused')) return;
    if (matchMedia('(max-width:760px)').matches) {
      requestAnimationFrame(()=>$('.stage').scrollIntoView({block:'center'}));
    }
    play = setTimeout(()=>{
      show(1);
      play = setTimeout(()=>show(2),2200);
    },1900);
  };
  pause.addEventListener('click',()=>clearTimeout(play));
  function show(stage, selected=index) {
    clearTimeout(play);
    step = stage;
    index = selected;
    const item = samples[index];
    press(choices,index);
    press(steps,step);
    $('#caption').textContent = item.company+' · FY'+item.id.slice(-4);
    $('#issuer').src = '/ui/assets/'+item.company+'.svg';
    $('#prompt').textContent = item.question;
    draft.textContent = item.answer;
    const citation = document.createElement('button');
    citation.textContent = '1';
    citation.setAttribute('aria-label','Read the citation from page '+item.page);
    citation.onclick = () => { show(2); source.focus({preventScroll:true}); };
    draft.append(citation);
    draft.hidden = step===0;
    const mark = document.createElement('mark');
    mark.textContent = item.figure;
    const [before,after] = item.quote.split(item.figure);
    quote.replaceChildren(before,mark,after);
    quote.hidden = source.hidden = step!==2;
    source.textContent = 'Open page '+item.page+' in FinLens';
    source.href = '/app#source='+item.id;
    $('#try').href = '/app#example='+item.id;
    next.firstChild.nodeValue = ['Show answer ', 'Check source ', 'Start over '][step];
    next.querySelector('use').setAttribute('href','/ui/assets/icons.svg#'+(step===2?'rotate-ccw':'arrow-right'));
    reveal($('.result'));
  }
  choices.forEach((button,i)=>button.onclick=()=>show(step,i));
  steps.forEach((button,i)=>button.onclick=()=>show(i));
  next.onclick = () => show((step+1)%3);
  show(0);
}
const observer = new IntersectionObserver(entries=>{
  for (const entry of entries) if (entry.isIntersecting) {
    entry.target.classList.add('revealed');
    observer.unobserve(entry.target);
  }
},{threshold:.08});
all('.block .split>*, .block.wrap>*, .engine .wrap, .end .wrap').forEach(el=>observer.observe(el));
fetch('/ui/samples.json').then(r=>r.json()).then(walkthrough).catch(()=>{
  $('#prompt').textContent='Couldn’t load the examples. Open FinLens to try a search.';
  $('#try').href='/app';
  next.hidden=true;
  [...choices,...steps].forEach(button=>button.disabled=true);
});
