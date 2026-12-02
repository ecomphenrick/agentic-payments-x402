#!/usr/bin/env bash
# Applies .github/rulesets/main.json to the repo (creates or updates the "main" ruleset).
# Rulesets as code: change the JSON in a PR, then run this script (needs `gh` with admin rights).
set -euo pipefail

file="$(dirname "$0")/../.github/rulesets/main.json"
repo="${1:-$(gh repo view --json nameWithOwner --jq .nameWithOwner)}"
name="$(jq -r .name "$file")"

id="$(gh api "repos/$repo/rulesets" --jq ".[] | select(.name == \"$name\") | .id")"

if [[ -n "$id" ]]; then
  echo "Updating ruleset '$name' ($id) on $repo"
  gh api --method PUT "repos/$repo/rulesets/$id" --input "$file" > /dev/null
else
  echo "Creating ruleset '$name' on $repo"
  gh api --method POST "repos/$repo/rulesets" --input "$file" > /dev/null
fi
echo "Done: https://github.com/$repo/rules"
