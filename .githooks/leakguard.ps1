#Requires -Version 7
# Leak guard for git hooks and CI. Blocks commits and pushes that carry personal
# or machine-specific data. Findings print the rule name and location only; the
# matched text is never echoed.
#
# Usage (the shims in this folder call the first two, and the Leak guard action
# calls the third):
#   leakguard.ps1 pre-commit
#   leakguard.ps1 pre-push <remote name> <remote url>   (ref lines on stdin)
#   leakguard.ps1 ci <revision range> [<file with the pull request's text>]
#
# A CI runner has no denylist, and its user is not a person. So ci mode doesn't
# need a denylist, and it skips the identity rule.

param(
    [Parameter(Mandatory)][ValidateSet('pre-commit', 'pre-push', 'ci')][string]$Mode,
    [Parameter(ValueFromRemainingArguments)][string[]]$HookArgs
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$OutputEncoding = [Text.Encoding]::UTF8

function Fail([string]$Message) {
    [Console]::Error.WriteLine("leakguard: $Message")
    exit 1
}

# --- Preconditions (fail closed) ---------------------------------------------

if (-not (Get-Command gitleaks -ErrorAction SilentlyContinue)) {
    Fail 'gitleaks is not on PATH. Install it, for example: winget install --id Gitleaks.Gitleaks --exact'
}

$denylistPath = git config --type=path leakguard.denylist 2>$null
if (($denylistPath -or $Mode -ne 'ci') -and
    (-not $denylistPath -or -not (Test-Path -LiteralPath $denylistPath -PathType Leaf))) {
    Fail 'denylist is not configured. Set it with: git config --local leakguard.denylist <path>'
}

# Optional: a missing key means no allowlist; a key naming a missing file blocks.
$allowlistPath = git config --type=path leakguard.allowlist 2>$null
if ($allowlistPath -and -not (Test-Path -LiteralPath $allowlistPath -PathType Leaf)) {
    Fail 'allowlist file is missing. Fix or unset: git config --local leakguard.allowlist <path>'
}

# --- Terms ---------------------------------------------------------------------

$denyTerms = @($denylistPath ? (Get-Content -LiteralPath $denylistPath -Encoding utf8 |
        ForEach-Object { $_.Trim() } |
        Where-Object { $_ -and -not $_.StartsWith('#') } |
        Select-Object -Unique) : @())

# Exact strings, longest first, removed from a line before the identity and
# denylist rules test it.
$allowTerms = @($allowlistPath ? (Get-Content -LiteralPath $allowlistPath -Encoding utf8 |
        ForEach-Object { $_.Trim() } |
        Where-Object { $_ -and -not $_.StartsWith('#') } |
        Select-Object -Unique |
        Sort-Object Length -Descending) : @())

$identityTerms = [Collections.Generic.List[string]]::new()
$userName = git config user.name 2>$null
foreach ($value in @(
        ($env:USERNAME ?? $env:USER),
        ($env:COMPUTERNAME ?? [Environment]::MachineName),
        $userName,
        (git config user.email 2>$null))) {
    if ($value -and $value.Trim().Length -ge 3) { $identityTerms.Add($value.Trim()) }
}
if ($userName) {
    foreach ($word in $userName -split '\s+') {
        if ($word.Length -ge 3) { $identityTerms.Add($word) }
    }
}
$identityTerms = @($Mode -eq 'ci' ? @() : ($identityTerms | Select-Object -Unique))

$emailPattern = '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
$patternRules = [ordered]@{
    'profile-path' = '(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\\/\s]+|(?<![\w.])/(?:Users|home)/[^/\s]+'
    'drive-path'   = '\b[A-Za-z]:[\\/]'
}

function Test-ContainsAny([string]$Text, [string[]]$Terms) {
    foreach ($term in $Terms) {
        if ($Text.IndexOf($term, [StringComparison]::OrdinalIgnoreCase) -ge 0) { return $true }
    }
    return $false
}

$findings = [Collections.Generic.List[string]]::new()

function Test-Line([string]$Text, [string]$Location) {
    foreach ($rule in $patternRules.Keys) {
        if ($Text -match $patternRules[$rule]) { $findings.Add("$rule $Location") }
    }
    foreach ($m in [regex]::Matches($Text, $emailPattern)) {
        if ($m.Value -notmatch '(?i)noreply') { $findings.Add("email $Location"); break }
    }
    $termText = $Text
    foreach ($term in $allowTerms) { $termText = $termText.Replace($term, '') }
    if (Test-ContainsAny $termText $identityTerms) { $findings.Add("identity $Location") }
    if (Test-ContainsAny $termText $denyTerms) { $findings.Add("denylist $Location") }
}

# Scans the added lines of a unified diff produced with -U0.
function Test-Diff([string[]]$DiffLines, [string]$Prefix) {
    $file = $null; $newLine = 0; $oldLeft = 0; $newLeft = 0
    foreach ($line in $DiffLines) {
        if ($oldLeft -gt 0 -or $newLeft -gt 0) {
            if ($line.StartsWith('+')) {
                Test-Line $line.Substring(1) "$Prefix${file}:$newLine"
                $newLine++; $newLeft--
            }
            elseif ($line.StartsWith('-')) { $oldLeft-- }
            continue
        }
        if ($line -match '^\+\+\+ (?:b/)?(.*)$') { $file = $Matches[1] }
        elseif ($line -match '^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@') {
            $oldLeft = $Matches[1] ? [int]$Matches[1] : 1
            $newLine = [int]$Matches[2]
            $newLeft = $Matches[3] ? [int]$Matches[3] : 1
        }
    }
}

$diffOpts = @('-c', 'core.quotePath=false')
# The empty tree. Git and gitleaks then ignore the repository's .gitattributes,
# which could otherwise hide a text file from the diff.
$env:GIT_ATTR_SOURCE = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'

# Scans one commit's added lines and its message. A merge commit counts only
# what its author changed in the merge, because the merged commits have their own
# scan. Git can't show that for a merge of three or more branches.
function Test-Commit([string]$Sha) {
    $short = $Sha.Substring(0, 7)
    $merges = @(git rev-parse "$Sha^@").Count -gt 2 ? 'first-parent' : 'remerge'
    $diff = @(git @diffOpts show --format= -U0 --no-color --no-ext-diff --diff-merges=$merges $Sha)
    if ($LASTEXITCODE -ne 0) { Fail "git could not read commit $short" }
    Test-Diff $diff "${short}:"
    $n = 1
    foreach ($msgLine in @(git log -1 --format=%B $Sha)) {
        Test-Line $msgLine "${short}:message:$n"; $n++
    }
}

# Adds a finding for each credential, with its location.
function Test-Credentials([string[]]$ScanArgs) {
    $report = New-TemporaryFile
    gitleaks @ScanArgs --redact --no-banner --log-level warn --report-format json --report-path $report
    $code = $LASTEXITCODE
    $leaks = @(Get-Content -Raw -LiteralPath $report | ConvertFrom-Json)
    Remove-Item -LiteralPath $report
    if ($code -ne 0 -and -not $leaks) { Fail 'gitleaks did not finish' }
    foreach ($leak in $leaks) {
        $commit = $leak.Commit ? "$($leak.Commit.Substring(0, 7)):$($leak.File)" : 'text'
        $findings.Add("credential ${commit}:$($leak.StartLine)")
    }
}

# --- Modes -----------------------------------------------------------------------

if ($Mode -eq 'pre-commit') {
    $scope = 'staged changes'
    Test-Diff @(git @diffOpts diff --cached -U0 --no-color --no-ext-diff) ''
    gitleaks git --pre-commit --staged --redact --no-banner
    if ($LASTEXITCODE -ne 0) { $findings.Add('credential staged changes (see gitleaks output above)') }
}
elseif ($Mode -eq 'ci') {
    $range, $textFile = $HookArgs
    $commits = @(git rev-list $range)
    if ($LASTEXITCODE -ne 0) { Fail "git could not read the range $range" }
    foreach ($sha in $commits) { Test-Commit $sha }
    Test-Credentials @('git', "--log-opts=--diff-merges=remerge $range")
    if ($textFile) {
        $n = 1
        foreach ($line in @(Get-Content -LiteralPath $textFile -Encoding utf8)) { Test-Line $line "text:$n"; $n++ }
        Test-Credentials @('dir', $textFile)
    }
    $scope = "$($commits.Count) commit(s)"
}
else {
    # pre-push: git passes <remote name> <url>. When pushing straight to a URL
    # or path, the name is that URL, so no remote-tracking refs exist to
    # exclude and every commit reachable from the pushed ref is scanned.
    $remote = $HookArgs ? $HookArgs[0] : ''
    $isConfigured = $remote -and (@(git remote) -contains $remote)
    $exclude = $isConfigured ? @('--not', "--remotes=$remote") : @()

    $commitCount = 0
    foreach ($refLine in [Console]::In.ReadToEnd() -split "`r?`n") {
        $parts = $refLine.Trim() -split '\s+'
        if ($parts.Count -lt 4) { continue }
        $localSha = $parts[1]
        if ($localSha -match '^0+$') { continue }   # branch deletion

        foreach ($sha in @(git rev-list $localSha @exclude)) {
            $commitCount++
            Test-Commit $sha
        }

        $logOpts = (@('--diff-merges=remerge', $localSha) + $exclude) -join ' '
        gitleaks git --redact --no-banner "--log-opts=$logOpts"
        if ($LASTEXITCODE -ne 0) { $findings.Add("credential $($parts[0]) (see gitleaks output above)") }
    }
    $scope = "$commitCount pushed commit(s)"
}

# --- Report ------------------------------------------------------------------------

foreach ($f in $findings) { [Console]::Error.WriteLine("leakguard: $f") }
if ($findings.Count -gt 0) {
    $rules = ($findings | ForEach-Object { ($_ -split ' ')[0] } | Select-Object -Unique) -join ', '
    Fail "$($findings.Count) finding(s) in $scope [$rules]; $Mode blocked"
}
Write-Host "leakguard: clean ($scope)"
exit 0
