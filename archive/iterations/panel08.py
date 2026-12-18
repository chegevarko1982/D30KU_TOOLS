"""PANEL-08: generate local camera-relative switch sources, without deploying or building a bank."""
from pathlib import Path
from collections import Counter
import copy
import re
import uuid
import json
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

import numpy as np
import panel06_map as geom
import elec06 as old
import motor11 as motor

e = old.e
ROOT = e.ROOT
BASE = ROOT/'.astra/efb03-motor11/release/zz-tu154m-d30ku-sound-dev'/old.COMMON
WW = motor.tools.out/'motor11-first'
WORK = ROOT/'.astra/panel08'
MODEL = Path(e.MODEL)
SOUND = Path('sound.xml')
FALL = e.panel.fallback('metal')
UNKNOWN = 'D30KU_P08_UNMATCHED'
EXTRA = e.EXTRA


def output(i):
    return f'D30KU_P08_SWITCH_{i:03d}'


def event(i):
    return f'panel08_switch_{i:03d}'


def geometry():
    path = old.MODEL.parent/'x0_TU154M_2024_interior.gltf'
    assert geom.digest(path)=='1768dbc5848d554f8eddf7b3fc8ca2e7907f86ed3d323ebbcea4ddcffb4beec9'
    scene = geom.Scene(path)
    clicks, anim = geom.interaction_index(ET.parse(old.MODEL))
    rows = {r['lvar']:r for r in e.rows()}
    assert len(rows)==156 and not set(rows).intersection(EXTRA)
    out={}
    for k in sorted(set(rows)|set(EXTRA)):
        zones=list(dict.fromkeys(c.node for c in clicks[k]))
        assert zones and all(len(scene.names[n])==1 for n in zones),k
        centers=np.array([np.mean(scene.bounds(scene.names[n][0]),axis=0) for n in zones])
        split=False
        if k in rows:
            r=rows[k]
            xyz=np.array([float(r[a+'_m']) for a in 'xyz'])
            assert min(np.linalg.norm(centers-xyz,axis=1))<.055,k
            animation=anim[r['swanim']]
        else:
            split=bool(np.linalg.norm(np.ptp(centers,axis=0))>.06)
            # One LVar can be written by separated controls. Do not invent a
            # midpoint between different panels. Prefer the primary RC-40 writer.
            xyz=centers[0] if split else centers.mean(axis=0)
            animation=anim['T154X_swanim_tu154b2_custom_'+k.removeprefix('T154_')]
        assert abs(xyz[0])<1.6 and 16 < xyz[2] < 22,k
        candidates={scene.names[n][0] for n in zones}
        for a in animation|anim[k]:
            candidates.update(scene.animation_targets[a])
        good=[]
        for i in candidates:
            name=scene.nodes[i].get('name')
            if not name or len(scene.names[name])!=1:continue
            distance=float(np.linalg.norm(scene.world[i][:3,3]-xyz))
            if distance<.025:
                good.append((distance,name,i))
        point={'xyz':xyz.tolist(),'split':split,'source':zones[0]}
        if good:
            distance,name,i=min(good)
            point.update(node=name,error=distance,xyz=scene.world[i][:3,3].tolist())
        out[k]=point
    return out


def attach(s,point):
    for axis in 'XYZ':
        s.attrib.pop('Position'+axis,None)
    if 'node' in point:
        s.set('NodeName',point['node'])
    else:
        # Keep the verified aircraft datum conversion for meshes with remote pivots.
        x,y,z=point['xyz']
        for axis,v in zip('XYZ',(-x,y,z)):
            s.set('Position'+axis,f'{v:.6f}')


def model_patch(b):
    # Mirror ELEC-06's two aggregate queues. Preserve all original capture,
    # clock matching, timing, contacts and debounce decisions.
    tree=ET.fromstring(b)
    code=tree.find(".//Component[@ID='D30KU_PANEL06']//UPDATE_CODE").text
    src=code
    def add(marker, text, before=True):
        nonlocal code
        assert code.count(marker)==1,marker
        code=code.replace(marker,text+'\n'+marker if before else marker+'\n'+text)
    init=[]
    dispatch={27:[],28:[]}
    for i,k in enumerate(EXTRA):
        pending=f'D30KU_P08_Q_{i}'
        var=output(i)
        raw=f'D30KU_CAB_RAW_{i}'
        marker=f'l4 (>L:{raw}, number)'
        # Append to the correct per-source backlog on the actual physical edge.
        add(marker,e.panel._increment(pending))
        init.extend([f'0 (>L:{pending}, number)',f'(L:{var}, number) (>L:{var}, number)'])
        reg=27 if old.engineer(k) else 28
        # A matched early metal2/plastic can consume a transition without
        # producing a metal click. Remove that transition silently as before.
        dispatch[reg].append(
            f'l{reg} 0 > (L:{pending}, number) 0 > and if{{\n'
            f'l{reg} (L:{pending}, number) min sp29\n'
            f'l26 0 > if{{ (L:{var}, number) l26 l29 min + (>L:{var}, number) l26 l29 - 0 max sp26 }}\n'
            f'(L:{pending}, number) l29 - (>L:{pending}, number) l{reg} l29 - sp{reg}\n}}')
    begin='0 sp19 0 sp21 0 sp22 0 sp23 0 sp25'
    add(begin,f'(L:{FALL}, number) sp26')
    # Capture edge totals before the first matching block can consume them.
    add('(L:D30KU_FE_QUEUE, number) sp24',
        '(L:D30KU_FE_QUEUE, number) l21 + sp27\n(L:D30KU_CAB_PENDING, number) l19 + sp28')
    stamp='D30KU_P08_CLOCK_TIME'
    held='D30KU_P08_CLOCKS'
    clear=e.panel.EDGE_INVALID
    window=e.panel.EDGE_WINDOW
    # Compare totals after matching, using the delta of the old counter solely
    # as a budget. A clock leading an edge gets the original 35 ms window.
    tail=[f'l27 l24 - sp27 l28 l20 - sp28',
          f'(L:{FALL}, number) l26 - sp26',
          f'(L:{held}, number) 0 > l0 (L:{stamp}, number) - {window} > and if{{',
          f'(L:{UNKNOWN}, number) (L:{held}, number) + (>L:{UNKNOWN}, number) 0 (>L:{held}, number) }}',
          f'l26 0 > (L:{held}, number) 0 == and if{{ l0 (>L:{stamp}, number) }}',
          f'l26 (L:{held}, number) + sp26']
    for reg,items in dispatch.items():
        tail.extend([f'l{reg} 0 > if{{',*items,'}'])
    tail.append(f'l26 (>L:{held}, number)')
    add('l24 (>L:D30KU_FE_QUEUE, number)','\n'.join(tail),False)
    init.extend([f'0 (>L:{held}, number)',f'{clear} (>L:{stamp}, number)'])
    add('1 (>L:D30KU_PANEL06_ACTIVE, bool)','\n'.join(init))
    def enc(s):
        return escape(s).replace('\n','\r\n').encode()
    assert b.count(enc(src))==1
    return b.replace(enc(src),enc(code))


def guid(token):
    return '{'+str(uuid.uuid5(uuid.NAMESPACE_URL,'D30KU/PANEL08/'+token)).upper()+'}'


def generate():
    assert geom.digest(WW/motor.PCK)=='ab3c89828242db85a87be3c1f8f9774cef6039cdb84f3314470378978d7bffb6'
    assert geom.digest(BASE/'sound'/SOUND)=='327f6873cca2b937a6574e4d56438d4fa9d1e64b6e38d0d4916c28b67a8069f9'
    assert geom.digest(BASE/'model'/MODEL)=='5ef02ed4f2da2d220801f9dc2d0d9e2ae4d7be9ba2bd1df7aeb929aaab557899'
    points=geometry()
    xml=ET.parse(BASE/'sound'/SOUND)
    ev=ET.parse(WW/e.EV)
    att=ET.parse(WW/e.ATT)
    group=xml.find('.//SimVarSounds')
    source=group.find(f"Sound[@LocalVar='{FALL}']")
    source.set('LocalVar',UNKNOWN)
    mapping=old.routes()
    for r in e.rows():
        k=r['lvar']
        local=mapping.get(e.panel.output(r),e.panel.output(r))
        s,=group.findall(f"Sound[@LocalVar='{local}']")
        attach(s,points[k])
    events=ev.find('.//WorkUnit/ChildrenList')
    parent=events.find(f"Event[@Name='{e.PREFIX}panel_toggle']")
    for i,k in enumerate(EXTRA):
        obj=copy.deepcopy(parent)
        obj.attrib.update(Name=e.PREFIX+event(i),ID=guid('event/'+k))
        action,=obj.iter('Action')
        action.attrib.update(ID=guid('action/'+k),ShortID=str(168000001+i))
        events.append(obj)
        s=copy.deepcopy(source)
        s.attrib.update(LocalVar=output(i),WwiseEvent=event(i))
        attach(s,points[k])
        group.append(s)
    profile=att.find(".//Attenuation[@Name='panel07_local']")
    # Separate the switch families from levers, caps and other shared users.
    profile=copy.deepcopy(profile)
    profile.attrib.update(Name='panel08_switch',ID=guid('attenuation'),ShortID='168000000')
    for curve in profile.iter('Curve'):
        curve.set('ID',guid('spread/'+curve.get('Name')))
    att.find('.//WorkUnit/ChildrenList').append(profile)
    mixer=ET.parse(WW/e.AM)
    for name in ('panel_toggle','panel_sleeve_c','panel05_metal2'):
        obj=mixer.find(f".//RandomSequenceContainer[@Name='{name}']")
        ref=obj.find("./ReferenceList/Reference[@Name='Attenuation']/ObjectRef")
        assert ref.get('Name')=='panel07_local'
        ref.attrib.update(Name=profile.get('Name'),ID=profile.get('ID'))
    spread=profile.findall(".//Curve[@Name='Spread']//Point/YPos")
    assert [n.text for n in spread]==['40','40']
    for n in spread:n.text='8'
    def render(tree):
        return ET.tostring(tree.getroot(),encoding='utf-8',xml_declaration=True)
    return {MODEL:model_patch((BASE/'model'/MODEL).read_bytes()),SOUND:render(xml),
            e.EV:render(ev),e.ATT:render(att),e.AM:render(mixer)},points


def author():
    files,points=generate()
    for rel,data in files.items():
        ET.fromstring(data)
        path=WORK/rel
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(data)
    (WORK/'anchors.json').write_text(json.dumps(points,indent=2),encoding='utf8')
    print('PANEL-08 inputs only',len(points),Counter('node' if 'node' in p else 'xyz' for p in points.values()),
          'multi-writer',sum(p['split'] for p in points.values()))


if __name__=='__main__':
    assert __debug__
    author()
