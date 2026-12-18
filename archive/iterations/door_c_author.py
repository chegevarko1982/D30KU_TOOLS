"""DOOR-02 C. Prepare authoring only; never invoke Wwise or deploy a bank."""
import shutil
import xml.etree.ElementTree as ET
import numpy as np
import door01_check as d
from door01_demo import DoorWwiseProject, Z_FE, Z_REAR, Y_CABIN

BASE = d.ROOT / 'Wwise03-MOTOR06'
DEST = d.ROOT / 'Wwise03-DOOR02'
ORIGINAL = 'a36f67406d0cd0effbfa2761b8cbcfb39150add7d95b7a414d9707d20ae922a6'
TARGETS = {f'cab02_d30ku_inside_{group}_{band}_open_45m': key
           for group, key in [('eng13', 'e1'), ('eng2', 'e2')]
           for band in ('body', 'air')}
TARGETS['cab02_d30ku_inside_apu_open_45m'] = 'apu'


def author():
    assert d.sha256_file(BASE/d.ATT_REL) == ORIGINAL
    doc = ET.parse(BASE/d.ATT_REL)
    p = DoorWwiseProject(BASE)
    for name,key in TARGETS.items():
        att, = doc.findall(f".//Attenuation[@Name='{name}']")
        r = np.linalg.norm(np.array([[0, Y_CABIN, z] for z in (Z_REAR, Z_FE)])
                           - p.emitters[key].position, axis=1)
        for prop in ('VolumeDry','LowPassFilter'):
            points, = att.findall(f".//Curve[@Name='{prop}']/PointList")
            x,y = np.array([(float(t.findtext('XPos')),float(t.findtext('YPos'))) for t in points]).T
            assert np.all(np.diff(x)>0) and x[0]<r[0]<r[1]<x[-1]
            # Retain the original curve outside the cabin, including endpoint flags.
            for t,dist in zip(list(points),x):
                if r[0]<=dist<=r[1]:
                    points.remove(t)
            i=int(np.searchsorted(x,r[0]))
            for k,(dist,value) in enumerate(zip(r,np.interp(r,x,y))):
                node=ET.Element('Point')
                for tag,val in [('XPos',str(dist)),('YPos',str(value)),('Flags','0'),('SegmentShape','Linear')]:
                    ET.SubElement(node,tag).text=val
                points.insert(i+k,node)
    ET.indent(doc,space='\t')
    return doc


def prepare():
    if not __debug__ or DEST.exists():
        raise ValueError('Require a fresh DOOR02 directory and enabled assertions')
    import wwise_current as current
    assert current.identify(d.DEV_AUDIO_DIR)=='All'
    assert d.sha256_file(d.DEV_EXT_XML)==d.DEV_EXT_XML_SHA256
    doc=author()
    shutil.copytree(BASE,DEST,ignore=shutil.ignore_patterns(
        '.cache*','*.prof','*.wsettings','*.validationcache','*.akd',
        'GeneratedPCK','GeneratedSoundBanks','Stage','Stage.json',d.DEV_EXT_XML.name))
    (DEST/'Stage').mkdir()
    for name in current.expected('All'):
        if name!=d.PCK_NAME:
            shutil.copyfile(d.DEV_AUDIO_DIR/name,DEST/'Stage'/name)
    shutil.copyfile(d.DEV_EXT_XML,DEST/d.DEV_EXT_XML.name)
    doc.write(DEST/d.ATT_REL,encoding='utf-8',xml_declaration=True)
    print('DOOR02 authoring only',d.sha256_file(DEST/d.ATT_REL))


if __name__=='__main__':
    prepare()
