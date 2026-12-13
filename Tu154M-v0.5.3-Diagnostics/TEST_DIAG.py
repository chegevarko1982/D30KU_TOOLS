import tempfile, json, pathlib, hashlib, ctypes, struct
from diagnose import selftest,snapshot,Client
selftest()
with tempfile.TemporaryDirectory() as d:
    root=pathlib.Path(d); pkg=root/'aircraft'; snd=pkg/'SimObjects/Airplanes/TU154M_NATIVE/common/sound';snd.mkdir(parents=True)
    (pkg/'manifest.json').write_text(json.dumps({'package_version':'0.10.0'}))
    p=snd/'sound.xml';p.write_text('<SoundInfo><SimVarSounds><Sound LocalVar="T154SND_gpu_run_LP"/><Sound FileName="crew_hello"/><Sound LocalVar="T154SND_apu_int_LP"/></SimVarSounds></SoundInfo>')
    before=p.read_bytes();out=root/'logs';out.mkdir();info=snapshot(pkg,out,'stock')
    assert info['matching_events']==2 and info['sound_sha256']==hashlib.sha256(before).hexdigest()
    assert 'crew_hello' not in (out/'stock_events.xml').read_text() and p.read_bytes()==before
    assert 'error' in snapshot(root/'absent',out,'missing')
    print('PASS: XML selection, metadata, source preservation, absent package handling.')
# Exercise queue exhaustion using fake DLL response, not real SimConnect.
c=Client.__new__(Client);c.h=ctypes.c_void_p();c.errors=[]
buffers=[ctypes.create_string_buffer(struct.pack('<10Id',48,1,8,2,1,2,0,1,1,1,91.25)),ctypes.create_string_buffer(struct.pack('<3I',12,1,0))]
i=iter([(buffers[0],48),(buffers[1],12)])
def fake(h,p,n):
    b,sz=next(i);ctypes.cast(p,ctypes.POINTER(ctypes.c_void_p))[0]=ctypes.addressof(b);ctypes.cast(n,ctypes.POINTER(ctypes.c_uint32))[0]=sz;return 0
c.get=fake
assert list(c.drain())==[('value',2,91.25)]
print('PASS: simulated dispatch stops on NULL packet.')
