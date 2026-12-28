'use strict';
const {spawn} = require('node:child_process');
const path = require('node:path');
const pkg = require('../package.json');
const exe = path.resolve(__dirname, '../../build', 'Voruvi-Local-' + pkg.version, 'Voruvi Local.exe');
const child = spawn(exe, [], {stdio:'inherit'});
child.on('error', () => {console.error('Run npm run build:win first.');process.exitCode=1;});
child.on('exit', code => {process.exitCode=code ?? 1;});
