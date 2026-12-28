#!/usr/bin/env bash
# Copies .env.example to .env and fills every empty password with a random one.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -e .env ]]; then
  echo ".env already exists, nothing changed."
  exit 0
fi
umask 077
while IFS= read -r line; do
  if [[ $line == *_PASSWORD= ]]; then
    line+=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  fi
  echo "$line"
done < .env.example > .env
echo "Created .env with random passwords."
