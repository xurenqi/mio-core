#!/usr/bin/env bash
set -euo pipefail
repo=${1:?provide the repository path}
base=${2:?provide the approved baseline ref}
candidate=${3:?provide the candidate ref}
git -C "$repo" fsck --full --no-reflogs
base_sha=$(git -C "$repo" rev-parse --verify "$base^{commit}")
candidate_sha=$(git -C "$repo" rev-parse --verify "$candidate^{commit}")
git -C "$repo" merge-base "$base_sha" "$candidate_sha" >/dev/null
git -C "$repo" diff --check "$base_sha...$candidate_sha"
git -C "$repo" merge-tree --write-tree "$base_sha" "$candidate_sha" >/dev/null
printf 'baseline %s\ncandidate %s\n' "$base_sha" "$candidate_sha"
