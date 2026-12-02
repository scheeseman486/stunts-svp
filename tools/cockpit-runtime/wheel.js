// Source masks remain editable-project data. Rebuild the 4bpp patches from the current dash.
function layerTiles(layer){
  if(!layer || typeof layer!=='object'||Array.isArray(layer))throw Error('Expected a wheel tile layer.');
  return Object.entries(layer).map(([key,encoded])=>{
    const id=Number(key);
    if(!Number.isInteger(id)||String(id)!==key||id<0||id>=896||typeof encoded!=='string'||encoded.length!==344)
      throw Error('Invalid 8×8 RGBA layer tile.');
    const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
    if(bytes.length!==256)throw Error('Invalid RGBA tile length.');
    return [id,bytes];
  });
}
function layerProject(template,source,full=false){
  if(source.format!=='cockpit-wheel-layers-v1')throw Error('Choose an exported wheel layer file.');
  const p=validate(structuredClone(template));
  if(typeof source.name!=='string'||!source.name.trim())throw Error('Missing cockpit name.');
  p.name=source.name;p.width=256;p.height=224;
  const r=full||!source.centreRegion?[0,0,256,224]:source.centreRegion;
  if(r.length!==4||r.some(n=>!Number.isInteger(n)||n<0||n%8)||r[2]<8||r[3]<8||r[0]+r[2]>256||r[1]+r[3]>224)
    throw Error('Invalid centre replacement rectangle.');
  const region=new Set(positions({x:r[0]/8,y:r[1]/8,w:r[2]/8,h:r[3]/8}));
  for(const id of region)p.cells[id]={code:BLANK,bank:1,h:false,v:false};
  let approximated=0;
  for(const [id,bytes] of layerTiles(source.base)){
    if(!region.has(id))continue;
    const counts=new Map(),cols=[];
    for(let k=0;k<256;k+=4){
      const c=bytes[k+3]>=128?md(bytes[k],bytes[k+1],bytes[k+2]):-1;
      cols.push(c);if(c>=0)counts.set(c,(counts.get(c)||0)+1);
    }
    const bank=bestBank(counts,p.palettes),palette=p.palettes[bank];
    p.cells[id].bank=bank;p.cells[id].code=cols.map(c=>{
      if(c<0)return '0';
      const slot=nearest(c,palette);if(palette[slot]!==c)approximated++;return hex(slot);
    }).join('');
  }
  if(source.gearBackground){
    p.gearUnderlay??={};
    for(const [id,rgba] of layerTiles(source.gearBackground)){
      if(region.has(id) || !p.gearUnderlay[id])p.gearUnderlay[id]={...p.cells[id]};
      p.cells[id]=p.gearUnderlay[id];
      const old=p.cells[id],under=flip(old.code,old.h,old.v),cols=[],counts=new Map();
      for(let i=0;i<64;i++){
        const a=rgba[i*4+3]/255,base=rgb(p.palettes[old.bank][parseInt(under[i],16)]);
        const c=md(...base.map((v,k)=>Math.round(v*(1-a)+rgba[i*4+k]*a)));
        cols.push(c);counts.set(c,(counts.get(c)||0)+1);
      }
      const bank=bestBank(counts,p.palettes);
      p.cells[id]={code:cols.map(c=>hex(nearest(c,p.palettes[bank]))).join(''),bank,h:false,v:false};
    }
  }
  if(source.gearKnob){
    const src=source.gearKnob,rgba=Uint8Array.from(atob(src.rgba),c=>c.charCodeAt(0));
    const {w,h}=knobSize(src),count=w*h*64;
    if(![w,h].every(n=>Number.isInteger(n)&&n>=1&&n<=4)||rgba.length!==count*4)throw Error('Gear knob RGBA data must match its tile dimensions.');
    const cols=Array.from({length:count},(_,i)=>rgba[i*4+3]<128?-1:md(...rgba.slice(i*4,i*4+3))),counts=new Map();
    for(const c of cols)if(c>=0)counts.set(c,(counts.get(c)||0)+1);
    const bank=bestBank(counts,p.palettes),patterns=[];
    for(let x=0;x<w;x++)for(let y=0;y<h;y++)patterns.push(Array.from({length:64},(_,i)=>{
      const c=cols[(y*8+(i>>3))*w*8+x*8+i%8];return c<0?'0':hex(nearest(c,p.palettes[bank]));
    }).join(''));
    // Imported position is neutral; other gear points await artist placement.
    p.gearKnob={w,h,bank,patterns,positions:Object.fromEntries(cockpitGears(p).map(g=>[g,p.gearKnob?.positions[g]??{x:src.x,y:src.y}]))};
  }
  p.approximated=approximated;p.wheels=source.wheels;return validate(p);
}
function bakeWheel(p,side){
  const changes=new Map();
  for(const [id,rgba] of layerTiles(p.wheels[side])){
    const c=p.cells[id], palette=p.palettes[c.bank],base=flip(c.code,c.h,c.v);
    let code='';
    for(let i=0;i<64;i++){
      const a=rgba[i*4+3];
      if(!a){code+=base[i];continue;}
      const under=rgb(base[i]==='0'?0:palette[parseInt(base[i],16)]), channels=under.map((v,k)=>(rgba[i*4+k]*a+v*(255-a))/255);
      code+=hex(nearest(md(...channels),palette));
    }
    if(code!==base)changes.set(id,{code,bank:c.bank,h:false,v:false});
  }
  return changes;
}
// Tile coordinates on the 32-column screen map. Only persistent opaque
// Plane A cells may keep their cockpit name word across world-buffer flips.
function cockpitCoveredCells(project){
  const r=project.view, cells=[];
  const sprites=new Set(project.sprites.flatMap(positions));
  for(let y=r.y/8;y<(r.y+r.h)/8;y++)for(let x=r.x/8;x<(r.x+r.w)/8;x++){
    const id=y*COLS+x;
    if(sprites.has(id)||project.cells[id].code.includes('0'))continue;
    if(project.gearUnderlay?.[id]?.code.includes('0'))continue;
    cells.push(id);
  }
  // Wheel patches composite onto the base and cannot erase an opaque pixel.
  return cells;
}
function exportWheelPreview(project,pose,gearbox){
  const p=gearbox?project:gearboxOff(project);
  const patch=pose==='centre'?new Map():bakeWheel(p,pose);
  const cells=p.cells.map((cell,i)=>patch.get(i)??cell);
  const data=exportVDP({...p,cells,gearUnderlay:undefined});
  data.worldRenderMask={tileSize:8,screenColumns:COLS,skipScreenCells:cockpitCoveredCells(project)};
  const source=project.sharedTilemaps?.source;
  const reference=source==='ANSX/ANSX.cockpit' && typeof ansxStarter!=='undefined' ? ansxStarter :
                  source==='PMIN/PMIN.cockpit' && typeof pminStarter!=='undefined' ? pminStarter : null;
  if(reference){
    const shared={source:project.sharedTilemaps.source};
    for(const name of gearbox?['roof','gearbox']:['roof']){
      shared[name]=project.sharedTilemaps[name].filter(i=>{
        const src=reference.cells[i],word=data.planeWords[i],bank=word>>13&3;
        return src && bank===src.bank && flip(data.patterns4bppHex[word&2047],!!(word&2048),!!(word&4096))===flip(src.code,src.h,src.v) &&
          [...src.code].every(c=>p.palettes[bank][parseInt(c,16)]===reference.palettes[bank][parseInt(c,16)]);
      });
    }
    data.sharedTilemaps=shared;
  }
  if(data.gearKnob && project.sharedSprites?.gearKnob==='COUN/static.cockpit.json' && typeof sampleProject!=='undefined'){
    const knob=data.gearKnob, ref=sampleProject.gearKnob, size=knobSize(knob), refSize=knobSize(ref);
    const sameArt=size.w===refSize.w && size.h===refSize.h && knob.patterns.every((code,i)=>code===ref.patterns[i]);
    const slots=new Set(knob.patterns.join(''));
    if(sameArt && [...slots].every(c=>c==='0' || p.palettes[knob.bank][parseInt(c,16)]===sampleProject.palettes[ref.bank][parseInt(c,16)]))
      data.sharedSprites={gearKnob:project.sharedSprites.gearKnob};
  }
  data.pose=pose;
  data.gearbox=gearbox;
  return data;
}
function wheelStates(p,analysePose=analyse){
  if(!p.wheels)throw Error('Import wheel layers first.');
  if(p.profile!==STATIC_PROFILE||p.sprites.length)throw Error('Wheel ROM packs require the static Plane A layout.');
  const states={}, counts={};
  for(const gearbox of (p.gearUnderlay?[false,true]:[!!p.gearKnob])){
   const baseProject=gearbox?p:gearboxOff(p);
   for(const pose of ['centre','left','right']){
    const key=gearbox&&p.gearUnderlay?pose+'+gearbox':pose;
    const patch=pose==='centre'?new Map():bakeWheel(baseProject,pose);
    const q={...baseProject,cells:baseProject.cells.map((c,i)=>patch.get(i)??c)};
    const s=analysePose(q);if(s.warnings?.length)throw Error(pose+' · '+s.warnings.join(' '));
    counts[key]=patch.size;
    const base=states.centre?.patterns??[],lookup=new Map(base.map((v,i)=>[v,i]));
    const used=new Set(s.patterns.filter(v=>lookup.has(v)).map(v=>lookup.get(v)));
    let next=0;
    const slots=s.patterns.map(pattern=>{
      if(lookup.has(pattern))return lookup.get(pattern);
      while(used.has(next))next++;
      used.add(next);return next++;
    });
    const patterns=[];s.patterns.forEach((v,i)=>patterns[slots[i]]=v);
    const map=s.map.map(word=>(word&0xf800)|slots[word&2047]);
    states[key]={patterns,map,pose,gearbox};
   }
  }
  return {states,counts};
}
const wheelPhysical=i=>i<128?512+i:1152+i-128;
const wheelBytes=code=>Uint8Array.from(code.match(/../g),b=>parseInt(b,16));
const wordBytes=words=>Uint8Array.from(words.flatMap(w=>[w>>8,w&255]));
function wheelWrites(p,from,to){
  const writes=[];
  function add(address,bytes){
    const last=writes.at(-1);
    if(last && last.address+last.data.length===address)last.data.push(...bytes);
    else writes.push({address,data:[...bytes]});
  }
  to.patterns.forEach((pattern,i)=>{
    if(pattern!==from?.patterns[i])add(wheelPhysical(i)*32,wheelBytes(pattern));
  });
  for(let y=0;y<28;y++)for(let half=0;half<2;half++)for(let x=0;x<32;x++){
    const i=y*32+x,r=p.view;
    if(y*8>=r.y&&y*8<r.y+r.h&&x*8>=r.x&&x*8<r.x+r.w)continue;
    const word=to.map[i];
    if(from?.map[i]!==word)add(0xc000+y*128+half*64+x*2,wordBytes([(word&0xf800)|wheelPhysical(word&2047)]));
  }
  if(!from)add(DOT_ADDRESS,wheelBytes(steeringAsset.pattern));
  if(to.gearbox && !from?.gearbox && p.gearKnob)add(KNOB_ADDRESS,wheelBytes(p.gearKnob.patterns.join('')));
  const step=state=>({centre:0,left:-15,right:15})[state.pose];
  add(SAT_ADDRESS,wordBytes([...dotWords(p,step(to),to.gearbox&&p.gearKnob?1:0),...(to.gearbox&&!from?.gearbox&&p.gearKnob?knobWords(p):[])]));
  return writes;
}
function writeStream(writes){
  const data=[...wordBytes([writes.length])];
  for(const {address,data:bytes} of writes)data.push(...wordBytes([address,bytes.length]),...bytes);
  return Uint8Array.from(data);
}
async function wheelPack(p){
  const {states,counts}=wheelStates(p);
  const cramWrites=cockpitCramWrites(p).map(w=>({address:w.startWord*2,data:[...wordBytes(w.words)]}));
  const raw=new Blob([writeStream(cramWrites),writeStream(wheelWrites(p,null,states.centre))]);
  const compressed=await new Response(raw.stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer();
  const sections=[compressed],manifest={format:'cockpit-rom-v1',screen:[256,224],view:p.view,counts,...instrumentRecipe(p),raceTimer:{...raceTimerPosition(p)},steeringDot:{satAddress:SAT_ADDRESS,patternAddress:DOT_ADDRESS,positions:Array.from({length:61},(_,i)=>dotPoint(p,i-30))},
    gearKnob:p.gearKnob?{...p.gearKnob,patternAddress:KNOB_ADDRESS,satAddress:SAT_ADDRESS+8}:undefined,
    centre:{codec:'gzip',offset:0,length:compressed.byteLength,decodedBytes:raw.size},transitions:{}};
  let offset=compressed.byteLength;
  for(const from of Object.keys(states))for(const to of Object.keys(states)){
    if(from===to)continue;
    if(states[from].gearbox!==states[to].gearbox && states[from].pose!==states[to].pose)continue;
    const writes=wheelWrites(p,states[from],states[to]),bytes=writeStream(writes);
    manifest.transitions[from+'-'+to]={codec:'raw',offset,length:bytes.length,
      vramBytes:writes.reduce((sum,w)=>sum+w.data.length,0),runs:writes.length};
    sections.push(bytes);offset+=bytes.length;
  }
  const header=new TextEncoder().encode(JSON.stringify(manifest)),len=new DataView(new ArrayBuffer(4));
  len.setUint32(0,header.length);
  return new Blob(['CWP1',len.buffer,header,...sections],{type:'application/octet-stream'});
}
