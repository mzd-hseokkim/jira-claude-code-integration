// context 파일을 읽는다. Windows는 파일을 교체하는 순간의 읽기를 거부하므로 잠깐 기다렸다 다시 읽는다.
// 이걸 "context 없음"으로 보면 guard가 막아야 할 명령을 통과시킨다.
const fs = require('fs');
const os = require('os');
const path = require('path');
const { contextPath } = require('../../scripts/names');

const BUSY = new Set(['EPERM', 'EACCES', 'EBUSY']);
const MAX_UPWARD_LEVELS = 6;

function readContext(file) {
  for (let left = 10; ; left--) {
    try {
      return JSON.parse(fs.readFileSync(file, 'utf8'));
    } catch (e) {
      if (!left || !BUSY.has(e.code)) throw e;
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 20);
    }
  }
}

// cwd에서 위로 올라가며 처음 만나는 context → {dir, ctx}. 파일은 있는데 읽지 못하면 {dir, broken: true}.
// 저장소(.git) 밖의 깨진 파일은 이 작업과 무관하므로 건너뛴다.
function findContext(cwd) {
  let dir = cwd;
  let outside = false;
  for (let i = 0; i <= MAX_UPWARD_LEVELS; i++) {
    try {
      const ctx = readContext(contextPath(dir));
      if (ctx && typeof ctx === 'object' && !Array.isArray(ctx)) return { dir, ctx };
      if (!outside) return { dir, broken: true };
    } catch (e) {
      if (!outside && e.code !== 'ENOENT' && e.code !== 'ENOTDIR') return { dir, broken: true };
    }
    if (fs.existsSync(path.join(dir, '.git'))) outside = true;
    const parent = path.dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }
  return null;
}

// Git Bash가 쓰는 경로(/c/…, /tmp/…)를 Windows 경로로 바꾼다
function nativePath(p) {
  if (process.platform !== 'win32') return p;
  if (/^\/tmp(\/|$)/.test(p)) return os.tmpdir() + p.slice(4);
  return p.replace(/^\/([a-zA-Z])(?=\/|$)/, '$1:');
}

module.exports = { readContext, findContext, nativePath };
