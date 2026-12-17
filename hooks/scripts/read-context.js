// context 파일을 읽는다. Windows는 파일을 교체하는 순간의 읽기를 거부하므로 잠깐 기다렸다 다시 읽는다.
// 이걸 "context 없음"으로 보면 guard가 막아야 할 명령을 통과시킨다.
const fs = require('fs');

const BUSY = new Set(['EPERM', 'EACCES', 'EBUSY']);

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

module.exports = { readContext };
