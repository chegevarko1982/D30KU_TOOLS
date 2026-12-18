"""Standalone A/B at identical positions. Read only the existing HTML template."""
import ast,base64,json,wave,io
from pathlib import Path
root=Path(__file__).resolve().parent
d=root/'.astra/motor09'
tree=ast.parse((root/'motor09_player.py').read_text('utf-8-sig'))
page,=[ast.literal_eval(a.value) for a in tree.body if isinstance(a,ast.Assign) and getattr(a.targets[0],'id',None)=='page']
def sub(text,a,b,value):
    start=text.index(a)
    return text[:start]+value+text[text.index(b,start):]
page=sub(page,'<h1>','<article>','''<h1>Дальний звук струи</h1>
<nav><button data-k="idle">Малый газ</button><button data-k="takeoff">Взлётный</button></nav>
''')
page=page.replace('A · MOTOR-08','C · Без дальнего слоя').replace('B · MOTOR-09','C + дальняя струя')
page=sub(page,'<footer>','</footer>','''<footer>Каждые 4 секунды меняется расстояние. Для сравнения переключайте слой во время воспроизведения. Усиление общее для двух вариантов одного режима. Расчёт прямого звука за самолётом под углом 45° без отражений и фоновых шумов MSFS.</footer>''')
page=sub(page,'const spec=', 'function position()',"""const distances=[100,235,300,500,1000,2000,3000,5000];
const note='100 → 235 → 300 → 500 → 1 000 → 2 000 → 3 000 → 5 000 м';
const spec={idle:[32,55,note],takeoff:[32,100,note]};
let ctx,key='takeoff',v=1,time=0,start=0,playing=false,nodes=[],cache={},rev=0;
""")
page=sub(page,' let x,z,y=0;', " $('#clock')",""" $('#pos').textContent=distances[Math.min(7,Math.floor(t/4))].toLocaleString('ru-RU')+' м';
""")
cache={}
for key,rpm in [('idle',55),('takeoff',100)]:
    stream=io.BytesIO()
    with wave.open(stream,'wb') as out:
        out.setparams((2,2,48000,0,'NONE',''))
        for label in ('C','far'):
            with wave.open(str(d/f'{label}-{rpm}.wav'),'rb') as f:
                assert f.getparams()[:4]==(2,2,48000,32*48000)
                out.writeframes(f.readframes(32*48000))
            if label=='C':out.writeframes(bytes(48000*4))
    with wave.open(io.BytesIO(stream.getvalue()),'rb') as f:assert f.getnframes()==65*48000
    cache[key]=base64.b64encode(stream.getvalue()).decode()
assert page.count('DATA')==1
(d/'far.html').write_text(page.replace('DATA',json.dumps(cache)),encoding='utf8')
print('PASS standalone PCM C / C + far')
