#!/usr/bin/env bash
# append-review-log-wrapper.sh — greenlight-verify Step 4.7 wrapper
#
# Wraps scripts/append-review-log.py with:
#   - reviewerVersion 산출 (greenlight-verify/SKILL.md sha256 prefix 12자)
#   - SUBAGENT_RESULT_JSON 환경변수 → tmpfile (multi-line/quote 안전)
#   - cleanup
#
# Usage:
#   SUBAGENT_RESULT_JSON='<json>' bash scripts/append-review-log-wrapper.sh <TASK-ID> [<log-dir>]
#
# log-dir 기본값: 메인 레포의 docs/review-log (v0.70.0 — worktree에 쓰면 PR에 섞이고, PR끼리 _index.jsonl이 충돌한다.
#   하니스 관측용 로컬 데이터라 init이 .gitignore에 등록한다)
# 실패는 워크플로를 차단하지 않도록 caller가 set +e로 감싸 호출한다.

set +e

TASK_ID="${1:?TASK-ID required}"
MAIN_ROOT="$(cd "$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)/.." 2>/dev/null && (pwd -W 2>/dev/null || pwd))"
LOG_DIR="${2:-${MAIN_ROOT:-.}/docs/review-log}"

# 스크립트 경로: 자기 자신과 같은 디렉토리의 append-review-log.py
# Windows Git Bash에서는 pwd -W(C:/...)로 — /c/... 경로는 경로 변환이 꺼진 셸(MSYS_NO_PATHCONV)에서 Windows Python이 열지 못한다
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && (pwd -W 2>/dev/null || pwd))"

# reviewerVersion은 플러그인 쪽 verify SKILL.md 기준 (사용자 레포에는 이 파일이 없다)
REVIEW_SKILL="$SCRIPT_DIR/../skills/greenlight-verify/SKILL.md"
if [ -f "$REVIEW_SKILL" ]; then
    REVIEWER_VERSION=$( (sha256sum "$REVIEW_SKILL" 2>/dev/null || shasum -a 256 "$REVIEW_SKILL" 2>/dev/null) | cut -c1-12)
fi
[ -z "$REVIEWER_VERSION" ] && REVIEWER_VERSION="unknown" && echo "⚠️ review-log: reviewerVersion 산출 실패, 'unknown'으로 기록"
APPEND_PY="$SCRIPT_DIR/append-review-log.py"

TMPFILE=$(mktemp /tmp/review_subagent_XXXXXX.json)
printf '%s' "$SUBAGENT_RESULT_JSON" > "$TMPFILE"

# Windows Python에는 C:/... 경로로 넘긴다 (cygpath가 없는 POSIX에서는 그대로)
TMPFILE_ARG=$(cygpath -m "$TMPFILE" 2>/dev/null || echo "$TMPFILE")
python3 "$APPEND_PY" "$TASK_ID" "$REVIEWER_VERSION" "$TMPFILE_ARG" "$LOG_DIR"
APPEND_EXIT=$?
rm -f "$TMPFILE" 2>/dev/null
[ $APPEND_EXIT -ne 0 ] && echo "⚠️ review-log append failed: Python 종료코드 $APPEND_EXIT"

exit $APPEND_EXIT
