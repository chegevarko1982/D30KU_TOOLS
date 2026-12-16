from pathlib import Path
import csv, json, hashlib, shutil, sys, os, xml.etree.ElementTree as ET
d=Path(__file__).resolve().parent
a=Path('Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageSources/Audio').resolve()
assert a.parent.parent.parent.parent.parent==Path.cwd()
b=d/'before-dev'
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def snapshot():
    return {str(p.relative_to(a)):sha(p) for p in a.rglob('*') if p.is_file()}
p=d/'selected/plan.json'
assert sha(p)=='e091c4323afeb668c81ba3df7b9db74d64724e57b73e60617df55307e453cbb2'
plan={t['file']:t for t in json.loads(p.read_bytes())}
assert len(plan)==44
new={n:t['sha'] for n,t in plan.items()}
xml=ET.parse(a/'sound.xml')
with (d.parent/'registry.csv').open(encoding='utf-8-sig') as f:
    rows=[r for r in csv.DictReader(f,delimiter=';') if r['file'] in plan]
old={r['file']:r['sha256'] for r in rows}
assert old.keys()==new.keys() and len(rows)==88
for n,t in plan.items():
    assert Path(n).name==n and n.endswith('.wav') and (a/n).resolve().parent==a
    assert sha(d/'selected/candidate'/n)==new[n]
    routes=xml.findall(".//Sound[@FileName='%s']"%Path(n).stem)
    assert len(routes)==2 and {s.get('LocalVar') for s in routes}=={'T154VO_A','T154VO_B'}
    for s in routes:
        r,=[r for r in rows if r['file']==n and r['channel']==s.get('LocalVar')]
        assert r['role_label'] in ('cop','copilot') and r['language']=='rus' and float(r['id'])==t['id'],n
        assert s.get('WwiseData')=='false' and s.get('WwiseEvent')==r['event']
        assert s.find('VolumeCurve').get('LocalVar')==r['mix']
        assert [float(s.find('Range').get(k+'Bound')) for k in ('Lower','Upper')]==[float(r['lower']),float(r['upper'])]
mode=sys.argv[1]
cur=snapshot()
if mode=='apply':
    assert all(cur[n]==old[n] for n in plan)
    b.mkdir()
    (b/'audio.json').write_text(json.dumps(cur,indent=2))
    for n in plan: shutil.copy2(a/n,b/n)
base=json.loads((b/'audio.json').read_bytes())
assert all(sha(b/n)==base[n]==old[n] for n in plan)
if mode=='verify':
    assert cur==base|new
elif mode in ('apply','restore'):
    reverse=mode=='restore'
    src,dst=(new,old) if reverse else (old,new)
    assert cur==base|src
    def put(n,hashes):
        origin=(b if hashes is old else d/'selected/candidate')/n
        tmp=b/(n+'.tmp')
        shutil.copy2(origin,tmp)
        assert sha(tmp)==hashes[n]
        os.replace(tmp,a/n)
    done=[]
    try:
        for n in plan:
            assert sha(a/n)==src[n]
            put(n,dst)
            done.append(n)
        assert snapshot()==base|dst
    except BaseException:
        for n in done:
            if sha(a/n)==dst[n]: put(n,src)
        raise
else: raise ValueError(mode)
print(mode,'PASS 44 files, 88 routes, unchanged:',len(base)-44,'backup manifest',sha(b/'audio.json'))
