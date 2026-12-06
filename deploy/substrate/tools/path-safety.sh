#!/usr/bin/env bash
# Shared path helpers for Substrate deploy scripts.
# Safe to source; does not mutate the filesystem.

# Resolve the Agent Substrate source checkout that contains go.mod.
# Prefer an explicit SUBSTRATE_REPO_ROOT. Otherwise, when this tree is
# <checkout>/deploy/substrate, walk two parents; fall back to one parent
# only if that directory already contains go.mod. Fail closed otherwise.
resolve_substrate_repo_root() {
  local deploy_dir=${1:?deploy_dir required}
  local explicit=${2:-}
  local candidate

  if [[ -n "$explicit" ]]; then
    candidate=$(cd -- "$explicit" && pwd) || return 1
    if [[ ! -f "$candidate/go.mod" ]]; then
      printf 'Substrate go.mod not found under SUBSTRATE_REPO_ROOT=%s\n' "$candidate" >&2
      return 1
    fi
    printf '%s\n' "$candidate"
    return 0
  fi

  local two_up one_up
  two_up=$(cd -- "$deploy_dir/../.." && pwd) || return 1
  one_up=$(cd -- "$deploy_dir/.." && pwd) || return 1

  if [[ -f "$two_up/go.mod" ]]; then
    printf '%s\n' "$two_up"
    return 0
  fi
  if [[ -f "$one_up/go.mod" ]]; then
    printf '%s\n' "$one_up"
    return 0
  fi

  printf 'cannot resolve Substrate source root from %s; set SUBSTRATE_REPO_ROOT\n' "$deploy_dir" >&2
  return 1
}

# Normalize and validate a sync destination.
# Accepts either <checkout> or <checkout>/deploy/substrate (absolute path).
# Prints the absolute destination path ending in /deploy/substrate.
normalize_sync_destination() {
  local raw=${1:?destination required}
  local trimmed=${raw%/}
  local checkout dest

  if [[ "$trimmed" != /* ]]; then
    printf 'sync destination must be an absolute path (got %s)\n' "$raw" >&2
    return 1
  fi

  if [[ -f "$trimmed/go.mod" ]]; then
    checkout=$(cd -- "$trimmed" && pwd) || return 1
  elif [[ "$(basename -- "$trimmed")" == "substrate" &&
    "$(basename -- "$(dirname -- "$trimmed")")" == "deploy" ]]; then
    checkout=$(dirname -- "$(dirname -- "$trimmed")")
  else
    printf 'sync destination must be <checkout>/deploy/substrate or a Substrate checkout root (got %s)\n' "$raw" >&2
    return 1
  fi

  if [[ ! -f "$checkout/go.mod" ]]; then
    printf 'not a Substrate checkout (missing go.mod): %s\n' "$checkout" >&2
    return 1
  fi

  dest="$checkout/deploy/substrate"
  if [[ "$dest" == "$checkout" ]]; then
    printf 'refusing to sync into Substrate checkout root: %s\n' "$checkout" >&2
    return 1
  fi

  printf '%s\n' "$dest"
}
