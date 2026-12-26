#!/usr/bin/env bash
# pms-attach.sh의 옛 이름. 이 이름으로 부르던 곳을 위해 남긴다.
exec bash "$(cd "$(dirname "$0")" && pwd)/pms-attach.sh" "$@"
