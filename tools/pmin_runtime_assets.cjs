// Bake the six states with the same palette, steering and clipping rules as the workshop.
const fs=require('node:fs'),path=require('node:path');
require('./cockpit-runtime/load.cjs');
const root=path.resolve(__dirname,'..');
const car=process.argv[2]??'PMIN';
const p=validate(JSON.parse(fs.readFileSync(path.join(root,'cockpits/layouts',car,car+'.cockpit'))));
const sides=['centre','left','right'];
const poses=[false,true].flatMap(box=>sides.map(pose=>exportWheelPreview(p,pose,box)));
const source={poses,knob:p.gearKnob,wheels:p.wheels,palettes:p.palettes,sharedTilemaps:p.sharedTilemaps,sharedSprites:p.sharedSprites};
if(car!=='PMIN'){
  const speed=p.instruments.find(a=>a.kind==='speedometer');
  const tach=p.instruments.find(a=>a.kind==='tachometer');
  source.speed=speed;
  source.tach=tach;
  source.needles=sides.map(side=>tach.tips.map((_,i)=>instrumentPixels(p,tach,i,side)));
  if(speed && speed.display!=='digital')source.speedNeedles=sides.map(side=>speed.tips.map((_,i)=>instrumentPixels(p,speed,i,side)));
  else if(speed) source.digits=sides.map(side=>speed.offsets.map(offset=>{
    const slot={...speed,x:speed.x+offset,offsets:[0,0,0]};
    return speed.glyphs.map((_,i)=>instrumentPixels(p,slot,i,side).map(([x,y])=>[x-slot.x,y-slot.y]));
  }));
}
console.log(JSON.stringify(source));
