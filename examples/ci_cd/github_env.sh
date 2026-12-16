#!/usr/bin/env bash
# Чому в GitHub Actions пишуть у $GITHUB_ENV, а не роблять export — модель двох кроків `run:`.
#   bash examples/ci_cd/github_env.sh
# Кожен `run:` — окремий процес bash. Раннер між кроками читає файл $GITHUB_ENV і додає рядки з нього
# в оточення наступних кроків. Тут це робить функція next_step.
set -euo pipefail

GITHUB_ENV="$(mktemp)"
export GITHUB_ENV
trap 'rm -f "$GITHUB_ENV"' EXIT

next_step() {                       # як раннер: новий bash, оточення + рядки з $GITHUB_ENV
    env $(cat "$GITHUB_ENV") bash -c "$1"
}

echo "--- спроба 1: export у кроці 1"
bash -c 'export ADMIN_PASSWORD=demo-only-1'
next_step 'echo "крок 2 бачить: ${ADMIN_PASSWORD:-<порожньо>}"'

echo "--- спроба 2: рядок у \$GITHUB_ENV"
bash -c 'echo "ADMIN_PASSWORD=demo-only-2" >> "$GITHUB_ENV"'
next_step 'echo "крок 2 бачить: ${ADMIN_PASSWORD:-<порожньо>}"'
