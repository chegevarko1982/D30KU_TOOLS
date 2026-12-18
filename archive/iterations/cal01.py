"""Relative octave comparison of steady-state authoring scenarios, not an SPL meter."""
import csv
import hashlib
import html

import numpy as np
from scipy import signal
from scipy.io import wavfile

import bleed01_preview as b
from space04_preview import gains

OUT = b.ROOT / ".astra/cal01"
R = b.R
SEC = 8
F = np.array([31.5,63,125,250,500,1000,2000,4000,8000])
REF = np.array([81,74,73,70,70,70,70,69,69])
A = np.array([-39.4,-26.2,-16.1,-8.6,-3.2,0,1.2,1,-1.1])
EDGES = 1000*2.**np.arange(-5.5,4)
SEATS = {"КВС":b.CAM["Captain"]["xyz_m"], "ВП":b.CAM["First Officer"]["xyz_m"]}
for zone,z in [("Нос",12),("Крыло",-2),("Корма",-9.5),("SPACE03",-11.5)]:
    for seat,x in [("лев",-1.4),("центр",0),("прав",1.4)]:
        SEATS[zone+" "+seat] = [x,.76,z]


def total(octaves):
    return 10*np.log10(np.sum(10**((octaves+A)/10),axis=-1))


def bands(x):
    # One-second Hann segments, 50% overlap. Average L/R powers, never samples.
    f,p = signal.welch(x,R,nperseg=R,noverlap=R//2,axis=0,detrend=False)
    power = p.mean(axis=1)*(f[1]-f[0])
    return 10*np.log10([max(1e-18,power[(f>=l)&(f<h)].sum())
                        for l,h in zip(EDGES[:-1],EDGES[1:])])


def test():
    assert abs(total(REF)-76.6351)<.0001
    t = np.arange(R*2)/R
    for j,f in enumerate(F):
        x = .1*np.sin(2*np.pi*round(f)*t)
        m = bands(np.column_stack([x,-x]))
        assert m.argmax()==j and abs(m[j]+23.0103)<.001


def systems(eye,raw):
    s = b.Scene(SEC+1,eye)
    one = np.ones_like(s.t)
    s.electric(one,{})
    for k in ("vu_run","agr"):
        rate,x = b.media.read(b.media.PROJECT/b.media.wav(k))
        assert rate==R
        s.mix += np.resize(x,len(one))[:,None]*gains(k,s.eye,s.yaw)
    electric = s.mix.copy()
    # Subtract avionics hypothesis for the baseline, retain approved ELEC-04 only.
    old = np.zeros_like(s.mix)
    for k in ("low","v1","v2","vu_run","agr"):
        _,x = b.media.read(b.media.PROJECT/b.media.wav(k))
        old += np.resize(x,len(one))[:,None]*gains(k,s.eye,s.yaw)
    s.mix.fill(0)
    cabin = eye[2]<17.6
    s.ducts(raw,one,.25,cabin)
    # Legacy non-spatial mono, common gain unity, centre equal-power pan.
    legacy = np.repeat(raw[:len(one),None],2,axis=1)/np.sqrt(2)
    return [x[R:] for x in (old,legacy,electric-old+s.mix)]


def balance(x):
    return b.db(x[:,0])-b.db(x[:,1])


def render():
    from cal01_flight import Flight
    flight = Flight()
    raw = b.air_recording()
    data = {}
    for key,xyz in SEATS.items():
        engine,air = flight.render(xyz,SEC+1)
        layers = [engine[R:],air[R:],*systems(xyz,raw)]
        assert all(y.shape==(R*SEC,2) and np.isfinite(y).all() for y in layers)
        data[key] = layers
    return data


def compare(data, trim):
    results = {}
    offset = 0.
    for key,layers in data.items():
        base = sum(layers[:3])
        bleed = base+layers[4]
        a = base+layers[3] if trim==0 else bleed
        c = bleed if trim==0 else layers[0]*b.gain(trim)+sum(layers[1:3])+layers[4]
        if key=="КВС" and trim:
            offset = total(bands(a))-total(bands(c))
            print("Common C gain",offset)
        results[key] = (a,c*b.gain(offset),[total(bands(x)) for x in layers],
                        balance(layers[0]),offset)
    return results


def audition(data,pair):
    clips = []
    for key in ["КВС","Нос центр","Крыло центр","Корма центр","Корма лев","Корма прав"]:
        for x in data[key][:2]:
            t = np.arange(5*R)/R
            edge = b.ramp(t,.12)*b.ramp(t[-1]-t,.12)
            clips.append(x[R:6*R]*edge[:,None])
    y = np.vstack(clips)
    y *= b.gain(-3)/np.max(abs(y))
    path = OUT/f"CAL-01-{pair}.wav"
    wavfile.write(path,R,np.rint(y*32767).astype("<i2"))
    rate,x = wavfile.read(path)
    assert rate==R and x.shape==(60*R,2) and abs(x).max()<32767
    print(hashlib.sha256(path.read_bytes()).hexdigest())


def save(data,pair,trim):
    header = ["Место","Микс","A дБFS","Δ КВС "+pair[0],"Δ КВС своего микса","L−R","L−R моторы",
              "Двигатели A","Аэродинамика A","Электрика A","СКВ A","Δ половин"]
    header += [f"{h:g} Гц" for h in F]+[f"Δ {h:g}" for h in F]
    rows = []
    page = ['<!doctype html><meta charset="utf-8"><title>CAL-01</title>',
            '<style>body{font:16px system-ui;margin:3%;color:#142338}td,th{padding:7px;text-align:right}th{background:#e5edf5}td:first-child{text-align:left}table{border-spacing:2px}p{max-width:90ch}</style>',
            '<h1>CAL-01 · крейсер</h1><p>Офлайн, 440 узлов TAS, N2 90 %, дверь и форточки закрыты. '
            'A — штатная СКВ. B — BLEED-01 с обдувом РЭО. C — пробное общее ослабление двигателей на 16 дБ с выравниванием по КВС. Общий интервал 8 с. '
            'На записи по 5 с на вариант для каждой точки. Порядок — КВС, передний проход, крыло, задний проход, левое и правое окна сзади.</p>',
            '<p><a href="CAL-01-AB.html">A и B</a> · <a href="CAL-01-BC.html">B и C</a> · '
            f'<a href="levels-{pair}.csv">Таблица CSV</a></p><audio controls src="CAL-01-{pair}.wav"></audio>',
            '<p>ΔA — уровень относительно КВС того же микса. Δоктав — отличие формы спектра от кабины МУК при равной A-сумме. '
            'Зоны салона показаны для сравнения, их эталонных октав нет. Синий — меньше, оранжевый — больше. '
            'L−R — разность каналов полной смеси. Все разности в дБ. Абсолютный уровень дБА не измерялся.</p>']
    anchors = [total(bands(x)) for x in data["КВС"][:2]]
    for i,scenario in enumerate(pair):
        page.append(f'<h2>{scenario}</h2><table><tr><th>Точка<th>ΔA<th>L−R'+
                    ''.join(f'<th>{v:g} Гц' for v in F)+'</tr>')
        for key,(a,c,sources,lr,offset) in data.items():
            y = (a,c)[i]
            spec = bands(y)
            level = total(spec)
            rel = level-anchors[i]
            shape = spec-level-(REF-total(REF))
            halves = [total(bands(z)) for z in np.split(y,2)]
            stems = np.array([*sources[:3],sources[3 if scenario=="A" else 4]])+i*offset
            stems[0] += i*trim
            row = [level,level-anchors[0],rel,balance(y),lr,*stems,
                   halves[1]-halves[0],*spec,*shape]
            rows.append([key,scenario,*np.round(row,3)])
            page.append(f'<tr><td>{html.escape(key)}<td>{rel:+.1f}<td>{balance(y):+.1f}')
            for v in shape:
                rgb = '226,109,32' if v>0 else '55,135,205'
                page.append(f'<td style="background:rgba({rgb},{min(.72,abs(v)/15):.2f})">{v:+.1f}')
            page.append('</tr>')
        page.append('</table>')
    (OUT/f"CAL-01-{pair}.html").write_text(''.join(page),encoding="utf-8")
    with (OUT/f"levels-{pair}.csv").open("w",encoding="utf-8-sig",newline="") as fp:
        csv.writer(fp,delimiter=";").writerows([header,*rows])
    assert all(len(row)==len(header) for row in rows)


if __name__ == "__main__":
    test()
    OUT.mkdir(exist_ok=True,parents=True)
    values = render()
    for pair,trim in [("AB",0),("BC",-16)]:
        results = compare(values,trim)
        save(results,pair,trim)
        audition(results,pair)
