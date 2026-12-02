const fs=require('node:fs');
require('./cockpit-runtime/load.cjs');
const wheelSample=JSON.parse(fs.readFileSync(process.argv[3]));
const preShift=JSON.parse(fs.readFileSync('cockpits/layouts/COUN/revisions/pre-gearstick.cockpit.json'));
wheelSample.underlayPalettes=preShift.palettes;
wheelSample.gearUnderlay=Object.fromEntries(Object.keys(wheelSample.gearBackground).map(id=>[id,preShift.cells[id]]));
globalThis.wheelSample=wheelSample;
const original=validate(JSON.parse(fs.readFileSync(process.argv[2])));
if(process.argv[4]!=='legacy')stageRoofRow(original);
// Planning exports retain authored pixels; runtime accepts only the proven layout.
if(original.profile==='planning') {
  const v=original.view;
  if(!runtimeView(v) || original.sprites.length)throw Error('Unqualified planning layout');
  original.profile=STATIC_PROFILE;original.buffers=2;
}
const p=original.wheels?original:layerProject(original,JSON.parse(fs.readFileSync(process.argv[3])));
console.log(JSON.stringify({project:p,export:exportVDP(p),...wheelStates(p)}));
