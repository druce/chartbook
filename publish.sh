#!/usr/bin/env bash
# Publish output/public.html to GitHub Pages: https://druce.ai/chartbook/
# It is the deck without the series marked `private: true` in deck.yaml.
# The gh-pages branch holds one commit with index.html and .nojekyll, and each run replaces it.
# Your branch, index and working files are not touched.
set -euo pipefail
cd "$(dirname "$0")"
page=output/public.html

if [ ! -f "$page" ]; then
  echo "No $page: run the notebook first." >&2
  exit 1
fi

# The page is public, so look for anything private in it. Findings are named, and keys are never printed.
found=()
if [ -f .env ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    [[ $line =~ ^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
    name=${BASH_REMATCH[2]} value=${BASH_REMATCH[3]%$'\r'}
    value=${value#[\"\']} value=${value%[\"\']}
    if [ ${#value} -ge 6 ] && grep -qF -- "$value" "$page"; then found+=("the value of $name in .env"); fi
  done < .env
fi
email=$(git config user.email || true)
if [ -n "$email" ] && grep -qiF -- "$email" "$page"; then found+=("your email address"); fi
paths=$(grep -oE '(file://[/A-Za-z0-9]|/Users/|/home/|/private/|[A-Z]:\\Users\\)[^"<> ]{0,60}' "$page" | sort -u | head -5 | tr '\n' ' ' || true)
if [ -n "$paths" ]; then found+=("local file paths: $paths"); fi
if [ -n "${HOME:-}" ] && grep -qF -- "$HOME" "$page"; then found+=("your home folder"); fi
if [ ${#found[@]} -gt 0 ]; then
  echo "Not published. $page contains:" >&2
  printf '  - %s\n' "${found[@]}" >&2
  exit 1
fi

html=$(git hash-object -w "$page")
empty=$(git hash-object -w --stdin < /dev/null)
tree=$(printf '100644 blob %s\t.nojekyll\n100644 blob %s\tindex.html\n' "$empty" "$html" | git mktree)
commit=$(git commit-tree "$tree" -m "Chartbook, $(date '+%Y-%m-%d %H:%M')")
git push --force origin "$commit:refs/heads/gh-pages"
echo "Published. https://druce.ai/chartbook/ updates in a minute or two."
