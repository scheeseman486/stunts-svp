// Share the cockpit pose compiler between the H32 and H40 build tools.
const {execFileSync} = require('node:child_process');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const data = JSON.parse(execFileSync('python3', [path.join(__dirname, '../cockpit_build_data.py')]));
for (const name of ['sceneWords', 'steeringAsset', 'instrumentPresets'])
  vm.runInThisContext('const ' + name + ' = ' + JSON.stringify(data[name]), {filename: 'cockpit build data'});
for (const name of ['model.js', 'wheel.js']) {
  const filename = path.join(__dirname, name);
  vm.runInThisContext(readFileSync(filename, 'utf8'), {filename});
}
