#!/usr/bin/env node

/**
 * CI: 배포되는 경로가 바뀌었으면 CHANGELOG.md도 같이 바뀌었는지 본다.
 *
 * 버전을 올린 변경은 그 버전 섹션을, 올리지 않은 변경은 [Unreleased]를 고치므로
 * 어느 쪽이든 CHANGELOG.md가 변경 목록에 들어 있어야 한다. plugin.json과 CHANGELOG
 * 버전의 일치는 tests/version-sync.test.js가 따로 본다.
 *
 * 사용: node .github/scripts/check-changelog.js <base-ref> <head-ref>
 */

const { execFileSync } = require('node:child_process');

const SHIPPED = /^(skills|commands|agents|hooks|scripts|templates|\.claude-plugin)\//;
const TEST_FILE = /(\.test\.(js|sh)$|\/__tests__\/)/;

function missingChangelog(files) {
  const shipped = files.filter((f) => SHIPPED.test(f) && !TEST_FILE.test(f));
  return shipped.length > 0 && !files.includes('CHANGELOG.md') ? shipped : [];
}

function main() {
  const [base, head] = process.argv.slice(2);
  if (!base || /^0+$/.test(base)) {
    console.log('비교할 base가 없어 건너뜀');
    return;
  }
  const files = execFileSync('git', ['diff', '--name-only', `${base}..${head}`], { encoding: 'utf8' })
    .split('\n').filter(Boolean);
  const shipped = missingChangelog(files);
  if (shipped.length === 0) return;
  console.error('배포되는 파일이 바뀌었는데 CHANGELOG.md가 그대로다.');
  console.error('버전을 올렸으면 그 버전 섹션을, 아니면 [Unreleased]를 채운다.\n');
  for (const f of shipped) console.error(`  ${f}`);
  process.exit(1);
}

if (require.main === module) main();

module.exports = { missingChangelog };
