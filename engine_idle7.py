from engine_r1b_build import R,p,shutil,tempfile,Path,json,sys,v,np,signal,wavfile,rate,actor_sha
import engine_r1b_build as parent
S=p.root/'Wwise03-R1B-E1-Pass'
all_engines='--all-engines' in sys.argv
wide='--wide' in sys.argv or all_engines
sharp='--sharp' in sys.argv or wide
if sharp:
    S=p.root/'Wwise03-R1B-E1-Sharp'
if wide:
    S=p.root/'Wwise03-R1B-E1-Long2x'
approved=p.root/'Wwise03-R1B-E1-Long2x'
if all_engines:
    S=p.root/'Wwise03-R1B-Long2x'
previous=p.root/'Wwise03-R1B-E1'
base={'sound.xml':p.base['sound.xml'],p.pck:'c6df24d0156308756213873266cf9fe20607370ae395341b4a155d00c716767e'}
name='e1_in_compressor_whine_startup_idle'
meta=Path('GeneratedSoundBanks/Windows/D30KU_Tu154M.xml')

def modify(tree):
    # Keep both partners of each overlap on the same gain envelope.
    p.offsets['idle7']=[(0,0),(46,0),(47,.2),(48,.8),(49,2.1),(50,3),(50.5,3.15),
                        (51,3.05),(52,2.8),(53,2.7),(54,2.6),
                        (55,2.4),(55.5,2.2),(56,1.9),(56.5,1.45),(57,.9),
                        (57.5,.1),(58,-1.7),(58.5,-3.05),(59,-3.8),(59.5,-4.02),
                        (60,-4),(62,-4),(65,-4),(68,0),(120,0)]
    if sharp:
        p.offsets['idle7']=[(0,0),(46,0),(47,-1.2),(48,-1.8),(48.6,-1.5),
            (49,-.4),(49.4,1.8),(49.8,5.1),(50.2,7),(50.5,7.3),(50.8,6.8),
            (51.2,4.6),(51.7,2.1),(52.5,.4),(53.5,0),(55,.35),(56,.55),
            (57,.1),(57.5,-.65),(58,-1.85),(58.5,-3.05),(59,-3.8),
            (59.5,-4.02),(60,-4),(62,-4),(65,-4),(68,0),(120,0)]
    if wide:
        p.offsets['idle7']=[(0,0),(46,0),(47,-1.2),(47.5,-1.1),(48,-.4),
            (48.4,1.35),(48.8,3.064),(49.2,4.664),(49.6,5.85),(50.1,6.85),
            (50.5,7.3),(50.9,7.1),(51.3,6.45),(51.7,5.95),(52.1,5.3),
            (52.6,4.15),(53.2,2.4),(54,1.1),(55,.35),(56,.55),
            (57,.1),(57.5,-.65),(58,-1.85),(58.5,-3.05),(59,-3.8),
            (59.5,-4.02),(60,-4),(62,-4),(65,-4),(68,0),(120,0)]
    for engine in ('123' if all_engines else '1'):
        for suffix in ('','_c1b'):
            target=name.replace('e1_',f'e{engine}_')+suffix
            obj,=tree.findall(f".//Sound[@Name='{target}']")
            p.retune(obj,'idle7')
    return tree

def bankdata(proj):
    blob=(proj/meta.with_suffix('.bnk')).read_bytes()
    k=0
    while k<len(blob):
        size=int.from_bytes(blob[k+4:k+8],'little')
        if blob[k:k+4]==b'DATA':return blob[k+8:k+8+size]
        k+=8+size
    raise ValueError('missing media')

def verify(dst):
    assert p.sha(p.actor(R))==actor_sha
    expected=modify(p.ET.parse(p.actor(R)))
    assert p.ET.canonicalize(p.ET.tostring(expected.getroot()),strip_text=True)==p.ET.canonicalize(from_file=p.actor(dst),strip_text=True)
    assert bankdata(R)==bankdata(dst)
    p.guard(dst/'Stage',json.loads((dst/'Stage.json').read_text()))
    n=np.arange(12001)/100
    def level(proj):
        tree=p.ET.parse(p.actor(proj))
        return 20*np.log10(sum(10**(v.curve(tree.find(f".//Sound[@Name='{name+s}']"),'Volume',
                   {'SIMVAR_TURB_ENG_N2_1':n})/20) for s in ('','_c1b')))
    a,b=level(R),level(dst)
    if all_engines:
        assert p.sha(p.actor(approved))=='d58898e0aa7efdf9b8c52435b77ed14e5740454925692926f4c3ffe1c1c1b29f'
        original=p.ET.parse(p.actor(approved))
        actual=p.ET.parse(p.actor(dst))
        def points(tree,i,suffix):
            target=name.replace('e1_',f'e{i}_')+suffix
            obj,=tree.findall(f".//Sound[@Name='{target}']")
            rt,=[q for q in obj.iter('RTPC') if q.find('.//Property').get('Value')=='Volume']
            assert rt.find('.//ObjectRef').get('Name')==f'SIMVAR_TURB_ENG_N2_{i}'
            return rt.find('.//PointList')
        for suffix in ('','_c1b'):
            ref=points(original,1,suffix)
            for i in [1,2,3]:
                pts=points(actual,i,suffix)
                assert p.ET.tostring(pts)==p.ET.tostring(ref)
                if i!=1:
                    old=points(original,i,suffix)
                    assert p.ET.tostring(old)!=p.ET.tostring(pts)
                    old[:]=list(pts)
        assert p.ET.canonicalize(p.ET.tostring(original.getroot()),strip_text=True)==p.ET.canonicalize(from_file=p.actor(dst),strip_text=True)
        print('PASS: only 4 Volume curves differ from approved E1, independent N2 inputs')
    assert np.max(abs(a[n<=46]-b[n<=46]))<.001 and np.max(abs(a[n>=68]-b[n>=68]))<.001
    assert 50.4<=n[np.argmax(b)]<=50.6
    assert np.max(abs(b[(n>=59.5)&(n<=60)]+11))<.001
    assert np.max(np.diff(b[(n>=56)&(n<=60)]))<.0001
    print('N2, Voice Volume incl -4 base, before & after')
    for j in (50,53,55,55.5,56,57,58,59,59.9,60,62,65,68):print(j,round(float(a[round(j*100)]),3),round(float(b[round(j*100)]),3))

def build(dst):
    parent.check(R)
    p.guard(R/'Stage',base)
    shutil.copytree(R,dst,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage','Stage.json'))
    tree=modify(p.ET.parse(p.actor(dst)))
    p.b.write_wwise_xml(p.actor(dst),tree.getroot())
    xml=p.ET.parse(R/meta)
    p.b.EXPECTED_EVENTS=[e.get('Name') for e in xml.findall('.//Events/Event')]
    p.b.EXPECTED_GPS=[e.get('Name') for e in xml.findall('.//GameParameters/GameParameter')]
    p.b.WWISE_PROJECT=dst
    out=p.b.generate_bank_and_pck(51)
    assert (dst/meta.with_suffix('.bnk')).read_bytes() in out.read_bytes()
    stage=dst/'Stage'
    stage.mkdir()
    shutil.copyfile(R/'Stage/sound.xml',stage/'sound.xml')
    shutil.copyfile(out,stage/p.pck)
    p.validate(stage)
    (dst/'Stage.json').write_text(json.dumps({**base,p.pck:p.sha(out)},indent=2))
    print(p.sha(out),out.stat().st_size)
    verify(dst)

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    action,=[x for x in sys.argv[1:] if x not in ('--sharp','--wide','--all-engines')]
    if action=='build':
        if S.exists():raise FileExistsError(S)
        with tempfile.TemporaryDirectory(dir=p.root) as td:
            dst=Path(td)/S.name
            build(dst)
            dst.rename(S)
    source=R
    if all_engines:
        source=approved
        base=json.loads((source/'Stage.json').read_text())
        assert base[p.pck]=='dd7178d90b0290887a30f92fe06c751cab7d9dd9922252e98d4aa31ef482979c'
    elif wide:
        source=p.root/'Wwise03-R1B-E1-Sharp'
        base=json.loads((source/'Stage.json').read_text())
        assert base[p.pck]=='8296fca5daa43112fae5a84d1b26fb1438124dd5c3864f5ea175f9cebf8417cf'
    elif sharp:
        source=p.root/'Wwise03-R1B-E1-Pass'
        base=json.loads((source/'Stage.json').read_text())
        assert base[p.pck].startswith('092c1e1b3332e737')
    p.base,p.A,p.B=base,source,S
    if action in ('test','build'):
        if action=='test':verify(S)
        with tempfile.TemporaryDirectory() as td:
            tmp=Path(td)/'test/Audio'
            shutil.copytree(source/'Stage',tmp)
            for label in ('B','A'):
                p.select(tmp,label)
                assert p.current(tmp)==label
            print('PASS',source.name,'->',S.name,'->',source.name)
    elif action in (('E1','All') if all_engines else ('Sharp','Long') if wide else ('Pass','Sharp') if sharp else ('R1B','E1')):
        verify(S)
        if not sharp and p.current(p.audio)=='unknown' and previous.exists():
            p.B=previous
            assert p.hashes()['B'][p.pck]=='b32f072d548078df408f52de1ca0552b1f7fc340303aea90cafc45c198a8bf61'
            p.select(p.audio,'A')
            p.B=S
        labels={'Sharp':'A','Long':'B'} if wide else {'R1B':'A','E1':'B','Pass':'A','Sharp':'B'}
        if all_engines:labels={'E1':'A','All':'B'}
        p.select(p.audio,labels[action])
    elif action!='status':raise ValueError(action)
    print('DEV source',{'A':source.name,'B':S.name,'unknown':'other'}[p.current(p.audio)])
