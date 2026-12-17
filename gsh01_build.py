"""Build the local GSH-01 bank in a fresh, isolated working directory."""
import sys
import shutil
import hashlib
from pathlib import Path
import xml.etree.ElementTree as ET
import wwise02_build as b

root = Path(__file__).resolve().parent
source = root / 'Wwise03-GSH01'
out = root / '.astra/gsh01/build'
bank = 'D30KU_Tu154M'

def digest(p):
    with p.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()

def build(tag):
    assert __debug__ and tag in ('first','repeat','elec05-first','elec05-repeat','panel07-first','panel07-repeat')
    updated = tag.startswith('elec05-')
    panel = tag.startswith('panel07-')
    extra = 0
    work = out / tag
    assert not work.exists()
    shutil.copytree(source, work, ignore=shutil.ignore_patterns(
        '.cache*','*.validationcache','*.prof','*.wsettings','GeneratedPCK','GeneratedSoundBanks'))
    if panel:
        import panel07
        panel07.author(work)
        extra = panel07.N
    elif updated:
        import elec05
        elec05.author(work)
        elec05.verify(work)
    def objects(folder, key):
        doc = ET.parse(next((work/folder).rglob(bank+'.wwu')))
        return [e.get('Name') for e in doc.iter(key)]
    b.EXPECTED_EVENTS = objects('Events','Event')
    # The shared environment parameter lives outside the D30KU work unit.
    b.EXPECTED_GPS = objects('Game Parameters','GameParameter') + ['ENV_DOPPLERCENTS']
    assert len(b.EXPECTED_EVENTS)==(287+extra if updated or panel else 284) and 'D30KU_GSH_MODE' in b.EXPECTED_GPS
    b.WWISE_PROJECT = work
    pck = b.generate_bank_and_pck(289+extra)
    binary = (work/'GeneratedSoundBanks/Windows'/ (bank+'.bnk')).read_bytes()
    assert binary in pck.read_bytes()
    print(tag,digest(pck))

if __name__ == '__main__':
    build(sys.argv[1])
