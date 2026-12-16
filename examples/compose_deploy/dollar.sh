#!/usr/bin/env bash
# `$` у значенні змінної: що бачить програма. Лише bash.   bash examples/compose_deploy/dollar.sh
# Хеш bcrypt — три частини через `$`. Compose читає .env за тими самими правилами, що й bash нижче.
hash_unquoted() { X=$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq; echo "$X"; }
echo "без лапок:       [$(hash_unquoted)]"
X="$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq"
echo "подвійні лапки:  [$X]"
X='$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq'
echo "одинарні лапки:  [$X]  (${#X} символів)"
