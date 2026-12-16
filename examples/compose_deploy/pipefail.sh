#!/usr/bin/env bash
# Чому backup.sh починається з `set -euo pipefail`. Лише bash.   bash examples/compose_deploy/pipefail.sh
# «pg_dump» тут — команда, що падає (як pg_dump, коли база не працює): нічого не друкує, код 1.
cd "$(mktemp -d)"
fake_pg_dump() { echo "pg_dump: connection refused" >&2; return 1; }

fake_pg_dump | gzip > without.sql.gz
echo "без pipefail:  код конвеєра $?, файл $(stat -c %s without.sql.gz) байт — «успішний» порожній бекап"

set -o pipefail
fake_pg_dump | gzip > with.sql.gz
echo "з pipefail:    код конвеєра $?"
