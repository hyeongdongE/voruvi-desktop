'use strict';
const fs = require('node:fs/promises');
const path = require('node:path');
const {execFile} = require('node:child_process');
const limit = 1536 * 1024;

async function readInputs(paths,extension='.csv') {
  if (!paths.length || paths.length > 8) throw Error('LIMIT');
  const files = [];
  let size = 0;
  for (const file of paths) {
    if (path.extname(file).toLowerCase() !== extension) throw Error('FORMAT');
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

function workspace(engine, db, op, body) {
  const payload = JSON.stringify({op,body});
  if (Buffer.byteLength(payload)>3*1024*1024) throw Error('LIMIT');
  return new Promise((resolve, reject) => {
    const child = execFile(path.join(engine, 'python', 'python.exe'),
      ['-I', '-B', '-m', 'automation_engine.workspace',db], {
        cwd: engine, windowsHide: true, timeout: 15000, maxBuffer: 512 * 1024,
        env: {SystemRoot: process.env.SystemRoot, TEMP: process.env.TEMP, TMP: process.env.TMP}
      }, (err, stdout) => {
        if (err) return reject(Error('ENGINE'));
        try {
          const report = JSON.parse(stdout);
          if (!report.ok) return reject(Error(report.code || 'ENGINE'));
          resolve(report.data);
        } catch {
          reject(Error('ENGINE'));
        }
      });
    child.stdin.on('error', () => reject(Error('ENGINE')));
    child.stdin.end(payload);
  });
}
module.exports = {readInputs, workspace};
