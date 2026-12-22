#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ramazan Polat
# Run this repository's arena: gentar/run.sh <scenario>, or --help.
#
# This is only the starter. gentar's code is not in this repository: this
# file reads which gentar is wanted from gentar/engine.toml, fetches it once
# into gentar/.engine/<commit> and hands over to its kit/run.sh. It is a kit
# file: --check fails when it is edited, and --update replaces it.
#
#   GENTAR_REF           another gentar for this run (a tag, branch, commit)
#   GENTAR_REPO_URL      where to fetch gentar from (a fork, a local path)
#   GENTAR_CLONE_SSH_KEY a read-only deploy key, for a private gentar
set -euo pipefail

# Secrets routed by name arrive in GENTAR_ROUTE_<n>. Nothing started here may
# inherit them (git runs programs its configuration names), so they leave the
# environment first and come back only for the hand-over, whose first act is
# to take them out again.
held=()
for n in ${!GENTAR_ROUTE_*}; do held+=("$n=${!n}"); unset "$n"; done

HERE=$(cd "$(dirname "$0")" && pwd)
refuse() { echo "gentar: $*" >&2; exit 2; }

pin() {                       # a key of engine.toml -> its value
  sed -nE "s/^$1[[:space:]]*=[[:space:]]*\"([^\"]*)\"[[:space:]]*(#.*)?\$/\\1/p" "$HERE/engine.toml" | sed -n 1p
}
[ -f "$HERE/engine.toml" ] || refuse "gentar/engine.toml is missing: it names the gentar to run"
pinned=$(pin ref); commit=$(pin commit)
ref=${GENTAR_REF:-$pinned}
case "$ref" in
  '') refuse "gentar/engine.toml names no ref" ;;
  -*|*[!A-Za-z0-9._/-]*) refuse "bad ref: $ref" ;;
esac
case "$commit" in *[!0-9a-f]*) refuse "gentar/engine.toml: commit is not a commit id" ;; esac
[ "$ref" = "$pinned" ] || commit=""      # another gentar was asked for

if [ -n "${GENTAR_REPO_URL:-}" ]; then url=$GENTAR_REPO_URL
elif [ -n "${GENTAR_CLONE_SSH_KEY:-}" ]; then url=git@github.com:agent-realm/gentar.git
else url=https://github.com/agent-realm/gentar; fi
if [ -n "${GENTAR_CLONE_SSH_KEY:-}" ]; then
  export GIT_SSH_COMMAND="ssh -i $GENTAR_CLONE_SSH_KEY -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
fi

cache=$HERE/.engine
if [ -z "$commit" ] || [ ! -f "$cache/$commit/kit/run.sh" ]; then
  mkdir -p "$cache"
  echo '*' > "$cache/.gitignore"         # never committed, whatever the repository ignores
  tmp=$(mktemp -d "$cache/fetch.XXXXXX")
  trap 'rm -rf "$tmp"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  git init -q "$tmp"
  if ! git -C "$tmp" fetch -q --depth 1 "$url" "$ref"; then
    # A fork's pull request gets no secrets, so a PRIVATE gentar cannot be
    # fetched there: said, never a silent pass.
    if [ "${GENTAR_FORK_PR:-false}" = true ]; then
      case "${1:-}" in --check|--plan)
        echo "::notice::gentar SKIPPED: it could not be fetched from a fork's pull request (no secrets reach forks); a maintainer's run checks it"
        [ "$1" = --check ] || [ -z "${GITHUB_OUTPUT:-}" ] || printf 'checks=false\nbench=false\n' >> "$GITHUB_OUTPUT"
        exit 0 ;;
      esac
    fi
    refuse "cannot fetch $ref from $url"
  fi
  got=$(git -C "$tmp" rev-parse -q --verify 'FETCH_HEAD^{commit}') || refuse "$ref is not a commit"
  [ -z "$commit" ] || [ "$got" = "$commit" ] \
    || refuse "$ref is now commit $got, and gentar/engine.toml pins $commit. A release does not move: find out why before you change the pin"
  commit=$got
  git -C "$tmp" checkout -q --detach "$commit"
  [ -f "$tmp/kit/run.sh" ] \
    || refuse "gentar $ref is older than this layout (gentar's code outside the repository) and cannot run here"
  # A finished fetch gets its name in one step; one that lost a race is dropped.
  [ -d "$cache/$commit" ] || mv "$tmp" "$cache/$commit"
  rm -rf "$tmp"
  trap - EXIT INT TERM
fi

for kv in ${held[@]+"${held[@]}"}; do export "$kv"; done
export GENTAR_ADOPTION=$HERE GENTAR_KIT_REF=$ref GENTAR_KIT_COMMIT=$commit
exec "$cache/$commit/kit/run.sh" "$@"
