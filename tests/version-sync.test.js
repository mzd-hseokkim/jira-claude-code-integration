const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.join(__dirname, '..');
const { missingChangelog } = require(path.join(root, '.github', 'scripts', 'check-changelog.js'));

test('V1: plugin.json version = CHANGELOG 최상단 버전 섹션', () => {
  const { version } = JSON.parse(fs.readFileSync(path.join(root, '.claude-plugin', 'plugin.json'), 'utf8'));
  const changelog = fs.readFileSync(path.join(root, 'CHANGELOG.md'), 'utf8');
  const top = changelog.match(/^## \[(\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?)\]/m);
  assert.ok(top, 'CHANGELOG.md에 버전 섹션이 없다');
  assert.equal(top[1], version);
});

test('V2: 배포 경로가 바뀌었는데 CHANGELOG가 없으면 그 파일들을 돌려준다', () => {
  assert.deepEqual(missingChangelog(['skills/jira-task-impl/SKILL.md', 'README.md']), ['skills/jira-task-impl/SKILL.md']);
  assert.deepEqual(missingChangelog(['hooks/hooks.json', '.claude-plugin/plugin.json']), ['hooks/hooks.json', '.claude-plugin/plugin.json']);
});

test('V3: CHANGELOG가 같이 바뀌었거나 배포 경로가 아니면 통과', () => {
  assert.deepEqual(missingChangelog(['scripts/jira-cli.py', 'CHANGELOG.md']), []);
  assert.deepEqual(missingChangelog(['tests/test_jira_cli.py', 'docs/jira-cli.md', 'package.json']), []);
  assert.deepEqual(missingChangelog(['hooks/scripts/guards.test.js', 'scripts/dashboard/__tests__/store.test.js']), []);
});
