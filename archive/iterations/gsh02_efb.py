from pathlib import Path
import hashlib,zipfile,subprocess,sys
root=Path(__file__).resolve().parent
work=root/'.astra/gsh02'
cpp=Path('native/src/gfx/efb/apps_settings.cpp')
source=work/'rc40'/cpp
row='''  // D30KU: use the native two-state control only on the Sound page.
  static int gsh = -1;
  if (gsh < 0) gsh = t154::lvar_id("D30KU_GSH_MODE");
  if (gsh >= 0) {
    y = row_toggle(x, y, w, T3("ГСШ", "Headset", "Słuchawki"), nullptr, nullptr,
                   t154::lvar_get(gsh) >= 0.5,
                   [](const Hit &h, float, float) {
                     t154::lvar_set(h.a, t154::lvar_get(h.a) >= 0.5 ? 0.0 : 1.0);
                     dirty();
                   }, gsh);
  }
'''
def prepare():
    # Keep both user archives and all installed aircraft files read-only.
    downloads=Path.home()/'Downloads'
    src=zipfile.ZipFile(downloads/'Tu154M-fs-RC-40-MSFS.zip')
    assert src.comment==b'f2e279a3dd1a099adab0da55dce5b7db8e307bb3'
    stock=zipfile.ZipFile(downloads/'Tu154M-fs-native_RC-40_MSFS2024.zip')
    target=work/'rc40'
    prefix='Tu154M-fs-RC-40-MSFS/'
    for item in src.namelist():
        if not item.startswith((prefix+'native/src/',prefix+'native/bridge/')) or item.endswith('/'):continue
        f=target/item[len(prefix):]
        assert f.resolve().is_relative_to(target.resolve())
        f.parent.mkdir(exist_ok=True,parents=True)
        if not f.exists():f.write_bytes(src.read(item))
        if f!=source:assert f.read_bytes()==src.read(item),f
    for name in ['tu154_native.wasm','panel.cfg','TU154M_2024_ext.xml','sound.xml']:
        entry,=[p for p in stock.namelist() if p.endswith('/'+name)]
        f=target/name
        if not f.exists():f.write_bytes(stock.read(entry))
        assert f.read_bytes()==stock.read(entry)
    if source.read_bytes()==src.read(prefix+cpp.as_posix()):
        subprocess.run([sys.executable,'-B',root/'gsh02_compile.py','stock40'],check=True)

def patch():
    z=zipfile.ZipFile(Path.home()/'Downloads/Tu154M-fs-RC-40-MSFS.zip')
    assert z.comment==b'f2e279a3dd1a099adab0da55dce5b7db8e307bb3'
    stock=z.read('Tu154M-fs-RC-40-MSFS/'+cpp.as_posix())
    line=b'  y = row_slider(x, y, w, L(TX_cg_volume),'
    assert stock.count(line)==1 and b'D30KU_GSH_MODE' not in stock
    start=stock.index(b'static float st_sound(')
    assert start<stock.index(line)<stock.index(b'\n}',start)
    out=stock.replace(line,row.encode()+line)
    assert source.read_bytes() in (stock,out)
    assert source.resolve().is_relative_to(work.resolve())
    source.write_bytes(out)
    print('GSH-02 single row inside st_sound',hashlib.sha256(out).hexdigest()[:12])
if __name__=='__main__':
    prepare()
    patch()
    subprocess.run([sys.executable,'-B',root/'gsh02_compile.py','gsh40'],check=True)
