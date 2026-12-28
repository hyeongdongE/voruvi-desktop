'use strict';
const fs = require('node:fs/promises');
const path = require('node:path');
const {execFile} = require('node:child_process');
const limit = 1536 * 1024;

async function readInputs(paths) {
  if (!paths.length || paths.length > 8) throw Error('LIMIT');
  const files = [];
  let size = 0;
  for (const file of paths) {
    if (path.extname(file).toLowerCase() !== '.csv') throw Error('FORMAT');
    const before = await fs.lstat(file);
    if (!before.isFile() || before.isSymbolicLink()) throw Error('FORMAT');
    size += before.size;
    if (size > limit) throw Error('LIMIT');
    const handle = await fs.open(file, 'r');
    try {
      const unchanged = s => s.isFile() && s.size === before.size && s.ino === before.ino &&
        s.dev === before.dev && s.mtimeMs === before.mtimeMs;
      if (!unchanged(await handle.stat())) throw Error('CHANGED');
      const buf = Buffer.alloc(before.size + 1);
      const {bytesRead} = await handle.read(buf, 0, buf.length, 0);
      if (bytesRead !== before.size || !unchanged(await handle.stat())) throw Error('CHANGED');
      files.push({name: path.basename(file), bytes: buf.subarray(0, bytesRead)});
    } finally {
      await handle.close();
    }
  }
  return files;
}

function inspect(engine, files) {
  const payload = JSON.stringify(files.map(f => f.bytes.toString('base64')));
  return new Promise((resolve, reject) => {
    const child = execFile(path.join(engine, 'python', 'python.exe'),
      ['-I', '-B', '-m', 'automation_engine.preflight'], {
        cwd: engine, windowsHide: true, timeout: 15000, maxBuffer: 64 * 1024,
        env: {SystemRoot: process.env.SystemRoot, TEMP: process.env.TEMP, TMP: process.env.TMP}
      }, (err, stdout) => {
        if (err) return reject(Error('ENGINE'));
        try {
          const report = JSON.parse(stdout);
          if (!['BLOCKED','READY','REVIEW'].includes(report.state)) throw Error();
          resolve({...report, names: files.map(f => f.name)});
        } catch {
          reject(Error('ENGINE'));
        }
      });
    child.stdin.on('error', () => reject(Error('ENGINE')));
    child.stdin.end(payload);
  });
}
module.exports = {readInputs, inspect};
