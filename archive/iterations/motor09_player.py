from pathlib import Path
import base64, json, wave
out=Path(__file__).resolve().parent/'.astra/motor09'
stats=json.loads((out/'measurements.json').read_text())
d={}
for k in ('orbit','walk','range','flyby'):
    p=out/(k+'-AB.wav')
    with wave.open(str(p)) as f:
        assert (f.getnchannels(),f.getsampwidth(),f.getframerate(),f.getnframes())==(2,2,48000,(2*stats[k]['seconds']+1)*48000)
    d[k]=base64.b64encode(p.read_bytes()).decode('ascii')
page="""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ту-154М · Наружный звук</title>
<style>
*{box-sizing:border-box}body{background:#0d151c;color:#ecf2f4;font:16px system-ui;margin:6vh auto;padding:0 20px;max-width:780px}small,p{color:#b4c7d0}
h1{font-size:clamp(23px,5vw,36px);margin:8px 0 24px}nav,section{display:flex;gap:8px;flex-wrap:wrap}button{background:#243441;color:inherit;border:1px solid #435866;font:inherit;cursor:pointer;border-radius:8px;padding:12px 16px}
button[aria-pressed=true]{background:#86e5ce;color:#0b2523;border-color:transparent}article{padding:24px;margin:18px 0;background:#17242e;border:1px solid #2c414e;border-radius:12px}
#pos{font-size:24px;margin:12px 0;min-height:40px;font-variant-numeric:tabular-nums}input{width:100%;margin:18px 0;accent-color:#86e5ce}#play{background:#dce9ec;color:#112630;min-width:120px}footer{margin-top:24px;color:#aabdc9;font-size:14px;line-height:1.55}button:hover{border-color:white}
</style><small>ТУ-154М　/　Д-30КУ-154　/　MOTOR-09</small><h1>Наружный звук двигателей</h1>
<nav><button data-k="orbit">Облёт</button><button data-k="walk">Вдоль борта</button><button data-k="range">Удаление</button><button data-k="flyby">Пролёт</button></nav>
<article><small id="rpm"></small><div id="pos"></div><small id="clock"></small><input type="range" min="0" step=".01" value="0" aria-label="Положение">
<section><button id="play">▶ Пуск</button><button data-v="0">A · MOTOR-08</button><button data-v="1">B · MOTOR-09</button></section>
<p id="note"></p></article><footer>Переключайте A и B во время воспроизведения. Внутри каждой пары усиление одинаковое. Расстояния и угол от носа даны относительно центра группы двигателей. Офлайн-расчёт прямого звука без отражений и фонового шума MSFS.</footer>
<script>
const data=DATA, $=s=>document.querySelector(s), buttons=s=>Array.from(document.querySelectorAll(s));
const spec={orbit:[16,55,'Камера обходит двигатели по кругу. В середине записи она за хвостом.'],walk:[12,60,'Камера проходит вдоль правого борта на малом газе.'],range:[12,55,'Камера удаляется назад и вправо от 6 до 300 м.'],flyby:[10,90,'Неподвижный наблюдатель. Скорость самолёта 80 м/с, боковое удаление 52 м.']};
let ctx,key='range',v=0,time=0,start=0,playing=false,nodes=[],cache={},rev=0;
function position(){return playing?Math.min(spec[key][0],ctx.currentTime-start):time}
function stop(){rev++;time=position();playing=false;nodes.forEach(n=>n.s.stop());nodes=[]}
async function run(){
 const id=++rev;ctx??=new AudioContext();await ctx.resume();
 const len=spec[key][0],k=key;if(!cache[k])cache[k]=await ctx.decodeAudioData(Uint8Array.from(atob(data[k]),c=>c.charCodeAt(0)).buffer);
 if(id!==rev)return;
 if(time>=len-.005)time=0;
 const at=ctx.currentTime+.03;start=at-time;
 nodes=[0,1].map(i=>{let s=ctx.createBufferSource(),g=ctx.createGain();s.buffer=cache[k];g.gain.value=+(i===v);s.connect(g).connect(ctx.destination);s.start(at,time+i*(len+1),len-time);return {s,g}});
 playing=true
}
function draw(){
 const [len,n2,note]=spec[key];let t=Math.max(0,position());if(playing&&t>=len)stop();
 let x,z,y=0;if(key==='orbit'){x=20*Math.sin(t*Math.PI/8);z=20*Math.cos(t*Math.PI/8);y=3*Math.sin(t*Math.PI/4)}
 if(key==='walk'){x=8;z=30-5*t;y=-1.6}
 if(key==='range'){x=4.8*50**(.5-.5*Math.cos(t*Math.PI/12));z=-.75*x}
 if(key==='flyby'){x=52;z=80*(5-t);y=-12}
 const r=Math.hypot(x,y,z);$('#pos').textContent=r.toFixed(1)+' м　·　'+Math.round(Math.acos(z/r)*180/Math.PI)+'° от носа';
 $('#clock').textContent=t.toFixed(1)+' / '+len+' с';$('input').max=len;$('input').value=t;$('#rpm').textContent='N2  '+n2+' %';$('#note').textContent=note;
 $('#play').textContent=playing?'Ⅱ Пауза':'▶ Пуск';buttons('[data-k]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.k===key));buttons('[data-v]').forEach(b=>b.setAttribute('aria-pressed',+b.dataset.v===v));requestAnimationFrame(draw)
}
buttons('[data-k]').forEach(b=>b.onclick=()=>{let resume=playing;stop();key=b.dataset.k;time=0;if(resume)run()});
buttons('[data-v]').forEach(b=>b.onclick=()=>{v=+b.dataset.v;nodes.forEach(({g},i)=>g.gain.setTargetAtTime(+(v===i),ctx.currentTime,.009))});
$('#play').onclick=()=>playing?stop():run();
$('input').oninput=e=>{let resume=playing;stop();time=+e.target.value;if(resume)run()};draw();
</script></html>"""
(out/'index.html').write_text(page.replace('DATA',json.dumps(d)),encoding='utf-8')
print('PASS standalone player, 4 PCM pairs')
