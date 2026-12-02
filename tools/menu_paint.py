"""Seven original car paints through one shared material-list LUT.

Geometry stays shared. Tokens are emitted only for the optional H40 menu/game
build; reference builds retain their original native descriptors and CPU faces.
"""
import copy,hashlib,json,struct,subprocess,zipfile,re
from pathlib import Path
from project_paths import ROOT,SSP_ASSEMBLER
from build_resources import command
from inspect_assets import resources
import convert_models as converter

TABLE_CPU=0x5000
HELPER_WORD=0x2400
PAINTS=7
CAR_RESOURCES=('car0','car1','car2','exp0','exp1','exp2','exp3')

class PaintCatalog:
 def __init__(self,directory):
  self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True)
  converter.BUILD=self.directory
  self.mapping,_,_=converter.material_tables();keys=set()
  with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip')as archive:
   for name in sorted(n for n in archive.namelist()if n.startswith('ST')and n.endswith('.P3S')):
    packed=self.directory/name;decoded=packed.with_suffix('.3SH');packed.write_bytes(archive.read(name))
    subprocess.run(command([ROOT/'third_party/stunpack/src/stunpack','-q',packed,decoded]),check=True,capture_output=True)
    for resource,raw in resources(decoded.read_bytes()):
     if resource not in CAR_RESOURCES:continue
     model=converter.convert(raw,0,self.mapping)
     for face in model['faces']:
      materials=model['source_primitives'][face['source_primitive']]['materials'];assert len(materials)==PAINTS
      for delta in ([0,1,2]if face.get('count')==12 else[0]):keys.add(tuple(self.mapping[min(m+delta,128)]for m in materials))
  self.keys=sorted(keys);assert len(self.keys)<256
  self.ids={key:i for i,key in enumerate(self.keys)}
  table=[]
  for key in self.keys:
   for value in key:
    flags=4 if value>15 else 0;table.extend([flags,converter.pattern_word(value,flags)])
  self.binary=struct.pack('>'+str(len(table))+'H',*table);assert TABLE_CPU+len(self.binary)<=0x6000
  (self.directory/'paint-lut.bin').write_bytes(self.binary)
  self.report=dict(paints=PAINTS,material_lists=len(self.keys),table_bytes=len(self.binary),table_cpu_address=TABLE_CPU,new_geometry_copies=0,sha256=hashlib.sha256(self.binary).hexdigest())
  (self.directory/'paint-lut.json').write_text(json.dumps(self.report,indent=2)+'\n')

 def token(self,materials,delta=0):return self.ids[tuple(self.mapping[min(m+delta,128)]for m in materials)]
 def address(self,token):return TABLE_CPU//2+token*PAINTS*2
 def model(self,model):
  out=copy.deepcopy(model)
  compact=model.get('car_paint_primitives')
  for face in out['faces']:
   primitive=(compact[face['queue_tag']&255] if compact is not None
              else model['source_primitives'][face['source_primitive']])
   materials=primitive['materials']
   face['color']=self.token(materials);face['flags']|=128
   if face.get('count')==12:face['wheel_colors']=(self.token(materials,1)<<8)|self.token(materials,2)
  return out

 def native(self,face,wide=True):
  count=face.get('count',len(face['vertices']));flags=face['flags'];colour=self.address(face['color'])
  if count==12:return [12,flags,colour,face['vertices'][0]*6,face['vertices'][3]*6,self.address(face['wheel_colors']&255),self.address(face['wheel_colors']>>8),face['queue_tag']]
  indices=face['vertices'][:3]+[0]*(3-len(face['vertices'][:3]))
  if count==4:
   fourth=face['vertices'][3]*(1 if wide else 6);assert fourth<256;flags|=fourth<<8
  return [count,flags,colour,*[i*6 for i in indices],face['depth_vertex']*6,face['queue_tag']]

 def declarations(self,original,name,model,*args,**kwargs):
  if ('car_paint_primitives' not in model and model.get('resource') not in CAR_RESOURCES) or not str(model.get('container','')).startswith('ST'):
   return original(name,model,*args,**kwargs)
  marked=self.model(model);lines=original(name,marked,*args,**kwargs)
  at=lines.index(f'static const u16 {name}_svp_faces[] ASSET={{')+1
  for i,face in enumerate(marked['faces']):lines[at+i]=','.join(map(str,self.native(face,kwargs.get('wide_quads',False))))+','
  return lines

 def install(self,rom,directory):
  directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
  def assemble(name,text):
   p=directory/(name+'.svp');b=directory/(name+'.bin');p.write_text(text)
   r=subprocess.run(command([SSP_ASSEMBLER,p,b]),capture_output=True,text=True,check=True);assert 'Application error'not in r.stdout
   return b.read_bytes(),{n:int(v,16)for n,v in re.findall(r'(?m)^(\w+) -> ([0-9A-Fa-f]+)$',r.stdout)}
  old,_=assemble('paint-original','org 0000\n    ld B[1c], a\n    ld r4, 40\n')
  call,_=assemble('paint-call',f'org 0000\n    call always, {HELPER_WORD:04x}\n');assert len(old)==len(call)==4
  positions=[i for i in range(0x1a000,0x1a800,2)if rom[i:i+4]==old];assert len(positions)==1
  code,labels=assemble('menu-paint',(ROOT/'src/svp/menu_paint.svp').read_text());start=HELPER_WORD*2;end=labels['menu_paint_end']*2
  assert end<=TABLE_CPU and not any(rom[start:end]) and not any(rom[TABLE_CPU:TABLE_CPU+len(self.binary)])
  rom[positions[0]:positions[0]+4]=call;rom[start:end]=code[start:end];rom[TABLE_CPU:TABLE_CPU+len(self.binary)]=self.binary
  return dict(**self.report,helper_bytes=end-start,geometry_operand_address=positions[0])
