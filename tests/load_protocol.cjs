// Web Crypto and its BufferSource constructors must belong to the same realm.
const fs = require('node:fs');
const vm = require('node:vm');

module.exports = function loadProtocol(context) {
  Object.assign(context, { ArrayBuffer, Uint8Array });
  for (const file of ['vendor/hpke.js', 'client-protocol.js']) {
    vm.runInContext(fs.readFileSync('app/static/' + file, 'utf8'), context);
  }
  return vm.runInContext('SidewordProtocol', context);
};
