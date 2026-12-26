// A small, deterministic ink panorama. The illustration never represents financial data.
export function drawSkyline(canvas) {
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const width = 640, height = 241;
  ctx.setTransform(canvas.width / width,0,0,canvas.height / height,0,0);
  let seed = 291;
  const rand = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  function box(x,y,w,h,color) {
    ctx.fillStyle = color;
    ctx.fillRect(x,y,w,h);
  }
  function path(points, ink, fill, weight=.8) {
    ctx.beginPath();
    for (const [x,y] of points) ctx.lineTo(x,y);
    if (fill) { ctx.closePath(); ctx.fillStyle=fill; ctx.fill(); }
    if (ink) {ctx.strokeStyle=ink; ctx.lineWidth=weight; ctx.stroke();}
  }
  function disc(x,y,r,color) {
    ctx.beginPath();
    ctx.arc(x,y,r,0,Math.PI*2);
    ctx.fillStyle=color;
    ctx.fill();
  }
  const dark='#10674f', pine='#258965', paper='#fafffc', muted='#80bdab';
  disc(466,81,51,'#ffe0a0');
  for (let i=0;i<80;i++) {
    const x=rand()*620, y=40+rand()*93;
    box(x,y,5+rand()*60,.65,y>80 && x>385 && x<520 ? '#ffffffbe':'#add9c843');
  }
  // Distant ridges and shoreline
  for (let layer=0;layer<3;layer++) {
    const hill=[];
    for (let x=0;x<=width;x+=2) {
      const y=146+layer*20+20*Math.sin(x*.014-layer)+7*Math.cos(x*.036+layer)+rand()*2-17*Math.cos(x*.006);
      hill.push([x,y]);
    }
    path([...hill,[width,212],[0,212]],null,['#e6f5ed','#c9e9df','#abdacb'][layer]);
  }
  // Suspension cables
  const tower=542, deck=179;
  for(const offset of [-7,0]) {
    const ink=offset ? '#80b4a4':'#44967e';
    const p=[];
    for(let x=377;x<=660;x++){
      const d=Math.abs(x-tower-offset);
      const y=77+83*(1-(1-d/149)**2);
      p.push([x,y]);
      if(x%6===0) box(x,y,.55,deck-y,ink);
    }
    path(p,ink,null,1.25);
    box(tower+offset-1.8,70,3.6,132,ink);
    box(tower+offset-3,197,6,7,ink);
  }
  for(const y of [77,83,108,134,161,185]) box(tower-7,y,7,2.5,pine);
  box(382,179,260,4,'#438f7a');
  box(382,180,260,.75,'#d4ecdc');
  function building(x,y,w,ink,face,style=0) {
    const end=206, edge=x+w*.65;
    box(x,y,w,end-y,face);
    box(edge,y,w*.35,end-y,ink);
    if(style===1) box(x+w*.14,y-4,w*.6,4,ink);
    if(style===2) {
      box(x+2,y-3,w*.65,3,face);
      box(x+w*.53,y-10,.7,10,ink);
    }
    box(x,y,w,.8,ink);
    box(x,y,.7,end-y,ink);
    for(let j=x+2;j<edge-1;j+=3.2) {
      if(style===0) box(j,y+1,.7,end-y,ink);
      else for(let k=y+3;k<end-1;k+=4) {
        if(rand()>.15) box(j,k,style===2?1.8:1.25,2.4,ink);
      }
    }
    for(let k=y+3;k<end;k+=4.2) box(edge+1,k,w*.35-2,.8,face);
    if(style===0) for(let k=y+9;k<end;k+=9) box(x,k,w,.9,face);
  }
  for(let i=0;i<54;i++) {
    const x=78+rand()*406;
    building(x,122+Math.abs(x-330)*.21+rand()*24,6+rand()*17,'#92c8b8','#e9f7ee',i%3);
  }
  for (const [x,y,w,s] of [[202,130,22,2],[236,111,28,1],[260,96,25,0],[302,87,19,1],[327,129,22,0],[351,99,28,2],[398,115,20,0],[416,134,24,2],[455,145,18,1]])
    building(x,y,w,'#50a38c','#d7f0e7',s);
  // Rounded tower
  for(let i=-19;i<=19;i++) {
    const y=41+Math.pow(Math.abs(i)/15,8)*39;
    box(293+i,y,1,206-y,i>6 ? '#287e6a' : '#a9dcca');
  }
  for(let j=43;j<184;j+=3.1) {
    const r=15*Math.pow((j-41)/39,.125);
    path([[293-r,j],[293,j+1],[293+r,j]],j<56?muted:dark,null,.86);
  }
  for(let j=-14;j<14;j+=3) box(293+j,47+Math.abs(j)*.9,.65,131,'#fbffeb');
  // Transamerica Pyramid
  path([[353,190],[379,18],[403,190]],dark,paper);
  path([[379,18],[403,190],[375,190]],null,'#168065');
  for(let j=52;j<190;j+=3.2){
    const r=(j-18)/6.9;
    box(379-r,j,r-2,.85,dark);
    box(378,j,r,.7,'#c6e0c8');
  }
  box(378.4,9,1,34,dark);
  box(359,104,5,46,pine);
  box(392,104,5,46,dark);
  for (const [x,y,w,s] of [[165,170,23,2],[191,154,18,1],[221,143,27,0],[245,128,29,2],[273,163,21,1],[300,146,29,1],[326,123,23,0],[346,163,15,1],[368,151,21,2],[392,139,29,1],[424,166,24,2],[450,171,31,1]])
    building(x,y,w,dark,'#c3e9d9',s);
  for(let i=0;i<320;i++){
    const x=91+rand()*444, y=198+rand()*10;
    disc(x,y,rand()*7+1,rand()>.45?'#338b70':'#8abda0');
  }
  box(0,206,640,36,'#ebf8f2');
  for(let i=0;i<510;i++){
    const x=rand()*640, y=207+rand()*35;
    box(x,y,rand()*21,.4+rand()*.68,x>414&&x<501 ? '#efcb81':rand()>.6?'#74ae9b':'#b4dfcb');
  }
  for (const [x,y,r] of [[198,70,7],[222,56,5],[174,60,4],[452,92,6],[466,84,4]]) {
    path([[x-r,y-2],[x-2,y-1],[x,y+1],[x+2,y-1],[x+r,y-3]],dark,null,1.15);
  }
  // Trees along the near bank
  for (let i=0;i<180;i++){
    const x=rand()*640, y=219+47*Math.sin((x-120)*.007);
    if(y<244) {
      box(x,y,2,250-y,dark);
      for(let k=0;k<10;k++) disc(x+rand()*8,y+rand()*21,rand()*6+1,['#1b755a','#0a5949','#5fa789'][k%3]);
    }
  }
  const fade=ctx.createLinearGradient(0,0,640,0);
  for (const [at,a] of [[0,1],[.12,.97],[.29,.05],[.38,0],[.92,0],[1,1]])
    fade.addColorStop(at,'rgba(255,255,255,'+a+')');
  box(0,0,width,height,fade);
}
