'use strict';
const path = require('node:path');
const fs = require('node:fs');
const manifest = require('./package.json');

function configure(app, smoke) {
  // Never inherit a legacy --user-data-dir, a fixture state or a provider lease.
  const root = path.resolve(app.getPath('appData'), manifest.name + (smoke ? '-qa' : ''));
  const paths = { userData: root, sessionData: path.join(root, 'browser'),
    logs: path.join(root, 'logs'), crashDumps: path.join(root, 'crash') };
  for (const folder of Object.values(paths)) {
    if (!fs.existsSync(folder)) fs.mkdirSync(folder, {mode: 0o700});
    if (fs.lstatSync(folder).isSymbolicLink() || !fs.statSync(folder).isDirectory()) {
      throw Error('Refusing an invalid profile directory');
    }
  }
  app.setName(manifest.productName);
  for (const [name, folder] of Object.entries(paths)) app.setPath(name, folder);
  app.setAppUserModelId(manifest.build.appId + (smoke ? '.qa' : ''));
  return paths;
}
module.exports = {configure};
