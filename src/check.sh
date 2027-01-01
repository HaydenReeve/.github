#!/usr/bin/env bash
## Checks what a change adds, in the same way on a computer and on GitHub. It reads the change as the one commit that a
## squash merge makes, with the files that aren't committed yet.
##
## Set BASE to compare with another commit than the one where the branch left the main branch. Set SOLUTION to an empty
## value to leave out the .NET tools.
##
## Exit code 0 means that nothing new needs a fix, and 3 means that something does. Any other code means that the check
## itself broke. No tool here uses 3 for a failure of its own.
set -euo pipefail

## In a linked worktree, a Git alias sets GIT_DIR, and every folder below would then read as that worktree.
unset $(git rev-parse --local-env-vars)
## Each side needs its whole tree, plain file names, and none of the repository's own hooks.
export GIT_CONFIG_COUNT=3 GIT_CONFIG_KEY_0=core.sparseCheckout GIT_CONFIG_VALUE_0=false \
  GIT_CONFIG_KEY_1=core.quotePath GIT_CONFIG_VALUE_1=false GIT_CONFIG_KEY_2=core.hooksPath GIT_CONFIG_VALUE_2=/dev/null
hub="$(cd "$(dirname "$0")/.." && (pwd -W 2> /dev/null || pwd))"
repository="$(git rev-parse --show-toplevel)"
store="$(git rev-parse --absolute-git-dir)/standards"
run() {
  uv run --project "$hub" --locked --quiet python "$hub/src/$1" "${@:2}"
}

## A second check of the same work waits here, and then gives the first one's result.
mkdir -p "$store"
coproc alone { run alone.py "$store/lock"; }
read -r _ <&"${alone[0]}"

if ! base="$(git rev-parse --verify --quiet "${BASE:-$(git merge-base HEAD origin/HEAD)}^{commit}")"; then
  echo "This check has nothing to compare with. Run 'git remote set-head origin --auto', or set BASE to a commit."
  exit 1
fi
tree="$(git rev-parse 'HEAD^{tree}')"
## On GitHub, an earlier step can leave files that aren't a part of the change.
if [ -z "${GITHUB_STEP_SUMMARY:-}" ]; then
  ## A check that something stopped here can leave the lock of this copy.
  rm -f "$store/index.lock"
  cp -p "$(git rev-parse --git-path index)" "$store/index"
  export GIT_INDEX_FILE="$store/index"
  git add --all
  tree="$(git write-tree)"
  unset GIT_INDEX_FILE
fi
## A fixed author and date give the same work the same commit, so the last result still holds for it. The message names
## the rest that decides a result: the files of this check, and the solution. GitHub downloads this repository without
## its `.git` folder, so nothing here can ask Git for the version.
export GIT_AUTHOR_DATE='2000-01-01T00:00Z' GIT_COMMITTER_DATE='2000-01-01T00:00Z'
version="$(cd "$hub" && find actions/code-quality src package*.json pyproject.toml uv.lock -name __pycache__ -prune \
  -o -type f -print0 | sort -z | xargs -0 cat | git hash-object --stdin) ${SOLUTION-*}"
change="$(git -c user.name=check -c user.email=check commit-tree "$tree" -p "$base" -m "$version")"
if [ -f "$store/last" ] && read -r known code < "$store/last" && [ "$known" = "$change" ]; then
  tail -n +2 "$store/last"
  exit "$code"
fi

builds=
## GitHub clears its runner's folder. On a computer, each repository has one folder. A check therefore first clears what an
## earlier one left when something stopped it.
if [ -z "${GITHUB_STEP_SUMMARY:-}" ]; then
  RUNNER_TEMP="$(dirname "$(mktemp -u)")/standards-$(git hash-object --stdin <<< "$store" | cut -c 1-12)"
  RUNNER_TEMP="$(cygpath -m "$RUNNER_TEMP" 2> /dev/null || echo "$RUNNER_TEMP")"
  export RUNNER_TEMP
  clear() {
    for build in $builds; do
      kill -- "-$build" 2> /dev/null || true
    done
    cd "$repository"
    for folder in change code-quality/head/tree code-quality/base/tree; do
      git worktree remove --force "$RUNNER_TEMP/$folder" 2> /dev/null || true
    done
    rm -rf "$RUNNER_TEMP"
  }
  clear
  ## A second signal must not stop the clean-up.
  trap 'trap "" TERM INT; clear' EXIT
fi
out="$RUNNER_TEMP/code-quality"
mkdir -p "$out"
## Everything below reads this copy through Git, so it gets an index and no files. In a large repository, writing the
## files takes far longer than finding that a change has nothing to check.
git worktree add --quiet --detach --no-checkout "$RUNNER_TEMP/change" "$change"
cd "$RUNNER_TEMP/change"
git read-tree HEAD

export SOLUTION="${SOLUTION-$(git ls-files ':(glob)*.sln' ':(glob)*.slnx' | head -n 1)}"
## Unlike `git diff`, `git diff-tree` ignores a person's own settings for a diff, such as its colours.
git diff-tree -r --name-status --find-renames --diff-filter=R -z 'HEAD^1' HEAD > "$out/renames"
## The report lists what these changes silence, and an unchanged line can give the reason. `--text` reads a file that
## `.gitattributes` calls binary.
git diff-tree --find-renames --text --unified=20 'HEAD^1' HEAD > "$out/changes.diff"
git diff-tree -r --name-only -z 'HEAD^1' HEAD -- .github/workflows .github/actions > "$out/checks"
tools="$(run linters.py scope | tr --delete '\r')"
## These files can change a .NET result. A `*` also matches folders.
covers=('*.cs' '*.csproj' '*.csproj.user' '*.sln' '*.slnx' '*.props' '*.targets' '*.resx' '*.editorconfig'
  '*.globalconfig' '*.dotsettings' '*.ruleset' '*.rsp' '*packages.lock.json' '*global.json' '*nuget.config'
  '*dotnet-tools.json' '.github/workflows/*' '.github/actions/*')
dotnet=false
if [ -n "$SOLUTION" ] && ! git --icase-pathspecs diff-tree -r --quiet 'HEAD^1' HEAD -- "${covers[@]}"; then
  dotnet=true
  tools="compiler inspection cleanup $tools"
fi
if [ -z "$tools" ]; then
  printf '%s\n' "$change 0" 'The change has no file that this check covers.' > "$store/last"
  tail -n +2 "$store/last"
  exit
fi
## The report fails the check when a tool in this list doesn't leave a result.
echo "$tools" > "$out/tools"

## A failed tool doesn't stop the others, because the report decides the result.
run linters.py lint > "$out/linters.log" 2>&1 || true
if [ "$dotnet" = true ]; then
  ## With job control, each side is a process group, so that a check that is stopped can stop its builds too.
  set -m
  bash "$hub/actions/code-quality/inspect.sh" head HEAD > "$out/head.log" 2>&1 &
  builds=$!
  bash "$hub/actions/code-quality/inspect.sh" base 'HEAD^1' > "$out/base.log" 2>&1 &
  builds="$builds $!"
  wait $builds || true
fi
code=0
run checks.py > "$out/report" || code=$?
case $code in
  0 | 3) { echo "$change $code" && cat "$out/report"; } > "$store/last" ;;
  *) cat "$out"/*.log ;;
esac
cat "$out/report"
exit "$code"
