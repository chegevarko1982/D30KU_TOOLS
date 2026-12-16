"""Build only an unmounted XML prototype, never call Wwise or copy into a project."""
from generate import *
from generate_fx import guid,SHAPE,BYPASS,check_rtpc
import copy
install=Path('C:/Audiokinetic/Wwise2022.1.13.8454/Authoring')
schema=ET.parse(install/'Data/WObjects/WObjects.xml')
xml=ET.parse(install/'x64/Release/bin/Plugins/AkParametricEQ.xml')
assert schema.find(".//Property[@Name='OverrideEffect']") is not None
assert schema.find(".//Property[@Name='BypassEffect0'][@SupportRTPCType='Boolean']") is not None
assert xml.find(".//EffectPlugin[@PluginID='105']") is not None
eq=ET.parse(HERE/'D30KU_GSH_EQ.sandbox.wwu')
fx=eq.find('.//Effect')
for n in SHAPE:
 p=xml.find(f".//Property[@Name='{n}']")
 assert p.get('SupportRTPCType')=='Additive'
 span=p.find('.//Range')
 if span is not None:assert float(span.findtext('Min'))<=SHAPE[n][-1][1]<=float(span.findtext('Max'))
for i,name in enumerate(['Peaking','High Shelf','Peaking'],1):
 key='FilterTypeBand'+str(i)
 assert xml.find(f".//Property[@Name='{key}']//Value[@DisplayName='{name}']").text==fx.find(f"./PropertyList/Property[@Name='{key}']").get('Value')
types={v.text for v in xml.findall(".//Property[@Name='QFactorBand2']//PropertyDependency[@Name='FilterTypeBand2']//Value")}
assert '5' not in types and '6' in types
source=PROJECT/FILES['actors'];raw=source.read_bytes()
assert hashlib.sha256(raw).hexdigest()==json.loads((HERE/'verification.json').read_text())['inputs_sha256']['actors']
actor=ET.fromstring(raw);before=ET.tostring(actor)
targets={e['target_id'] for e in csv.DictReader(open(HERE/'actor_routes.csv',encoding='utf8'))}
nodes=[e for e in actor.iter() if e.get('ID') in targets and e.tag in ('Sound','BlendContainer')]
assert len(nodes)==len(targets)==47
assert not any(e.get('Name','').startswith(('Effect0','Effect1','Effect2','Effect3','BypassEffect','OverrideEffect')) for e in actor.iter() if e.tag in ('Property','Reference'))
param=ET.parse(HERE/'D30KU_Tu154M.game_parameters.sandbox.wwu').find('.//WorkUnit').get('ID')
bypass=ET.parse(HERE/'bypass_effect0.sandbox.xml').getroot()
ids={x.get('ID') for x in actor.iter()};short={x.get('ShortID') for x in actor.iter()}
undo=[]
def put(p,t,at=None,**kw):
 e=ET.Element(t,**kw);p.insert(len(p) if at is None else at,e);undo.append((p,e));return e
for obj in nodes:
 key=obj.get('ID');props=obj.find('PropertyList')
 put(props,'Property',Name='OverrideEffect',Type='bool',Value='True')
 put(put(put(props,'Property',Name='BypassEffect0',Type='bool'),'ValueList'),'Value').text='True'
 refs=obj.find('ReferenceList')
 if refs is None:refs=put(obj,'ReferenceList',1)
 link=put(refs,'Reference',Name='Effect0',**{k:fx.get(k) for k in ('PluginName','CompanyID','PluginID','PluginType')})
 put(link,'ObjectRef',Name=fx.get('Name'),ID=fx.get('ID'),WorkUnitID=eq.find('.//WorkUnit').get('ID'))
 lists=obj.find('ObjectLists')
 if lists is None:lists=put(obj,'ObjectLists')
 ol=lists.find("ObjectList[@Name='RTPC']")
 if ol is None:ol=put(lists,'ObjectList',Name='RTPC')
 local=put(put(ol,'Reference'),'Local');rt=copy.deepcopy(bypass)
 for el in (rt,rt.find('.//Curve')):
  uid=guid(key+el.tag);assert uid not in ids;ids.add(uid);el.set('ID',uid)
 sid=str(int(hashlib.sha256(key.encode()).hexdigest()[:8],16)&0x3FFFFFFF)
 assert sid not in short and sid!='0';short.add(sid);rt.set('ShortID',sid)
 check_rtpc(rt,{'BypassEffect0':BYPASS},param)
 local.append(rt)
prototype=copy.deepcopy(actor)
for parent,child in reversed(undo):parent.remove(child)
assert ET.tostring(actor)==before and source.read_bytes()==raw
ET.indent(prototype,space='\t')
payload=ET.tostring(prototype,encoding='utf8',xml_declaration=True,short_empty_elements=True).replace(b' />',b'/>')
tree=ET.fromstring(payload)
assert len(tree.findall(f".//ObjectRef[@Name='{KEY}']"))==47
assert len(tree.findall(".//ObjectRef[@Name='D30KU_GSH_EQ']"))==47
assert all(e.get('ID') in targets for e in tree.iter() if e.find("./ReferenceList/Reference[@Name='Effect0']") is not None)
(HERE/'Actors.sandbox.wwu').write_bytes(payload)
print('PASS 47 local effect references + 47 bypass curves; EQ enum and RTPC schema OK; high shelf Q unavailable')
