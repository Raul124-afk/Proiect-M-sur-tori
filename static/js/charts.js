'use strict';
const today = document.getElementById('today');
if (today) today.addEventListener('click', () => {
  const parts = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Bucharest', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date()).replace(' ', 'T');
  document.getElementById('start').value = parts.slice(0, 10) + 'T00:00';
  document.getElementById('end').value = parts.slice(0, 16);
  today.form.requestSubmit();
});
const entryMeter = document.getElementById('entry-meter');
if (entryMeter) entryMeter.addEventListener('change', () => {
  window.location.href = '/measurements?meter=' + encodeURIComponent(entryMeter.value);
});
const canvas = document.getElementById('power-chart');
if (canvas) {
  const data = JSON.parse(document.getElementById('chart-data').textContent);
  function draw() {
    const width = canvas.clientWidth, height = 230, ratio = window.devicePixelRatio || 1;
    canvas.width = width * ratio; canvas.height = height * ratio;
    const ctx = canvas.getContext('2d'); ctx.scale(ratio, ratio);
    if (!data.length) { document.getElementById('chart-message').textContent = 'Nu există date în intervalul selectat.'; return; }
    const left = 52, right = width - 20, top = 18, bottom = height - 35;
    const max = data.reduce((v,d)=>Math.max(v,d.power),1)*1.15;
    const min = data.reduce((v,d)=>Math.min(v,d.power),0)*1.15;
    const minTime = new Date(data[0].time).getTime(), maxTime = new Date(data[data.length-1].time).getTime();
    const x = d => data.length === 1 ? (left+right)/2 : left + (new Date(d.time).getTime()-minTime)/(maxTime-minTime)*(right-left);
    const y = d => bottom - (d.power-min) / (max-min) * (bottom-top);
    ctx.font = '11px system-ui';
    for (let i=0;i<=4;i++) {
      const pos = bottom - i/4*(bottom-top);
      ctx.strokeStyle='#e9e5ef'; ctx.beginPath();ctx.moveTo(left,pos);ctx.lineTo(right,pos);ctx.stroke();
      ctx.fillStyle='#777083';ctx.textAlign='right';ctx.fillText((min+(max-min)*i/4).toFixed(1),left-10,pos+4);
    }
    const gradient = ctx.createLinearGradient(0,top,0,bottom); gradient.addColorStop(0,'#9a80d63d');gradient.addColorStop(1,'#9a80d600');
    ctx.beginPath();ctx.moveTo(x(data[0]),bottom);data.forEach(d=>ctx.lineTo(x(d),y(d)));ctx.lineTo(x(data[data.length-1]),bottom);ctx.closePath();ctx.fillStyle=gradient;ctx.fill();
    ctx.beginPath();data.forEach((d,i)=>i?ctx.lineTo(x(d),y(d)):ctx.moveTo(x(d),y(d)));ctx.strokeStyle='#7960ba';ctx.lineWidth=2.5;ctx.stroke();
    const step = Math.max(1,Math.ceil(data.length/5));
    data.forEach((d,i)=>{if(data.length<60){ctx.beginPath();ctx.arc(x(d),y(d),3,0,Math.PI*2);ctx.fillStyle='#7960ba';ctx.fill();}if(i%step===0){ctx.fillStyle='#777083';ctx.textAlign='center';ctx.fillText(d.time.slice(11,16),x(d),height-10);}});
    document.getElementById('chart-message').textContent = data.length + ' puncte · Valorile exacte sunt disponibile în tabel și în exportul CSV.';
  }
  new ResizeObserver(draw).observe(canvas);
}

if(document.getElementById('auto-refresh')){let dirty=false;document.addEventListener('input',()=>dirty=true);document.addEventListener('change',()=>dirty=true);setInterval(()=>{if(!dirty&&!document.hidden)location.reload();},5000);}
