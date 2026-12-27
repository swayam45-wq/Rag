// Decorative market artwork. The candles have no price scale or ticker association.
export function drawMarket(canvas, compact=false) {
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const width = compact ? 910 : 1600;
  const height = compact ? 580 : 820;
  ctx.setTransform(canvas.width/width,0,0,canvas.height/height,0,0);
  if (compact) ctx.translate(-660,-146);
  const mint = '#32edb5', coral = '#ff676c';
  let seed = 413;
  const random = () => (seed = seed*16807 % 2147483647) / 2147483647;
  const line = (x1,y1,x2,y2,color,thickness=1) => {
    ctx.beginPath();
    ctx.moveTo(x1,y1);
    ctx.lineTo(x2,y2);
    ctx.strokeStyle=color;
    ctx.lineWidth=thickness;
    ctx.stroke();
  };
  const values = [693,670,678,648,659,619,602,622,590,615,657,632,640,589,565,577,
    518,474,495,458,419,453,409,378,395,462,435,473,497,447,460,411,
    366,386,327,281,307,283,320,348,315,333,273,250,260,201,222,189];
  const x = i=> 489+i*21;
  const bars = values.slice(1).map((close,i)=>{
    const open = values[i] + random()*16-8;
    const top = Math.min(open,close), bottom = Math.max(open,close);
    return {x:x(i),open,close,top,bottom,up:open>close,high:top-7-random()*31,
      low:bottom+8+random()*33,volume:random()*58+(bottom-top)*.9+9};
  });
  // Volume silhouettes along the waterline.
  for (const bar of compact ? [] : bars) {
    ctx.fillStyle = bar.up ? '#21dcac' : '#fc6d76';
    ctx.globalAlpha = .1+random()*.17;
    ctx.fillRect(bar.x-6,820-bar.volume,12,bar.volume);
  }
  ctx.globalAlpha=1;
  function average(length,stroke) {
    const pts=bars.map((bar,i)=>{
      const row=bars.slice(Math.max(0,i-length+1),i+1);
      return [bar.x,row.reduce((s,b)=>s+b.close,0)/row.length];
    });
    ctx.beginPath();
    ctx.moveTo(...pts[0]);
    for (let i=1;i<pts.length-1;i++) {
      const [a,b]=pts[i], [c,d]=pts[i+1];
      ctx.quadraticCurveTo(a,b,(a+c)/2,(b+d)/2);
    }
    ctx.lineTo(...pts.at(-1));
    ctx.lineWidth=compact?3:1.9;
    ctx.strokeStyle=stroke;
    ctx.stroke();
  }
  average(14,'#56adffb8');
  average(6,'#ffbb5ed9');
  for (const bar of bars) {
    const color=bar.up ? mint : coral;
    line(bar.x,bar.high,bar.x,bar.low,color,compact?2.4:1.6);
    ctx.shadowColor=bar.up?'#1ad8a54a':'#f2526435';
    ctx.shadowBlur=compact?8:18;
    ctx.fillStyle=color;
    ctx.fillRect(bar.x-6.5,bar.top,13,Math.max(4,bar.bottom-bar.top));
    ctx.shadowBlur=0;
  }
  const last=bars.at(-1);
  ctx.setLineDash([5,6]);
  line(782,last.close,1600,last.close,'#38e6b382',1);
  line(last.x,last.close,last.x,820,'#38e6b344',1);
  ctx.setLineDash([]);
}
