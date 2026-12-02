// Fixed H32 screen, visible Plane A cells, and local (relocatable) pattern indices.
const COLS = 32, ROWS = 28, BLANK = '0'.repeat(64);
const STATIC_PROFILE='svp-static-256x128-v1', PLANNING_PROFILE='planning';
const STATIC_VIEW=Object.freeze({x:0,y:16,w:256,h:128});
const STATIC_POOLS=Object.freeze([{startByte:0x4000,bytes:4096},{startByte:0x9000,bytes:4096}]);
const reservedRow=y=>y===0||y===27;
const reservedCell=i=>reservedRow(Math.floor(i/COLS));
const sameView=r=>['x','y','w','h'].every(k=>r[k]===STATIC_VIEW[k]);
const runtimeView=r=>((r.y===16&&r.h===128)||(r.y===24&&r.h===120))&&r.x>=0&&r.w>=8&&r.x+r.w<=256&&r.x%8===0&&r.w%8===0;
const hex = n => n.toString(16);
const channel = n => Math.round(n * 255 / 7);
const rgb = c => [channel(c >> 6), channel((c >> 3) & 7), channel(c & 7)];
const cram = c => ((c & 7) << 9) | ((c >> 3 & 7) << 5) | ((c >> 6) << 1);
const color = c => '#' + rgb(c).map(n => n.toString(16).padStart(2,'0')).join('');
const md = (r,g,b) => (Math.round(r*7/255)<<6) | (Math.round(g*7/255)<<3) | Math.round(b*7/255);
function positions({x,y,w,h}) {
  const result = [];
  for(let j=y;j<y+h;j++) for(let i=x;i<x+w;i++) result.push(j*COLS+i);
  return result;
}
function flip(code,h,v) {
  let result='';
  for(let y=0;y<8;y++) for(let x=0;x<8;x++) result+=code[(v?7-y:y)*8+(h?7-x:x)];
  return result;
}
function distance(a,b) {
  return ((a>>6)-(b>>6))**2 + ((a>>3&7)-(b>>3&7))**2 + ((a&7)-(b&7))**2;
}
function nearest(c,palette) {
  let slot=1;
  for(let i=2;i<palette.length;i++) if(distance(c,palette[i])<distance(c,palette[slot])) slot=i;
  return slot;
}
const sceneLine = sceneWords.map(w => ((w >> 1 & 7) << 6) | ((w >> 5 & 7) << 3) | (w >> 9 & 7));
const DOT_SLOT=14, DOT_BLUE=md(85,85,255), DOT_ADDRESS=0xff20, SAT_ADDRESS=0xfc00;
// The H40 race HUD positions its 32 × 8 clock in absolute screen pixels.
const defaultRaceTimer=Object.freeze({x:112,y:18});
const raceTimerPosition=p=>p.raceTimer??defaultRaceTimer;
function steeringConfig(p){
  const car=Object.keys(steeringAsset.tracks).find(k=>p.name.toUpperCase().includes(k))||'COUN';
  return p.steeringDot??{car,x:steeringAsset.tracks[car][0][0],y:steeringAsset.tracks[car][0][1]};
}
function dotPoint(p,step=0){
  const {car,x,y,offsets,pointOffsets}=steeringConfig(p),track=steeringAsset.tracks[car];
  const index=Math.min(30,Math.abs(step)), delta=offsets?.[index]??[track[index][0]-track[0][0],track[index][1]-track[0][1]];
  return {x:Math.max(0,Math.min(248,x+(pointOffsets?.[step]?.[0]??Math.sign(step)*delta[0]))),
          y:Math.max(8,Math.min(208,y+(pointOffsets?.[step]?.[1]??delta[1])))};
}
function moveDotPoint(p,step,x,y){
  const d=steeringConfig(p);
  if(step===0){p.steeringDot={...d,x,y};return;}
  const offsets={...d.offsets,[Math.abs(step)]:[(x-d.x)*Math.sign(step),y-d.y]};
  const pointOffsets={...d.pointOffsets};
  delete pointOffsets[step];delete pointOffsets[-step];
  p.steeringDot={...d,offsets};
  if(d.pointOffsets)p.steeringDot.pointOffsets=pointOffsets;
}
function dotWords(p,step=0,link=0){
  const {x,y}=dotPoint(p,step);return [y+128,link,0xa000|(DOT_ADDRESS/32),x+128];
}
const KNOB_ADDRESS=0xff40, GEARS=['N','R','1','2','3','4','5','6'];
function cockpitGears(p){
  const name=(p.name+' '+(p.starterId||'')).toUpperCase();
  const car=Object.keys(steeringAsset.gearCounts).find(id=>name.includes(id));
  const count=steeringAsset.gearCounts[car] ?? (name.includes('COUNTACH')?5:6);
  return GEARS.slice(0,count+2);
}
// DOS seg001 loc_17B93 advances one axis per simulation tick.
function shiftSamples(positions,from,to,step=6){
  let {x,y}=positions[from];
  const target=positions[to],neutralY=positions.N.y,samples=[{x,y}];
  const advance=(a,b)=>a+Math.sign(b-a)*Math.min(step,Math.abs(b-a));
  while(x!==target.x || y!==target.y){
    if(x===target.x)y=advance(y,target.y);
    else if(y===neutralY)x=advance(x,target.x);
    else y=advance(y,neutralY);
    samples.push({x,y});
  }
  return samples;
}
// Sprite dimensions are in tiles. Older layouts use a 2 × 2 knob.
function knobSize(k){
  return {w:k?.w??2,h:k?.h??2};
}
function knobWords(p,gear='N',link=0){
  const k=p.gearKnob,{x,y}=k.positions[gear];
  const {w,h}=knobSize(k);
  return [y+128,((w-1)<<10)|((h-1)<<8)|link,0x8000|(k.bank<<13)|(KNOB_ADDRESS/32),x+128];
}
// Preserve the original editable palette where possible by relocating its former slot.
function reserveDotBlue(p){
  const line=p.palettes[1];
  if(line[DOT_SLOT]===DOT_BLUE)return;
  const owned=new Map();
  for(const s of p.sprites)for(const id of positions(s))owned.set(id,s.bank);
  const cells=p.cells.filter((c,i)=>(owned.get(i)??c.bank)===1);
  const used=new Set(cells.flatMap(c=>[...new Set(c.code)]));
  let other=line.findIndex((c,i)=>i>1 && i!==DOT_SLOT && c===DOT_BLUE);
  if(other<0)other=line.findIndex((c,i)=>i>1 && i!==DOT_SLOT && !used.has(hex(i)));
  if(other>=0){
    for(const c of cells)c.code=c.code.replace(/[0-9a-f]/g,ch=>ch==='e'?hex(other):ch===hex(other)?'e':ch);
    line[other]=line[DOT_SLOT];
  }else{
    const original=line.slice();
    line[DOT_SLOT]=DOT_BLUE;
    let changed=0;
    for(const [id,cell] of p.cells.entries()){
      if((owned.get(id)??cell.bank)!==1 || !cell.code.includes(hex(DOT_SLOT)))continue;
      const counts=new Map();
      for(const ch of cell.code)if(ch!=='0'){
        const c=original[parseInt(ch,16)];
        counts.set(c,(counts.get(c)||0)+1);
      }
      const bank=owned.has(id)?1:bestBank(counts,p.palettes);
      const palette=p.palettes[bank];
      cell.code=Array.from(cell.code,ch=>{
        if(ch==='0')return ch;
        const index=parseInt(ch,16),c=original[index];
        const slot=bank===1&&index!==DOT_SLOT?index:nearest(c,palette);
        if(palette[slot]!==c)changed++;
        return hex(slot);
      }).join('');
      if(!owned.has(id))cell.bank=bank;
    }
    if(changed)p.dotRemappedPixels=changed;
  }
  line[DOT_SLOT]=DOT_BLUE;
}
// Recover only cells that still match the old COUN import, including its palette.
function recoverCountachNeedles(p){
  if(!p.dotRemappedPixels || typeof sampleProject==='undefined' || !/countach|coun/i.test(p.name))return;
  const original=sampleProject.palettes[1],line=p.palettes[1];
  if(line[DOT_SLOT]!==DOT_BLUE || !original.every((c,i)=>i===DOT_SLOT||c===line[i]))return;
  const owned=new Set(p.sprites.flatMap(positions));
  const replacement=hex(nearest(original[DOT_SLOT],line));
  sampleProject.cells.forEach((source,id)=>{
    const cell=p.cells[id];
    if(owned.has(id)||source.bank!==1||cell.bank!==1||!source.code.includes('e')||
       cell.code!==source.code.replaceAll('e',replacement))return;
    const colors=[...source.code].map(ch=>ch==='0'?-1:original[parseInt(ch,16)]);
    const counts=new Map();
    for(const c of colors)if(c>=0)counts.set(c,(counts.get(c)||0)+1);
    const bank=bestBank(counts,p.palettes);
    if(bank===1)return;
    cell.bank=bank;
    cell.code=colors.map(c=>c<0?'0':hex(nearest(c,p.palettes[bank]))).join('');
  });
}
function writableSlot(bank,slot){
  return bank>0 && slot>0 && !(bank===1 && (slot===1||slot===DOT_SLOT));
}
function cockpitCramWrites(p){
  return [1,2,3].map(bank=>{
    const first=bank===1?2:1;
    return {startWord:bank*16+first,words:p.palettes[bank].slice(first).map(cram)};
  });
}
function fitLines(units){
  const groups=[[0,DOT_BLUE],[],[]]; // Opaque black occupies the first physical slot of L1.
  for(const {counts} of [...units].sort((a,b)=>b.counts.size-a.counts.size)){
    const ranked=[...counts.keys()].sort((a,b)=>counts.get(b)-counts.get(a));
    if(ranked.every(c=>sceneLine.slice(1).includes(c))) continue;
    let best=null, score=-Infinity;
    for(const group of groups){
      const missing=ranked.filter(c=>!group.includes(c));
      const room=15-group.length;
      const exact=missing.length<=room;
      const weight=ranked.filter(c=>group.includes(c)).reduce((n,c)=>n+counts.get(c),0);
      const gain=missing.slice(0,room).reduce((n,c)=>n+counts.get(c),0);
      const rating=(exact?1e8:0)+(weight+gain)*16-missing.length;
      if(rating>score){score=rating;best=group;}
    }
    for(const c of ranked) if(best.length<15 && !best.includes(c)) best.push(c);
  }
  const lines=[sceneLine.slice(),...groups.map(g=>[0,...g,...Array(15-g.length).fill(0)])];
  [lines[1][2],lines[1][DOT_SLOT]]=[lines[1][DOT_SLOT],lines[1][2]];
  return lines;
}
function bestBank(counts,lines){
  let best=0,error=Infinity;
  lines.forEach((line,bank)=>{
    let sum=0;
    for(const [c,n] of counts) sum+=distance(c,line[nearest(c,line)])*n;
    if(sum<error){error=sum;best=bank;}
  });
  return best;
}
function importPixels(name,width,height,rgba,indexed=null,fitPalette=fitLines) {
  if(width>256 || height>224 || width<1 || height<1) throw Error('Import artwork up to 256 × 224 pixels. Resize the variant in GIMP first.');
  let tiles=[], palettes=[];
  for(let cy=0;cy<ROWS;cy++) for(let cx=0;cx<COLS;cx++){
    const values=[], counts=new Map();
    for(let y=0;y<8;y++) for(let x=0;x<8;x++){
      const px=cx*8+x, py=cy*8+y, i=(py*width+px)*4;
      const c=px<width && py<height && rgba[i+3]>=128 ? md(...rgba.subarray(i,i+3)) : -1;
      values.push(c);
      if(c!==-1) counts.set(c,(counts.get(c)||0)+1);
    }
    tiles.push({values,counts});
  }
  // L2 can retain every opaque source index, including a nonblack slot 1.
  palettes=indexed?[sceneLine.slice(),[...indexed.palette],indexed.palette.slice(),indexed.palette.slice()]:fitPalette(tiles);
  palettes[1][1]=0;
  let approximated=0;
  const cells=tiles.map(({values,counts},id)=>{
    const bank=indexed?2:bestBank(counts,palettes);
    let code='';
    for(const [offset,c] of values.entries()){
      if(c===-1){code+='0';continue;}
      const x=id%COLS*8+offset%8, y=Math.floor(id/COLS)*8+Math.floor(offset/8);
      const slot=indexed?indexed.indices[y*width+x]:nearest(c,palettes[bank]);
      if(palettes[bank][slot]!==c) approximated++;
      code+=hex(slot);
    }
    return {code,bank,h:false,v:false};
  });
  const p={version:3,profile:STATIC_PROFILE,name,width,height,cells,palettes,sprites:[],view:{...STATIC_VIEW},buffers:2,reserved:16384,approximated};
  reserveDotBlue(p);return p;
}
function canonical(code,cache) {
  if(cache.has(code)) return cache.get(code);
  const variants=[code,flip(code,true,false),flip(code,false,true),flip(code,true,true)];
  const key=variants.slice().sort()[0], flags=variants.indexOf(key);
  const entry={key,h:!!(flags&1),v:!!(flags&2)};
  cache.set(code,entry);return entry;
}
function analyseTiles(p){
  const owners=Array(COLS*ROWS).fill(null), cache=new Map(), groups=new Map();
  p.sprites.forEach(s=>positions(s).forEach(i=>owners[i]=s));
  const patterns=[BLANK], ids=new Map([[BLANK,0]]);
  const map=p.cells.map((cell,i)=>{
    const form=canonical(cell.code,cache);
    if(cell.code!==BLANK){
      if(!groups.has(form.key)) groups.set(form.key,[]);
      groups.get(form.key).push(i);
    }
    if(owners[i] || cell.code===BLANK) return 0;
    if(!ids.has(form.key)){ids.set(form.key,patterns.length);patterns.push(form.key);}
    return ids.get(form.key) | ((form.h!==cell.h)<<11) | ((form.v!==cell.v)<<12) | (cell.bank<<13);
  });
  const planeCount=patterns.length, blocks=new Map();
  const sprites=p.sprites.map(s=>{
    const block=[];
    for(let x=0;x<s.w;x++) for(let y=0;y<s.h;y++){
      const cell=p.cells[(s.y+y)*COLS+s.x+x];
      block.push(flip(cell.code,cell.h,cell.v));
    }
    const key=block.join('');let base=blocks.get(key);
    if(base===undefined){base=patterns.length;blocks.set(key,base);patterns.push(...block);}
    // PMIN recipes predate the explicit foreground sprite flag.
    const priority=(s.priority ?? (p.starterId==='PMIN-steering'))?0x8000:0;
    return {...s,base,attribute:priority | base | (s.bank<<13) | (+s.flipX<<11) | (+s.flipY<<12)};
  });
  let peak=0,fetch=0;
  for(let y=0;y<ROWS;y++){
    const line=sprites.filter(s=>s.y<=y && y<s.y+s.h);
    peak=Math.max(peak,line.length); fetch=Math.max(fetch,line.reduce((a,s)=>a+s.w*8,0));
  }
  const repeats=[...groups.entries()].filter(([,a])=>a.length>1).sort((a,b)=>b[1].length-a[1].length);
  return {patterns,map,sprites,owners,planeCount,repeats,peak,fetch};
}
function setProfile(p,profile){
  if(profile!==STATIC_PROFILE&&profile!==PLANNING_PROFILE)throw Error('Unknown runtime profile.');
  if(profile===p.profile)return;
  if(profile===STATIC_PROFILE){
    if(p.profile!==STATIC_PROFILE)p.planningSettings={view:{...p.view},buffers:p.buffers,reserved:p.reserved};
    p.view={...STATIC_VIEW,...(p.staticBounds??{x:p.view.x,w:p.view.w})};p.buffers=2;
  }else{
    p.staticBounds={x:p.view.x,w:p.view.w};
    if(p.planningSettings){p.view={...p.planningSettings.view};p.buffers=p.planningSettings.buffers;p.reserved=p.planningSettings.reserved;}
  }
  p.profile=profile;
}
function stageRoofRow(project){
  const car=project.starterId?.split('-')[0];
  if(!['COUN','VETT','ANSX','AUDI','FGTO'].includes(car) || project.roofTop===16)return;
  const roof=project.cells.slice(COLS,2*COLS);
  if(roof.some(c=>c.code!==BLANK)){
    const next=project.cells.slice(2*COLS,3*COLS);
    // Swap the two rows to retain local tile and palette edits.
    project.cells.splice(COLS,2*COLS,...next,...roof);
    if(project.sharedTilemaps?.roof)
      project.sharedTilemaps.roof=project.sharedTilemaps.roof.map(i=>i>=COLS && i<2*COLS?i+COLS:i);
  }
  for(const view of [project.view,project.planningSettings?.view]){
    if(view && view.y<24 && view.y+view.h>24){
      view.h-=24-view.y;
      view.y=24;
    }
  }
  if(project.profile===STATIC_PROFILE)project.profile=PLANNING_PROFILE;
  project.roofTop=16;
}
function runtimeProject(p){
  const result={...p,cells:p.cells.map(c=>({...c})),sprites:p.sprites.map(s=>({...s}))}, errors=[];
  result.cells.forEach((c,i)=>{
    if(reservedCell(i)){c.code='1'.repeat(64);c.bank=1;c.h=c.v=false;return;}
    const x=i%COLS*8,y=Math.floor(i/COLS)*8,r=p.view;
    if(p.profile!==STATIC_PROFILE||(x>=r.x&&x<r.x+r.w&&y>=r.y&&y<r.y+r.h))return;
    if(c.code===BLANK){c.code='1'.repeat(64);c.bank=1;c.h=c.v=false;return;}
    if(!c.code.includes('0'))return;
    const black=p.palettes[c.bank].findIndex((v,j)=>j>0&&v===0);
    if(black<1){errors.push('Line '+c.bank+' needs an opaque black swatch for transparent cockpit pixels.');return;}
    c.code=c.code.replaceAll('0',hex(black));
  });
  return {project:result,errors:[...new Set(errors)]};
}
// Keep base indices (including contiguous assigned sprite blocks) stable.
function replayBudget(art, markerCount, basePatterns){
  const spriteIds=new Set(Object.values(art.sprites).flatMap(s=>s.tiles));
  const glyphIds=new Set(Object.values(art.font).filter(id=>!spriteIds.has(id)));
  const ids=new Map(basePatterns.map((code,i)=>[code,i])), cache=new Map();
  const additional=[], spritePatterns=new Set(), glyphPatterns=new Set();
  const tileWords=art.tiles.map((tile,i)=>{
    const form=canonical(tile.code,cache);
    if(!ids.has(form.key)){
      ids.set(form.key,basePatterns.length+additional.length);
      additional.push(form.key);
    }
    const id=ids.get(form.key);
    if(id>=basePatterns.length){
      if(spriteIds.has(i))spritePatterns.add(id);
      if(glyphIds.has(i))glyphPatterns.add(id);
    }
    return id | ((form.h!==tile.h)<<11) | ((form.v!==tile.v)<<12) | (tile.bank<<13);
  });
  for(const id of spritePatterns)glyphPatterns.delete(id);
  // The runtime keeps four pointer patterns, two corner patterns and the packed
  // ten-minute glyph outside the authored tile dictionary.
  const runtimeTiles=7, rows=[], fetch=[];
  const edge=art.seek, directionRects=Object.values(art.masks);
  const controls=[...Object.values(art.buttons),edge];
  for(let y=0;y<224;y++){
    const timeline=y>=edge[1]+1 && y<edge[1]+9 ? markerCount+1 : 0;
    const corners=Math.max(...controls.map(([,top,,bottom])=>
      2*Number(top<=y&&y<top+8)+2*Number(bottom-8<=y&&y<bottom)));
    const arrow=directionRects.some(a=>a.y<=y&&y<a.y+8)?1:0;
    // The 70-line live replay menu finishes with six 32px sprites at y=136.
    const rim=y>=136&&y<144?6:0;
    const toolbar=timeline+Math.max(corners,arrow);
    rows.push(1+toolbar+rim);
    fetch.push(16+toolbar*8+rim*32);
  }
  return {patterns:additional.length,additional,tileWords,spritePatterns:spritePatterns.size,glyphPatterns:glyphPatterns.size,
    otherPatterns:additional.length-spritePatterns.size-glyphPatterns.size,rows,fetch,markerCount,runtimeTiles,
    spriteCount:1+markerCount+1+4+6};
}
// First VETT workshop release, before the digit artwork was narrowed.
const originalVettDigits='78848400848478000404000404007804047880807878040478040478008484780404007880807804047800808078848478780404000404007884847884847878848478040400';
const originalVettTachTips='[[-21,7],[-21,6],[-20,6],[-20,5],[-20,4],[-20,3],[-20,2],[-20,2],[-20,1],[-20,0],[-20,0],[-20,0],[-19,-1],[-18,-2],[-17,-3],[-17,-3],[-16,-4],[-16,-4],[-16,-5],[-16,-5],[-16,-6],[-15,-7],[-14,-8],[-13,-9],[-12,-9],[-12,-10],[-12,-10],[-11,-11],[-10,-12],[-10,-12],[-9,-13],[-8,-13],[-8,-13],[-7,-14],[-7,-14],[-6,-15],[-5,-16],[-5,-16],[-4,-17],[-3,-18],[-2,-19],[-2,-19],[-1,-20],[0,-21],[0,-21],[0,-22],[2,-23]]';
// Needle tips are pixel offsets from the pivot in ascending sample order.
function validateInstruments(p){
  if(p.replay)return;
  if(p.instruments===undefined){
    const car=p.starterId?.split('-')[0] || p.steeringDot?.car;
    const preset=instrumentPresets[car] ?? (/\b(countach|coun)\b/i.test(p.name)?instrumentPresets.COUN:undefined);
    Object.assign(p,preset?structuredClone(preset):{instruments:[]});
  }
  const integer=(n,lo,hi)=>Number.isInteger(n)&&n>=lo&&n<=hi;
  const kinds=new Set();
  if(!Array.isArray(p.instruments))throw Error('Invalid instrument list.');
  for(const a of p.instruments){
    if(a?.display==='digital'){
      if(a.kind!=='speedometer'||kinds.has(a.kind)||!integer(a.bank,0,3)||!integer(a.ink,1,15)||
         !integer(a.x,0,248)||!integer(a.y,8,208)||!Array.isArray(a.offsets)||a.offsets.length!==3||
         a.offsets[0]!==0||!a.offsets.every((dx,i)=>integer(dx,0,248-a.x)&&(!i||dx>a.offsets[i-1]))||
         !Array.isArray(a.glyphs)||a.glyphs.length!==10||
         !a.glyphs.every(g=>Array.isArray(g)&&g.length===7&&g.every(row=>integer(row,0,255))))
        throw Error('Digital speedometer positions or glyphs are invalid.');
      if(p.starterId==='VETT-steering' && a.glyphs.flat().map(n=>n.toString(16).padStart(2,'0')).join('')===originalVettDigits){
        const bundled=instrumentPresets.VETT.instruments.find(item=>item.display==='digital');
        a.glyphs=structuredClone(bundled.glyphs);
      }
      kinds.add(a.kind);
      continue;
    }
    if(!a || !['speedometer','tachometer'].includes(a.kind)||kinds.has(a.kind)||
       !integer(a.x,0,255)||!integer(a.y,8,215)||!integer(a.bank,0,3)||!integer(a.ink,1,15)||
       !Number.isFinite(a.step)||a.step<=0||a.step>65535||!Array.isArray(a.tips)||
       a.tips.length<2||a.tips.length>256||!a.tips.every(t=>Array.isArray(t)&&t.length===2&&
         integer(t[0],-31,31)&&integer(t[1],-31,31)&&integer(a.x+t[0],0,255)&&integer(a.y+t[1],8,215)))
      throw Error('Invalid instrument calibration. Each needle must fit a 32 × 32 sprite.');
    if(p.starterId==='AUDI-steering' && p.starterRevision===1 && a.radius===17){
      a.tips=a.tips.map(([x,y])=>{
        const scale=15/Math.hypot(x,y);
        return [Math.round(x*scale),Math.round(y*scale)];
      });
      a.radius=15;
    }
    if(p.starterId==='VETT-steering' && a.kind==='tachometer' && JSON.stringify(a.tips)===originalVettTachTips){
      const {tips,radius}=instrumentPresets.VETT.instruments.find(item=>item.kind==='tachometer');
      if(tips.every(([dx,dy])=>integer(a.x+dx,0,255)&&integer(a.y+dy,8,215))){
        a.tips=structuredClone(tips);
        a.radius=radius;
      }
    }
    if(a.radius!==undefined && (!integer(a.radius,1,31)||
       a.tips.some(([dx,dy])=>Math.abs(Math.hypot(dx,dy)-a.radius)>Math.SQRT1_2)))
      throw Error('Needle tips must lie on the calibrated radius.');
    kinds.add(a.kind);
  }
  if(p.starterId==='AUDI-steering' && p.starterRevision===1)p.starterRevision=2;
  if(p.starterId==='VETT-steering' && p.instrumentMasks && p.instrumentMasks.centre===undefined)
    p.instrumentMasks.centre=structuredClone(instrumentPresets.VETT.instrumentMasks.centre);
  if(p.instrumentMasks && !['left','right',...(p.instrumentMasks.centre===undefined?[]:['centre'])].every(side=>Array.isArray(p.instrumentMasks[side])&&
      p.instrumentMasks[side].every(i=>integer(i,0,256*224-1))))throw Error('Invalid steering instrument mask.');
}
function instrumentPixels(project,a,index,pose){
  const pixels=[],mask=project.instrumentMasks?.[pose],wheel=project.wheels?.[pose];
  function plot(x,y){
    const tile=wheel?.[(y>>3)*32+(x>>3)];
    if(!(mask?mask.includes(y*256+x):tile&&atob(tile).charCodeAt(((y&7)*8+(x&7))*4+3)))
      pixels.push([x,y]);
  }
  if(a.display==='digital'){
    const digits=String(index).padStart(3,' ');
    for(let i=0;i<3;i++){
      if(digits[i]===' ')continue;
      a.glyphs[Number(digits[i])].forEach((row,y)=>{
        for(let x=0;x<8;x++)if(row&(128>>x))plot(a.x+a.offsets[i]+x,a.y+y);
      });
    }
    return pixels;
  }
  const [dx,dy]=a.tips[index],ex=a.x+dx,ey=a.y+dy;
  let x=a.x,y=a.y,error=Math.abs(dx)-Math.abs(dy);
  for(;;){
    plot(x,y);
    if(x===ex&&y===ey)return pixels;
    const twice=2*error;
    if(twice>=-Math.abs(dy)){error-=Math.abs(dy);x+=Math.sign(dx);}
    if(twice<= Math.abs(dx)){error+=Math.abs(dx);y+=Math.sign(dy);}
  }
}
function instrumentRecipe(p){
  if(!p.instruments?.length)return {};
  const masks={};
  if(p.instrumentMasks?.centre)masks.centre=p.instrumentMasks.centre.slice();
  for(const pose of ['left','right']){
    if(p.instrumentMasks?.[pose])masks[pose]=p.instrumentMasks[pose].slice();
    else{
      const blocked=[];
      for(const [id,encoded] of Object.entries(p.wheels?.[pose]??{})){
        const bytes=atob(encoded),origin=(id>>5)*2048+(id%32)*8;
        for(let i=0;i<64;i++)if(bytes.charCodeAt(i*4+3))blocked.push(origin+(i>>3)*256+i%8);
      }
      masks[pose]=blocked;
    }
  }
  return {instruments:structuredClone(p.instruments),instrumentMasks:masks};
}
function instrumentBudget(project){
  const rows=new Uint16Array(224),fetch=new Uint16Array(224);
  let tiles=0,sprites=0;
  for(const a of project.instruments??[]){
    if(a.display==='digital'){
      tiles+=3;sprites+=3;
      for(let y=a.y;y<a.y+8;y++){rows[y]+=3;fetch[y]+=24;}
      continue;
    }
    sprites++;
    const widths=new Uint8Array(224);
    let largest=0;
    // Measure each pose after wheel clipping; sprite bounds can shift.
    for(const pose of ['centre','left','right']){
      for(let i=0;i<a.tips.length;i++){
        const pixels=instrumentPixels(project,a,i,pose);
        if(!pixels.length)continue;
        const xs=pixels.map(v=>v[0]),ys=pixels.map(v=>v[1]),top=Math.min(...ys);
        const w=1+((Math.max(...xs)-Math.min(...xs))>>3),h=1+((Math.max(...ys)-top)>>3);
        largest=Math.max(largest,w*h);
        for(let y=top;y<top+8*h&&y<224;y++)widths[y]=Math.max(widths[y],8*w);
      }
    }
    tiles+=largest;
    widths.forEach((w,y)=>{if(w){rows[y]++;fetch[y]+=w;}});
  }
  return {tiles,rows,fetch,sprites};
}

function analyse(p,markerCount=2){
  const source=analyseTiles(p), effective=runtimeProject(p), result=analyseTiles(effective.project);
  const fixed=p.profile===STATIC_PROFILE, r=p.view;
  const world=fixed?1024:r.w*r.h/64*p.buffers, reserved=fixed?24576:p.reserved;
  const dotBytes=p.replay?0:32, knobBytes=(p.gearKnob?.patterns.length??0)*32, satCapacity=64*8;
  const knob=knobSize(p.gearKnob);
  const timer=p.replay?null:raceTimerPosition(p);
  const replay=p.replay?replayBudget(p.replay,markerCount,result.patterns):null;
  const instruments=instrumentBudget(p);
  const spriteCount=instruments.sprites+(replay?.spriteCount??0)+result.sprites.length+Number(!p.replay)+Number(!!p.gearKnob)+Number(!!timer);
  // The existing reservation includes the SAT. Even a zero planning reserve needs one.
  const reservedBytes=fixed?reserved:Math.max(reserved,satCapacity);
  const bytes=(instruments.tiles+result.patterns.length+(replay?.patterns??0)+(replay?.runtimeTiles??0)+world)*32+reservedBytes+(fixed?0:dotBytes+knobBytes);
  const warnings=[...effective.errors];
  if(r.y<8||r.y+r.h>216)warnings.push('The world window must stay inside screen rows 8–215.');
  if(p.sprites.some(s=>s.y<1||s.y+s.h>27))warnings.push('Sprites must stay clear of the top and bottom 8-pixel black margins.');
  const dotLines=new Set();
  for(let step=0;step<=30;step++){const top=dotPoint(p,step).y;for(let j=0;j<8;j++)dotLines.add(top+j);}
  for(let y=0;y<224;y++){
    const active=result.sprites.filter(s=>s.y*8<=y && y<(s.y+s.h)*8);
    const dotOn=!p.replay&&dotLines.has(y),knobOn=p.gearKnob&&Object.values(p.gearKnob.positions).some(v=>v.y<=y&&y<v.y+knob.h*8);
    const timerOn=timer && y>=timer.y && y<timer.y+8;
    result.peak=Math.max(result.peak,active.length+instruments.rows[y]+(replay?.rows[y]??0)+Number(dotOn)+Number(!!knobOn)+Number(timerOn));
    result.fetch=Math.max(result.fetch,active.reduce((n,s)=>n+s.w*8,0)+instruments.fetch[y]+(replay?.fetch[y]??0)+(dotOn?8:0)+(knobOn?knob.w*8:0)+(timerOn?32:0));
  }
  if(spriteCount>64||result.peak>16||result.fetch>256)warnings.push('H32 sprite capacity exceeded.');
  let overlaps=0;
  if(fixed){
    if(KNOB_ADDRESS+knobBytes>65536)warnings.push('Gear knob exceeds the fixed sprite pattern area.');
    if(!runtimeView(r)||p.buffers!==2)warnings.push('The static runtime layout requires tile-aligned horizontal bounds, a qualified vertical band and two render buffers.');
    if(p.sprites.length)warnings.push('The tested static layout has no sprites. Use Custom planning for sprite layouts.');
    p.cells.forEach((c,i)=>{
      const x=i%COLS*8,y=Math.floor(i/COLS)*8;
      if(x>=r.x&&x<r.x+r.w&&y>=r.y&&y<r.y+r.h&&c.code!==BLANK)overlaps++;
    });
    if(overlaps)warnings.push(overlaps+' world-window tiles contain cockpit pixels. Keep this rectangle transparent for the static loader.');
    if(result.patterns.length+instruments.tiles+(replay?.patterns??0)>256)warnings.push('Cockpit patterns exceed the tested 256-tile / 8 KiB pool.');
    result.map=result.map.map((v,i)=>{
      const x=i%COLS*8,y=Math.floor(i/COLS)*8;
      return x>=r.x&&x<r.x+r.w&&y>=r.y&&y<r.y+r.h?0:v|0x8000;
    });
  }else if(bytes>65536)warnings.push('VRAM allocation exceeds 64 KiB.');
  result.map=result.map.map((v,i)=>reservedCell(i)?v|0x8000:v);
  const repeats=source.repeats.map(([k,a])=>[k,a.filter(i=>!reservedCell(i))]).filter(([,a])=>a.length>1);
  return {...result,owners:source.owners,repeats,world,reserved,bytes,warnings:[...new Set(warnings)],overlaps,
          instrumentTiles:instruments.tiles,dotBytes,knobBytes,satCapacity,spriteCount,reservedBytes,replay,
          runtimeProject:effective.project,sourcePatternCount:source.patterns.length,
          cockpitBytes:result.patterns.length*32,poolRemaining:8192-(result.patterns.length+instruments.tiles)*32,
          notes:fixed?[]:['Planning estimate only: this layout has no assigned runtime VRAM allocation.']};
}
function gearboxOff(p){
  if(!p.gearUnderlay)return p;
  return {...p,gearKnob:undefined,cells:p.cells.map((cell,id)=>p.gearUnderlay[id]??cell)};
}
function exportVDP(p){
  p=gearboxOff(p);
  const s=analyse(p);if(s.warnings.length)throw Error(s.warnings.join(' '));
  const fixed=p.profile===STATIC_PROFILE;
  const data={format:'stunts-cockpit-vdp-v3',runtimeProfile:p.profile,runtimeReady:fixed,name:p.name,screen:[256,224],
    reservedBlackRows:[[0,7],[216,223]],renderArea:{...p.view},renderBuffers:p.buffers,reservedBytes:s.reserved,
    patternBytes:32,localPatternIndices:true,patterns4bppHex:s.patterns,planeWidth:COLS,planeHeight:ROWS,planeWords:s.map,
    cramWrites:cockpitCramWrites(p),spriteWords:s.sprites.map((sp,i)=>[sp.y*8+128,((sp.w-1)<<10)|((sp.h-1)<<8)|(i+1<s.sprites.length?i+1:0),sp.attribute,sp.x*8+128]),
    timing:{activeLines:224,h40:'physical-vblank-only',restoreH32BeforeActive:true},notes:s.notes};
  Object.assign(data,instrumentRecipe(p));
  if(p.replay){
    const {tiles,...controls}=p.replay;
    data.patterns4bppHex=[...s.patterns,...s.replay.additional];
    data.replay={...controls,format:'stunts-replay-shared-patterns-v1',mapOrigin:[0,168],
      columns:32,tickRate:20,tileWords:s.replay.tileWords};
  }else{
    data.raceTimer={...raceTimerPosition(p)};
    data.steeringDot={pattern:steeringAsset.pattern,bank:1,slot:DOT_SLOT,colourWord:cram(DOT_BLUE),
      config:steeringConfig(p),positions:Array.from({length:61},(_,i)=>dotPoint(p,i-30))};
    data.spriteWords.unshift(dotWords(p,0,s.sprites.length?1:0));
    for(let i=1;i<data.spriteWords.length-1;i++)data.spriteWords[i][1]=(data.spriteWords[i][1]&0xff00)|(i+1);
    if(!fixed){
      data.spriteWords[0][2]=0xa000|data.patterns4bppHex.length;
      data.patterns4bppHex=[...data.patterns4bppHex,steeringAsset.pattern];
    }else{
      data.steeringDot.patternAddress=DOT_ADDRESS;data.steeringDot.satAddress=SAT_ADDRESS;
      data.vramSpriteWrites=[{startByte:DOT_ADDRESS,words:steeringAsset.pattern.match(/.{4}/g).map(w=>parseInt(w,16))},
        {startByte:SAT_ADDRESS,words:data.spriteWords.flat()}];
    }
  }
  if(p.gearKnob){
    data.gearKnob={...structuredClone(p.gearKnob),patternAddress:fixed?KNOB_ADDRESS:undefined,satAddress:fixed?SAT_ADDRESS+8:undefined};
    const words=knobWords(p);
    if(!fixed){words[2]=0x8000|(p.gearKnob.bank<<13)|data.patterns4bppHex.length;data.patterns4bppHex.push(...p.gearKnob.patterns);}
    data.spriteWords.splice(1,0,words);
    data.spriteWords.forEach((w,i)=>w[1]=(w[1]&0xff00)|(i+1<data.spriteWords.length?i+1:0));
    if(fixed){
      data.vramSpriteWrites[1].words=data.spriteWords.flat();
      data.vramSpriteWrites.push({startByte:KNOB_ADDRESS,words:p.gearKnob.patterns.join('').match(/.{4}/g).map(w=>parseInt(w,16))});
    }
  }
  if(fixed){
    const physical=i=>i<128?512+i:1152+i-128;
    const first=p.view.y/8, rows=p.view.h/8, logical=first===3?1:2;
    data.framebuffer={internalRaster:[256,160],crop:[p.view.x,logical*8,p.view.w,p.view.h],projectionCenter:[128,80],
      aspect:{mode:'native-pixel-crop',scaleX:1,scaleY:1,focal:168},
      tileSelection:{firstColumn:p.view.x/8,columns:p.view.w/8,pairStrideTiles:64,tiles:p.view.w*rows/8,maximumPackedBytes:p.view.w*rows*4},
      banks:[{startByte:0,capacityBytes:16384},{startByte:0x5000,capacityBytes:16384}],
      nameUpload:{destinationByte:0xc000+first*128,bytes:rows*128,dramSources:[0x30a000+logical*128,0x30aa00+logical*128],firstLogicalRow:logical,rows}};
    data.background={logicalScrollTableTop:0,logicalLines:160,detailedScreenTop:(first-logical)*8,fallbackVerticalScroll:32};
    data.allocation={cockpitCapacityPatterns:256,cockpitCapacityBytes:8192,otherReservedBytes:24576,
      patternPools:STATIC_POOLS.map(pool=>({...pool})),planeBaseByte:0xc000,planeStrideWords:64};
    data.vramPatternWrites=STATIC_POOLS.map((pool,n)=>({startByte:pool.startByte,patterns4bppHex:data.patterns4bppHex.slice(n*128,(n+1)*128)})).filter(w=>w.patterns4bppHex.length);
    data.vramPlaneWrites=[];
    for(let y=0;y<28;y++)for(let half=0;half<2;half++){
      const segments=y<first||y>=first+rows?[[0,32]]:[[0,p.view.x/8],[(p.view.x+p.view.w)/8,32]];
      for(const [begin,end] of segments)if(end>begin){
        const words=s.map.slice(y*32+begin,y*32+end).map(v=>(v&0xf800)|physical(v&2047));
        data.vramPlaneWrites.push({startByte:0xc000+y*128+half*64+begin*2,words});
      }
    }
  }
  return data;
}
function migrateLegacy(p){
  const original=p.palettes;
  if(original[0].every((c,i)=>c===sceneLine[i]) && original[1][1]===0){p.version=2;return p;}
  const owned=new Set();
  const units=[];
  function unit(ids,bank,sprite){
    const counts=new Map();
    for(const id of ids) for(const ch of p.cells[id].code){
      if(ch==='0') continue;
      const c=original[bank][parseInt(ch,16)];
      counts.set(c,(counts.get(c)||0)+1);
    }
    units.push({ids,bank,sprite,counts});
  }
  for(const s of p.sprites){
    const ids=positions(s);ids.forEach(i=>owned.add(i));unit(ids,s.bank,s);
  }
  p.cells.forEach((c,i)=>{if(!owned.has(i))unit([i],c.bank,null);});
  // Reassign complete lines first, keeping the artist's indices and alternate
  // swatches wherever a permutation satisfies both hardware reservations.
  const used=new Set(units.filter(u=>u.counts.size).map(u=>u.bank));
  const order=[0,1,2,3].sort((a,b)=>Number(used.has(b))-Number(used.has(a)));
  const mapping=new Map(), free=new Set([1,2,3]);
  const lines=original.map(a=>a.slice());lines[0]=sceneLine.slice();lines[1][1]=0;
  for(const old of order){
    const palette=original[old];
    if(palette.every((c,i)=>c===sceneLine[i])){mapping.set(old,0);continue;}
    const shared=[...mapping.values()].find(n=>palette.every((c,i)=>lines[n][i]===c));
    if(shared!==undefined){mapping.set(old,shared);continue;}
    const compatible=n=>free.has(n) && (n!==1||palette[1]===0);
    const dest=[old,1,2,3].find(compatible);
    if(dest!==undefined){mapping.set(old,dest);free.delete(dest);lines[dest]=palette.slice();}
  }
  const keep=[...used].every(bank=>mapping.has(bank));
  p.palettes=keep?lines:fitLines(units);
  let changed=0;
  for(const u of units){
    const bank=keep?(mapping.get(u.bank)??0):bestBank(u.counts,p.palettes);
    if(u.sprite)u.sprite.bank=bank;
    for(const id of u.ids){
      const cell=p.cells[id];cell.bank=bank;
      if(keep)continue;
      cell.code=Array.from(cell.code,ch=>{
        if(ch==='0')return ch;
        const c=original[u.bank][parseInt(ch,16)],slot=nearest(c,p.palettes[bank]);
        if(c!==p.palettes[bank][slot])changed++;
        return hex(slot);
      }).join('');
    }
  }
  p.migrationChangedPixels=changed;p.version=2;
  return p;
}
function validate(p){
  const int=(n,lo,hi)=>Number.isInteger(n)&&n>=lo&&n<=hi;
  const flags=o=>typeof o.h==='boolean'&&typeof o.v==='boolean';
  const bank=n=>int(n,0,3);
  const check=value=>{if(!value) throw Error('Invalid cockpit project.');};
  check([1,2,3].includes(p?.version) && typeof p.name==='string' && p.name.trim() && int(p.width,1,256)&&int(p.height,1,224));
  check(Array.isArray(p.cells)&&p.cells.length===896&&p.cells.every(c=>c&&/^[0-9a-f]{64}$/.test(c.code)&&flags(c)&&bank(c.bank)));
  check(Array.isArray(p.palettes)&&p.palettes.length===4&&p.palettes.every(a=>Array.isArray(a)&&a.length===16&&a.every(c=>int(c,0,511))));
  const r=p.view;
  check(r&&int(r.x,0,248)&&int(r.y,0,216)&&int(r.w,8,256-r.x)&&int(r.h,8,224-r.y)&&[r.x,r.y,r.w,r.h].every(n=>n%8===0));
  check(int(p.buffers,1,2)&&int(p.reserved,0,65536)&&Array.isArray(p.sprites));
  const occupied=new Set();
  for(const s of p.sprites){
    check(s&&int(s.w,1,4)&&int(s.h,1,4)&&int(s.x,0,COLS-s.w)&&int(s.y,0,ROWS-s.h)&&bank(s.bank)&&typeof s.flipX==='boolean'&&typeof s.flipY==='boolean');
    check(s.priority===undefined || typeof s.priority==='boolean');
    for(const i of positions(s)){check(!occupied.has(i));occupied.add(i);}
  }
  if(p.version===1)migrateLegacy(p);
  check(p.palettes[0].every((c,i)=>c===sceneLine[i]) && p.palettes[1][1]===0);
  if(p.version<3){p.profile=runtimeView(p.view)&&p.buffers===2&&!p.sprites.length?STATIC_PROFILE:PLANNING_PROFILE;p.version=3;}
  check([STATIC_PROFILE,PLANNING_PROFILE].includes(p.profile));
  if(p.staticBounds){const {x,w}=p.staticBounds;check(int(x,0,248)&&int(w,8,256-x)&&!(x%8)&&!(w%8));p.staticBounds={x,w};}
  if(p.planningSettings){const q=p.planningSettings;check(q.view&&['x','y','w','h'].every(k=>int(q.view[k],0,256))&&q.view.w>0&&q.view.h>0&&q.view.x+q.view.w<=256&&q.view.y+q.view.h<=224&&Object.values(q.view).every(n=>n%8===0)&&int(q.buffers,1,2)&&int(q.reserved,0,65536));}
  if(p.replay){
    const a=p.replay;
    check(Array.isArray(a.tiles)&&a.tiles.length>0&&a.tiles.length<=2048);
    const tile=id=>int(id,0,a.tiles.length-1);
    const delta=entries=>Array.isArray(entries)&&entries.every(pair=>Array.isArray(pair)&&pair.length===2&&int(pair[0],0,191)&&tile(pair[1]));
    check(a.tiles.every(t=>t&&/^[0-9a-f]{64}$/.test(t.code)&&bank(t.bank)&&!t.h&&!t.v));
    for(const mode of ['car','heli','tv','custom']){
      const map=a.maps?.[mode];check(map&&delta(map.base)&&map.pressed&&Object.values(map.pressed).every(delta));
    }
    const rect=r=>Array.isArray(r)&&r.length===4&&int(r[0],0,255)&&int(r[1],0,223)&&int(r[2],r[0]+1,256)&&int(r[3],r[1]+1,224);
    check(rect(a.seek)&&a.buttons&&Object.values(a.buttons).every(rect));
    check(Array.isArray(a.timers)&&a.timers.length===2&&a.timers.every(t=>int(t.x,0,248)&&int(t.y,0,216)&&int(t.capacity,1,(256-t.x)/8)));
    check(a.font&&[...'0123456789:. '].every(ch=>tile(a.font[ch])));
    for(const key of ['marker','cursor','up','right','down','left']){
      const s=a.sprites?.[key];check(s&&rect([s.x,s.y,s.x+s.w,s.y+s.h])&&Array.isArray(s.tiles)&&s.tiles.length===Math.ceil(s.w/8)*Math.ceil(s.h/8)&&s.tiles.every(tile));
      if(key==='marker'||key==='cursor')continue;
      const m=a.masks?.[key];check(m&&rect([m.x,m.y,m.x+m.w,m.y+m.h])&&typeof m.bits==='string'&&m.bits.length===m.w*m.h&&/^[01]+$/.test(m.bits));
    }
  }
  if(p.wheels){
    for(const side of ['left','right']){
      const layer=p.wheels[side];
      check(layer && typeof layer==='object' && !Array.isArray(layer));
      for(const [k,v] of Object.entries(layer))check(String(+k)===k && int(+k,0,895) && typeof v==='string' && /^[A-Za-z0-9+/]{342}==$/.test(v));
    }
  }
  if(p.raceTimer!==undefined)check(p.raceTimer && int(p.raceTimer.x,0,224) && int(p.raceTimer.y,8,208));
  if(p.steeringDot){const d=p.steeringDot;check(Object.hasOwn(steeringAsset.tracks,d.car)&&int(d.x,0,248)&&int(d.y,8,208));}
  if(p.steeringDot?.pointOffsets){
    for(const [k,v] of Object.entries(p.steeringDot.pointOffsets))
      check(String(+k)===k && +k!==0 && int(+k,-30,30) && Array.isArray(v) && v.length===2 && int(v[0],-248,248) && int(v[1],-200,200));
  }
  if(p.steeringDot?.offsets){
    for(const [k,v] of Object.entries(p.steeringDot.offsets))
      check(String(+k)===k&&int(+k,1,30)&&Array.isArray(v)&&v.length===2&&int(v[0],-248,248)&&int(v[1],-200,200));
  }
  if(p.gearKnob){
    const k=p.gearKnob,{w,h}=knobSize(k);check(int(w,1,4)&&int(h,1,4)&&bank(k.bank)&&Array.isArray(k.patterns)&&k.patterns.length===w*h&&k.patterns.every(c=>/^[0-9a-f]{64}$/.test(c)));
    const gears=cockpitGears(p);
    check(k.positions&&gears.every(g=>k.positions[g]&&int(k.positions[g].x,0,256-8*w)&&int(k.positions[g].y,8,216-8*h)));
    k.positions=Object.fromEntries(gears.map(g=>[g,k.positions[g]]));
  }
  if(p.sharedTilemaps){
    const shared=p.sharedTilemaps;
    check(typeof shared.source==='string' && ['roof','gearbox'].every(k=>
      Array.isArray(shared[k]) && shared[k].every(i=>int(i,0,895))));
  }
  if(p.gearUnderlay){
    check(typeof p.gearUnderlay==='object'&&!Array.isArray(p.gearUnderlay));
    for(const [id,c] of Object.entries(p.gearUnderlay))
      check(String(+id)===id&&int(+id,0,895)&&c&&/^[0-9a-f]{64}$/.test(c.code)&&bank(c.bank)&&flags(c));
  }else if(p.gearKnob && /coun|countach/i.test(p.name) && typeof wheelSample!=='undefined' && wheelSample.gearUnderlay){
    // Older COUN saves flattened the gbox. Recover the covered dash from the approved starter.
    p.gearUnderlay=structuredClone(wheelSample.gearUnderlay);
    for(const cell of Object.values(p.gearUnderlay)){
      const source=wheelSample.underlayPalettes[cell.bank];
      const slots=Array.from(cell.code,ch=>parseInt(ch,16));
      if(slots.every(i=>i===0 || source[i]===p.palettes[cell.bank][i]))continue;
      const counts=new Map();
      for(const i of slots)if(i)counts.set(source[i],(counts.get(source[i])||0)+1);
      cell.bank=bestBank(counts,p.palettes);
      cell.code=slots.map(i=>i?hex(nearest(source[i],p.palettes[cell.bank])):'0').join('');
    }
  }
  validateInstruments(p);
  recoverCountachNeedles(p);
  reserveDotBlue(p);
  return p;
}
