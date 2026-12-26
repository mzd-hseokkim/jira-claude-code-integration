'use strict'
// 플러그인 이름이 jira-integration에서 greenlight로 바뀌었다(v1.0.0). 옛 이름의 파일·환경 변수·홈 폴더는 계속 쓴다.
// 옛 파일이 있으면 옮기지 않고 그 파일을 읽고 쓴다 — 옛 버전과 같이 쓰거나 되돌려도 작업 기록이 갈라지지 않게.
// Python 쪽 같은 코드: greenlight_names.py
const fs = require('fs')
const os = require('os')
const path = require('path')

const CONTEXT = '.greenlight-context.json'
const OLD_CONTEXT = '.jira-context.json'
const CONTEXT_NAMES = [CONTEXT, OLD_CONTEXT]
const CREDENTIALS = '.greenlight-credentials.json' // API 키만 둔다 (v1.1.0)

// dir의 context 경로. 새 이름이 있으면 그것, 없고 옛 이름이 있으면 옛 이름, 둘 다 없으면 새 이름
function contextPath(dir) {
  const [now, old] = CONTEXT_NAMES.map((n) => path.join(dir, n))
  return !fs.existsSync(now) && fs.existsSync(old) ? old : now
}

// 기록·레지스트리·PID를 두는 폴더. 옛 폴더가 있으면 계속 쓴다
function homeDir() {
  const [now, old] = ['greenlight', 'jira-integration'].map((n) => path.join(os.homedir(), '.claude', n))
  return !fs.existsSync(now) && fs.existsSync(old) ? old : now
}

const env = (now, old) => process.env[now] ?? process.env[old]

module.exports = { CONTEXT, OLD_CONTEXT, CONTEXT_NAMES, CREDENTIALS, contextPath, homeDir, env }
