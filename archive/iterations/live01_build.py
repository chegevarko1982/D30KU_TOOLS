"""Reproduce the combined LIVE-01 WASM and Wwise bank from isolated candidates."""
import sys
import shutil
import subprocess as sp
import xml.etree.ElementTree as ET
from pathlib import Path
import json
import panel08 as p
import efb04
import clock01 as c
import devmode as d

W = d.ROOT/'.astra/live01'
M = p.motor
BANK = W/'bank-first'
MODULE = W/'live01.wasm'
WWFILES = (p.e.AM,p.e.ATT,p.e.EV)


def build_bank(dst):
    assert dst in (BANK,W/'bank-repeat') and not dst.exists()
    assert d.sha(p.WW/M.PCK) == d.baseline()[d.COMMON+'sound/'+M.PCK.name]
    data,_ = p.generate()
    shutil.copytree(p.WW,dst,ignore=shutil.ignore_patterns(
        '.cache*','*.validationcache','*.prof','*.wsettings','GeneratedPCK','GeneratedSoundBanks'))
    for rel in WWFILES:
        assert data[rel] == (p.WORK/rel).read_bytes()
        (dst/rel).write_bytes(data[rel])
    assert b'License' in (dst/'FlightSim.wproj').read_bytes()
    b=M.tools.b
    b.WWISE_PROJECT=dst
    b.EXPECTED_EVENTS=[e.get('Name') for e in ET.parse(dst/p.e.EV).iter('Event')]
    b.EXPECTED_GPS=[e.get('Name') for e in ET.parse((p.WW/M.BNK).with_suffix('.xml')).iter('GameParameter')]
    assert len(b.EXPECTED_EVENTS)==390 and len(b.EXPECTED_GPS)==45
    original=sp.run
    def audit(cmd,*a,**kw):
        result=original(cmd,*a,**kw)
        if 'generate-soundbank' in cmd:
            lines=(result.stdout+'\n'+result.stderr).splitlines()
            safe=[s for s in lines if 'licen' not in s.lower() and 'key' not in s.lower()
                  and ('SoundBank Log' in s or 'Warning' in s or 'Error' in s)]
            (W/(dst.name+'.log')).write_text('\n'.join(safe),encoding='utf8')
        return result
    sp.run=audit
    try:
        out=b.generate_bank_and_pck(308)
    finally:
        sp.run=original
    assert (dst/M.BNK).read_bytes() in out.read_bytes()
    print('PASS Wwise',dst.name,d.sha(out),flush=True)


def bank_check():
    for rel in (M.PCK,M.BNK,*WWFILES):
        assert d.sha(BANK/rel)==d.sha(W/'bank-repeat'/rel)
    before,a=M.bank(p.WW/M.BNK)
    after,b=M.bank(BANK/M.BNK)
    assert before.keys()==after.keys()
    assert all(before[k]==after[k] for k in before if k!=b'BKHD')
    changed={k for k in a if b.get(k)!=a[k]}
    added=set(b)-set(a)
    from collections import Counter
    print('HIRC diff',sorted(changed)[:10],Counter(k[0] for k in added))
    assert changed=={(5,i) for i in [117000067,142000001,143000101]}
    assert Counter(k[0] for k in added)=={14:1,3:87,4:87}
    assert (14,168000000) in b
    for i in range(87):
        event=M.tools.b.fnv1_32(p.e.PREFIX+p.event(i))
        assert (4,event) in added and (3,168000001+i) in added
        assert (168000001+i).to_bytes(4,'little') in b[4,event]
        assert (117000067).to_bytes(4,'little') in b[3,168000001+i]
    print('PASS bank, all MOTOR-11 objects and media retained, 87 new events')


def native():
    efb04.verify()
    c.check_inputs()
    src=Path('rc40/native/src')
    inst=src/'sys/inst'
    shutil.copytree(efb04.WORK/'rc40',W/'rc40',dirs_exist_ok=True)
    for name in ('achs1.cpp','clock01_pose.h','clock01_pivots.h'):
        shutil.copyfile(c.WORK/inst/name,W/inst/name)
    assert d.sha(W/inst/'clock01_pose.h')==d.sha(d.ROOT/'clock01_pose.h')
    diff={f.relative_to(c.BASE) for f in (c.BASE/src).rglob('*')
          if f.is_file() and d.sha(f)!=d.sha(W/f.relative_to(c.BASE))}
    assert diff=={inst/'achs1.cpp',efb04.IO},diff
    sp.run([sys.executable,'-B',d.ROOT/'gsh02_compile.py','live01'],check=True)
    assert d.sha(W/'obj40sdk/core_msfs_io.cpp.o')==d.sha(efb04.WORK/'obj40sdk/core_msfs_io.cpp.o')
    assert d.sha(W/'obj40sdk/sys_inst_achs1.cpp.o')==d.sha(c.WORK/'obj40sdk/sys_inst_achs1.cpp.o')
    raw=MODULE.read_bytes()
    for name,blob in efb04.assets().items():
        assert name.encode()+b'\0' in raw and blob+b'\0' in raw
    for s in ('D30KU_GSH_MODE','D30KU_CLOCK_X','D30KU_CLOCK_Y','D30KU_CLOCK_Z'):
        assert raw.count(s.encode())==1
    sp.run(['node','-e',"""
const fs=require('fs'), assert=require('assert');
const [a,b]=process.argv.slice(1).map(f=>new WebAssembly.Module(fs.readFileSync(f)));
for (let key of ['imports','exports']) {
 const sig=m=>WebAssembly.Module[key](m).map(x=>JSON.stringify(x)).sort();
 assert.deepStrictEqual(sig(a),sig(b)); console.log(key,sig(b).length);
}""",c.WORK/'clock01.wasm',MODULE],check=True)
    import test_efb04
    ref=efb04.WORK
    try:
        efb04.WORK=W
        test_efb04.main()
    finally:
        efb04.WORK=ref
    print('PASS combined WASM',d.sha(MODULE))


if __name__=='__main__':
    assert __debug__
    for step in sys.argv[1:]:
        {'first':lambda:build_bank(BANK),'repeat':lambda:build_bank(W/'bank-repeat'),
         'check':bank_check,'native':native}[step]()
