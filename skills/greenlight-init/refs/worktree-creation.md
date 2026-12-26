# Worktree Creation: Step 5 Detailed Procedure

선택된 각 태스크에 대해 아래 절차를 따른다.

## 디렉토리 준비

```bash
mkdir -p "$WORKTREE_BASE"
```

## 브랜치/Worktree 존재 여부 확인

```bash
# 1. 이미 브랜치가 있는지 확인
git branch --list "feature/<TASK-ID>"

# 2. 이미 worktree가 있는지 확인
git worktree list | grep "<TASK-ID>"
```

분기 처리:

- **브랜치와 worktree 모두 이미 존재**: "Already exists — skipped" 표시 후 다음 태스크로
- **브랜치만 존재 (worktree 없음)**: 기존 브랜치로 worktree 생성 (`-b` 플래그 없이)
  ```bash
  git worktree add "$WORKTREE_BASE/<TASK-ID>" "feature/<TASK-ID>"
  ```
- **둘 다 없음**: 새로 생성. 원격이 있으면 최신 `origin/<base>`에서 분기한다 (로컬 base에 쌓인 미리뷰 커밋을 끌고 가지 않게, 첫 태스크 전에 1회 fetch)
  ```bash
  git fetch origin <base-branch> 2>/dev/null && START_POINT="origin/<base-branch>" || START_POINT="<base-branch>"
  git worktree add -b "feature/<TASK-ID>" "$WORKTREE_BASE/<TASK-ID>" "$START_POINT"
  ```

## Worktree 로컬 파일 제외

Worktree 생성 직후 실행한다. worktree의 `.gitignore`는 고치지 않는다 — 커밋되지 않은 변경으로 남아 verify가 실패한다. 이 컴퓨터의 `info/exclude`(모든 worktree가 같이 쓴다)에 적는다.

```bash
EXCLUDE="$(git -C "$WORKTREE_BASE/<TASK-ID>" rev-parse --path-format=absolute --git-common-dir)/info/exclude"
mkdir -p "$(dirname "$EXCLUDE")"
for f in .greenlight-context.json .greenlight-epic.json TASK-README.md; do
  git -C "$WORKTREE_BASE/<TASK-ID>" check-ignore -q "$f" || printf '%s\n' "$f" >> "$EXCLUDE"
done
```

## Worktree 경로 규칙

- 반드시 원본 레포의 **상위 디렉토리**에 생성
- 절대로 원본 레포 안에 생성하지 않음
- 구조:
  ```
  workspace/
  ├── my-project/                    # 원본 레포 (main 브랜치)
  └── my-project_worktree/           # 원본 레포 밖
      ├── PROJ-101/                  # feature/PROJ-101 브랜치
      ├── PROJ-102/                  # feature/PROJ-102 브랜치
      └── ...
  ```
