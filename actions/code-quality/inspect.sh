#!/usr/bin/env bash
## Builds one commit and runs the JetBrains tools on it, with the rules beside this script.
## Usage: <full path>/inspect.sh <side> <commit>. Set SOLUTION and RUNNER_TEMP first.
##
## Any failure stops the script. A result file exists only once its tool finishes, so a missing file means that the
## tool didn't finish. The build log is the exception, because a failed build's log holds its errors. The report reads
## an error with the code `setup` as a mistake in the repository.
set -euo pipefail

## A mod for Slay the Spire 2 installs itself into the game that this names, and a check must leave the game alone.
unset STS2_GAME_DIR

side=$1
commit=$2
action="$(dirname "$0")"
rules="$action/rules"
out="$RUNNER_TEMP/code-quality/$side"

mkdir -p "$out"
## The linters can have made the folder already.
[ -d "$out/tree" ] || git worktree add --detach "$out/tree" "$commit"
cd "$out/tree"

## The pull request can add, rename, or convert the solution.
if [ "$side" = base ] && [ ! -f "$SOLUTION" ]; then
  if [ -z "$(git ls-files '*.sln' '*.slnx')" ]; then
    ## This commit holds no .NET code. Empty results make every finding on the pull request new.
    touch "$out/build.log" "$out/cleanup.diff"
    echo '{"runs": [{"results": []}]}' > "$out/inspection.sarif"
    exit
  fi
  found="$(git ls-files ':(glob)*.sln' ':(glob)*.slnx' | head -n 1)"
  SOLUTION="${found:-$SOLUTION}"
fi
if [ ! -f "$SOLUTION" ]; then
  echo "error setup: $SOLUTION is not at the root of this commit. Set the solution input in" \
    ".github/actions/code-quality/action.yml to a solution file at the root." > "$out/build.log"
  exit 1
fi

## This commit doesn't build when its `global.json` rules out every installed SDK.
if ! dotnet --version > /dev/null; then
  echo "error setup: The .NET 10 SDK is missing, or no installed SDK meets the version in global.json." > "$out/build.log"
  exit 1
fi

## The tools skip a project that the solution leaves out. The report fails the check for each one.
comm -23 <(git --icase-pathspecs ls-files '*.csproj' | sort) \
  <(dotnet sln "$SOLUTION" list | tr '\\' '/' | tr --delete '\r' | sort) > "$out/outside"

## Removes every rule file in the repository, because one in a folder would override the shared rules there.
git --icase-pathspecs rm -r --quiet --ignore-unmatch -- \
  '*.editorconfig' '*.globalconfig' '*.dotsettings' '*.dotsettings.user'
## The build of a project that names this file stops when the file is missing.
git --icase-pathspecs ls-files -z '*codemetricsconfig.txt' | xargs -0 -r -n1 cp "$rules/CodeMetricsConfig.txt"
mkdir -p .config
cp "$rules/dotnet-tools.json" .config/dotnet-tools.json
cp "$rules/.editorconfig" .editorconfig
cp "$rules/Solution.sln.DotSettings" "$SOLUTION.DotSettings"

dotnet tool restore

## This commit's own SDK builds the analysers, because an older compiler can't load one built for a newer compiler.
analysers="$out/analysers"
dotnet build "$action/analysers/Analysers.csproj" --output "$analysers" --verbosity=quiet \
  "-p:BaseIntermediateOutputPath=$analysers/obj/"

## The quiet log records only warnings and errors. The end location gives each finding its flagged text. A project can
## turn its warnings into errors, and an old warning would then stop the build. A project can also turn off its
## analysers or its documentation file. The check turns both on, because the rules need them. Inspection uses the
## documentation file too, so it agrees with the compiler on XML comments.
documentation="GenerateDocumentationFile=true;CustomAfterMicrosoftCommonTargets=$action/shared.targets"
dotnet build "$SOLUTION" -p:RestoreLockedMode=true -p:ErrorEndLocation=true \
  -p:TreatWarningsAsErrors=false -p:WarningsAsErrors= \
  -p:EnableNETAnalyzers=true -p:EnforceCodeStyleInBuild=true "-p:$documentation" \
  "-p:Analysers=$analysers/Analysers.dll" \
  "-flp:LogFile=$out/build.log;Verbosity=quiet"

## The disabled settings layers keep a machine's global ReSharper settings out of the result.
jetbrains=(--no-build "--disable-settings-layers=GlobalAll;GlobalPerProduct" --verbosity=WARN)
dotnet jb inspectcode "$SOLUTION" "${jetbrains[@]}" --severity=SUGGESTION "--properties=$documentation" \
  --output="$out/unfinished.sarif"
mv "$out/unfinished.sarif" "$out/inspection.sarif"

## Cleanup edits the files in place. The diff then shows each untidy file. Staging first keeps out the tool versions
## copied above and any file that the build wrote. By default the tool also lays out XML files, such as `app.config` and
## `Directory.Build.props`. The limit keeps this check to C#.
git add --update
dotnet jb cleanupcode "$SOLUTION" "${jetbrains[@]}" --profile="Custom: Full Cleanup" "--include=**/*.cs"
## The pull request's own `.gitattributes` could otherwise hide a change from the diff.
git update-index --refresh > /dev/null || true
git diff-files --patch --text > "$out/unfinished.diff"
mv "$out/unfinished.diff" "$out/cleanup.diff"

## Puts the source back, because the report reads each finding's flagged text from it.
git restore .
