#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d);trap 'rm -rf "$tmp"' EXIT
step=0
for cc in g++ clang++; do
  for test in local-progress-test local-completion-test; do
    step=$((step+1));printf '[%s/6] %s %s\n' "$step" "$cc" "$test"
    "$cc" -std=c++17 -O2 -Wall -Wextra -Werror -pedantic -pthread "$test.cpp" -o "$tmp/test"
    "$tmp/test"
  done
done
for test in local-progress-test local-completion-test; do
  step=$((step+1));printf '[%s/6] Clang ASan/UBSan %s\n' "$step" "$test"
  clang++ -std=c++17 -O1 -g -Wall -Wextra -Werror -pthread -fsanitize=address,undefined -fno-sanitize-recover=all "$test.cpp" -o "$tmp/test"
  "$tmp/test"
done
