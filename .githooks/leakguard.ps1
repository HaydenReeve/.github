#Requires -Version 7
<#
.DESCRIPTION
Leak guard for git hooks and CI. Blocks commits, pushes, and pull requests that contain
personal or machine-specific data. Findings print the rule name and location only; the
matched text is never echoed. A file whose name contains a leak shows as its number in the
diff.

The shims in this folder call the first two modes, and the Leak guard action calls the
third:
  leakguard.ps1 pre-commit
  leakguard.ps1 pre-push <remote name> <remote url>   (ref lines on stdin)
  leakguard.ps1 ci <revision range> [<file with the pull request's text>]

A CI runner has no denylist, and its user is not a person. So ci mode doesn't need a
denylist, and it skips the identity rule. A push straight to a URL or a path has no
remote-tracking refs to exclude. The guard therefore scans every commit that leads to the
pushed ref.

.NOTES
- One call reads every setting, because each start of git slows the commit.
- The allowlist is optional, and a setting that names a missing file blocks.
- Dependabot signs its commits off with GitHub's support address, so that address passes.
  A name such as icon@2x.png or lodash@4.17.21.patch isn't an address.
- The profile-path rule includes Git Bash's /c/Users and WSL's /mnt/c/Users.
- Git can keep part of a large index in a second file, named sharedindex.
- The ^{commit} after a pushed object stops the push of a tag on a file or a folder.
- An object name of only zeros means that the push deletes a branch.
- A line break in a file's name would split a finding in two, so it prints as ?.
#>

param(
    [Parameter(Mandatory)][ValidateSet('pre-commit', 'pre-push', 'ci')][string]$Mode,
    [Parameter(ValueFromRemainingArguments)][string[]]$HookArgs
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8

function Fail([string]$Message) {
    [Console]::Error.WriteLine("leakguard: $Message")
    exit 1
}

if (-not (Get-Command gitleaks -ErrorAction SilentlyContinue)) {
    Fail 'gitleaks is not on PATH. Install it, for example: winget install --id Gitleaks.Gitleaks --exact'
}

$settings = @{}
foreach ($line in git config --type=path --get-regexp '^(leakguard\.(denylist|allowlist)|user\.(name|email))$') {
    $key, $value = $line -split ' ', 2
    $settings[$key] = $value
}

$denylistPath = $settings['leakguard.denylist']
if ($denylistPath ? -not (Test-Path -LiteralPath $denylistPath -PathType Leaf) : $Mode -ne 'ci') {
    Fail 'denylist is not configured. Set it with: git config --local leakguard.denylist <path>'
}

$allowlistPath = $settings['leakguard.allowlist']
if ($allowlistPath -and -not (Test-Path -LiteralPath $allowlistPath -PathType Leaf)) {
    Fail 'allowlist file is missing. Fix or unset: git config --local leakguard.allowlist <path>'
}

$denyTerms = @($denylistPath ? (Get-Content -LiteralPath $denylistPath -Encoding utf8 |
            ForEach-Object { $_.Trim() } |
            Where-Object { $_ -and -not $_.StartsWith('#') } |
            Select-Object -Unique) : @())

$allowTerms = @($allowlistPath ? (Get-Content -LiteralPath $allowlistPath -Encoding utf8 |
            ForEach-Object { $_.Trim() } |
            Where-Object { $_ -and -not $_.StartsWith('#') } |
            Select-Object -Unique |
            Sort-Object Length -Descending) : @())

$identityTerms = [Collections.Generic.List[string]]::new()
$userName = $settings['user.name']
foreach ($value in @(
        ($env:USERNAME ?? $env:USER),
        ($env:COMPUTERNAME ?? [Environment]::MachineName),
        $userName,
        $settings['user.email'])) {
    if ($value -and $value.Trim().Length -ge 3) { $identityTerms.Add($value.Trim()) }
}
if ($userName) {
    foreach ($word in $userName -split '\s+') {
        if ($word.Length -ge 3) { $identityTerms.Add($word) }
    }
}
$identityTerms = @($Mode -eq 'ci' ? @() : ($identityTerms | Select-Object -Unique))

$publicEmail = '(?i)noreply|^support@github\.com$|@\d+(?:x|\.\d+)\.'
$emailPattern = '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
$patternRules = [ordered]@{
    'profile-path' = '(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\\/\s]+|(?<![\w.])(?:(?:/mnt)?/[A-Z])?/(?:Users|home)/[^/\s]+'
    'drive-path'   = '\b[A-Za-z]:[\\/]'
}

function Test-ContainsAny([string]$Text, [string[]]$Terms) {
    foreach ($term in $Terms) {
        if ($Text.IndexOf($term, [StringComparison]::OrdinalIgnoreCase) -ge 0) { return $true }
    }
    return $false
}

$findings = [Collections.Generic.List[object]]::new()
$sources = [Collections.Generic.List[hashtable]]::new()
$hiddenFiles = [Collections.Generic.Dictionary[string, string]]::new([StringComparer]::Ordinal)

<#
.DESCRIPTION
Gives each rule that the text breaks. The identity and denylist rules read the line
without the public strings, in any letter case. The longest string goes first.
#>
function Get-BrokenRule([string]$Text) {
    foreach ($rule in $patternRules.Keys) {
        if ($Text -match $patternRules[$rule]) { $rule }
    }
    foreach ($m in [regex]::Matches($Text, $emailPattern)) {
        if ($m.Value -notmatch $publicEmail) { 'email'; break }
    }
    $termText = $Text
    foreach ($term in $allowTerms) { $termText = $termText.Replace($term, '', 'OrdinalIgnoreCase') }
    if (Test-ContainsAny $termText $identityTerms) { 'identity' }
    if (Test-ContainsAny $termText $denyTerms) { 'denylist' }
}

<#
.DESCRIPTION
Tests each line of a text against the rules, and keeps the text for the credential scan.
A text is a commit's message, the pull request's text, or the name of a branch or a file.
It can also be the lines that a commit adds to one place in a file.

A source has its Text, the Place to print, and the number of its first Line there. For
lines from a file, it also has File, the file's path. For a file's name, it also has
Names, the place that a leak in it hides, and Number, the text to print there.
#>
function Add-Source([hashtable]$Source) {
    $sources.Add($Source)
    $n = 0
    foreach ($line in $Source.Text) {
        foreach ($rule in Get-BrokenRule $line) { Add-Finding $rule $Source $n }
        $n++
    }
}

<#
.DESCRIPTION
Adds a finding. A name without a place isn't new, so a leak in it only hides the name.
#>
function Add-Finding([string]$Rule, [hashtable]$Source, [int]$Index) {
    if ($Source.Names) { $hiddenFiles[$Source.Names] = $Source.Number }
    if ($Source.Place) {
        $findings.Add([pscustomobject]@{ Rule = $Rule; Place = $Source.Place; Line = $Source.Line + $Index })
    }
}

<#
.DESCRIPTION
Gives a file's name without the quotes that Git puts around a name that contains a
backslash, a quote, or a control character.
#>
function ConvertFrom-GitName([string]$Name) {
    $Name -match '^"(.*)"$' ? [regex]::Unescape($Matches[1]) : $Name
}

<#
.DESCRIPTION
Adds a finding for the first added line that looks like key content inside an open private
key. The nearest first or last line of a key or a certificate above it, in the file as the
change leaves it, says what is open. Gitleaks finds a private key that is whole in the
added lines.
#>
function Test-KeyPart([hashtable]$Source, [string]$Blob) {
    $content = '^(?=.*[A-Z])(?=.*[a-z])(?=.*\d)(?>\W*)(?>[A-Za-z0-9+/\\]{40,})\W*$'
    $whole = '-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.{47,}-----END [A-Z0-9 ]*KEY'
    if (-not ($Source.Text -cmatch $content) -or "$($Source.Text)" -match $whole) { return }
    $markers = @(git -C $repository grep -ianoE -e '-----(BEGIN|END) [A-Z0-9 ]+' $Blob)
    if ($LASTEXITCODE -gt 1) { Fail 'git could not read a changed file' }
    $next = 0; $open = $false
    for ($n = 0; $n -lt $Source.Text.Count; $n++) {
        while ($next -lt $markers.Count -and [int]($markers[$next] -split ':')[1] -lt $Source.Line + $n) {
            $open = $markers[$next++] -match 'BEGIN .*PRIVATE KEY'
        }
        if ($open -and $Source.Text[$n] -cmatch $content) {
            Add-Finding -Rule 'credential' -Source $Source -Index $n
            return
        }
    }
}

<#
.DESCRIPTION
Scans the added lines and the new file names of a diff from Get-Diff. Git lists every
changed file with its status before the first hunk. A renamed file has two names, and the
last one is new.

Git leaves out a path's first slash, and this function puts it back in a profile path. The exact
case and the folder after it keep users/models.py and home/index.html clean. Git ends a name that
contains a space with a tab.
#>
function Test-Diff([string[]]$DiffLines, [string]$Prefix) {
    $file = $null; $fileCount = 0; $oldLeft = 0; $newLeft = 0
    foreach ($line in $DiffLines) {
        if ($oldLeft -gt 0 -or $newLeft -gt 0) {
            if ($line.StartsWith([char]'+')) {
                $added.Add($line.Substring(1))
                if (--$newLeft -eq 0) {
                    $source = @{ Place = "$Prefix$file"; Line = $newLine; Text = $added; File = $file }
                    Add-Source $source
                    Test-KeyPart $source $blob
                }
            }
            elseif ($line.StartsWith([char]'-')) { $oldLeft-- }
            continue
        }
        if ($line -match '^:\d+ \d+ \S+ \S+ (\w)\d*\t(?:.*\t)?(.*)$') {
            $fileCount++
            $place = $Matches[1] -in 'A', 'C', 'R' ? "${Prefix}file name" : ''
            $name = ConvertFrom-GitName $Matches[2]
            $text = $name -creplace '^(?=(?:(?:mnt/)?[A-Za-z]/)?(?:Users|home)/[^/]+/)', '/' -replace '\p{C}', '?'
            Add-Source @{
                Place = $place; Line = $fileCount; Text = $text
                Names = "$Prefix$name"; Number = "${Prefix}file $fileCount"
            }
        }
        elseif ($line -match '^index \w+\.\.(\w+)') { $blob = $Matches[1] }
        elseif ($line -match '^\+\+\+ (.*?)\t?$') {
            $file = (ConvertFrom-GitName $Matches[1]) -replace '^b/'
        }
        elseif ($line -match '^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@') {
            $oldLeft = $Matches[1] ? [int]$Matches[1] : 1
            $newLine = [int]$Matches[2]
            $newLeft = $Matches[3] ? [int]$Matches[3] : 1
            $added = [Collections.Generic.List[string]]::new()
        }
    }
}

<#
.DESCRIPTION
Gives the changed files and the changed lines of a diff. PowerShell splits a command's
output at a carriage return without a line feed, so git writes the diff to a file. It runs
in the empty repository, because in a working folder it can read a staged file from
disk, with other line endings.
#>
function Get-Diff([string[]]$GitArgs) {
    $file = Join-Path $temp 'diff'
    git -C $repository -c core.quotePath=false @GitArgs --raw --patch -U0 "--output=$file"
    if ($LASTEXITCODE -ne 0) { Fail "git $GitArgs did not finish" }
    return [IO.File]::ReadAllText($file) -split "`n"
}

<#
.DESCRIPTION
Scans one commit's changes and its message. A merge commit counts only what its
author changed in the merge, because the merged commits have their own scan. Git
can't show that for a merge of three or more branches.
#>
function Test-Commit([string]$Sha) {
    $short = $Sha.Substring(0, 7)
    $merges = @(git rev-parse "$Sha^@").Count -eq 2 ? 'remerge' : 'first-parent'
    Test-Diff (Get-Diff 'show', '--format=', "--diff-merges=$merges", $Sha) "${short}:"
    $message = @(git log -1 --format=%B $Sha)
    if ($LASTEXITCODE -ne 0) { Fail "git could not read the message of commit $short" }
    Add-Source @{ Place = "${short}:message"; Line = 1; Text = $message }
}

<#
.DESCRIPTION
Runs gitleaks once over every text, and adds a finding for each credential. Each text is
a file of its own in one new commit. A file keeps its path, because some rules read its
folder or its extension. In that path, a ? replaces a quote, a backslash, or a control
character.

Gitleaks finds some credentials only between spaces or quotes, and not in a name such as
<credential>.txt. So each other text comes again twice with spaces in place of
punctuation. The first copy keeps the characters that are common in credentials. The second
keeps everything inside a word, because a credential can have dots or slashes.

When a scan stops early, gitleaks can still exit with 0 and only log an error. So the last
file contains a made-up credential, and a scan that misses it didn't finish.
#>
function Test-Credential {
    $end = [guid]::NewGuid()
    $files = [Text.StringBuilder]::new("commit refs/scan`ncommitter <> 0 +0000`ndata 0`n")
    function Add-File([string]$Path, [string]$Text) {
        $null = $files.Append("M 100644 inline $Path`ndata <<$end`n$Text`n$end`n")
    }
    for ($n = 0; $n -lt $sources.Count; $n++) {
        $text = $sources[$n].Text -join "`n"
        if ($sources[$n].File) {
            Add-File "$n/$($sources[$n].File -replace '["\\\p{C}]', '?')" $text
            continue
        }
        Add-File "$n/1" $text
        Add-File "$n/2" ($text -replace '[^\w~+=\n-]', ' ')
        Add-File "$n/3" ($text -replace '(?<!\S)[^\w\s]+|[^\w\s]+(?!\S)', ' ')
    }
    Add-File 'end' ('gh' + 'p_R7tYq2WmZ4nBx9KcV6sLd1Hf8JgP3aUe5Xo0')
    "${files}done`n" | git -C $repository fast-import --quiet --done
    if ($LASTEXITCODE -ne 0) { Fail 'git could not store the text for the scan' }

    $output = gitleaks git $repository '--log-opts=--text refs/scan' `
        "--config=$(Join-Path $PSScriptRoot 'gitleaks.toml')" --ignore-gitleaks-allow `
        "--gitleaks-ignore-path=$repository" --redact --no-banner --log-level error --exit-code 0 `
        --report-format json --report-path - 2>&1
    $log, $json = @($output).Where({ $_ -is [Management.Automation.ErrorRecord] }, 'Split')
    foreach ($line in $log) { [Console]::Error.WriteLine($line) }
    $leaks = $json | ConvertFrom-Json | Select-Object StartLine, @{ Name = 'Folder'; Expression = { ($_.File -split '/')[0] } }
    if ($LASTEXITCODE -ne 0 -or $log -or $leaks.Folder -notcontains 'end') { Fail 'gitleaks did not finish' }
    foreach ($leak in $leaks | Where-Object Folder -NE 'end' | Sort-Object { [int]$_.Folder }, StartLine -Unique) {
        Add-Finding 'credential' $sources[[int]$leak.Folder] ($leak.StartLine - 1)
    }
}

<#
.DESCRIPTION
Points Git and gitleaks at an empty repository that borrows the original's objects. A
setting, an attribute, or a .gitleaksignore file can hide text from a scan or change how
it looks, and none of them reaches this repository. The commits to scan are under
`refs/new`, and the ones to leave out are under `refs/old`.

- GIT_EXEC_PATH stays, because a Git that comes with another program finds its own
  commands with it.
- Without core.longpaths, Git for Windows can't read an object at a long path. Without
  core.protectNTFS set to false, it refuses a name that Windows can't have, such as aux.md.
- Git also looks for the user's attributes in XDG_CONFIG_HOME.
- GIT_ATTR_SOURCE names the empty tree, so Git 2.41 and gitleaks ignore the repository's
  .gitattributes, which could hide a text file from the diff. The tree's name depends on
  whether the repository uses SHA-1 or SHA-256.
#>
function Enter-Repository([string[]]$Range) {
    if ($Range) {
        $commits = @(git rev-parse @Range)
        if ($LASTEXITCODE -ne 0) { Fail 'git could not find the commits. A branch or a tag must lead to one.' }
    }
    $format, $objects, $shallow = git rev-parse --path-format=absolute --show-object-format `
        --git-path objects --git-path shallow
    if ($LASTEXITCODE -ne 0) { Fail 'git could not find the repository' }

    Get-ChildItem env:GIT_* | Where-Object Name -NE 'GIT_EXEC_PATH' | Remove-Item
    $env:GIT_CONFIG_NOSYSTEM = $env:GIT_ATTR_NOSYSTEM = 1
    $env:GIT_CONFIG_GLOBAL = Join-Path $temp 'settings'
    [IO.File]::WriteAllText($env:GIT_CONFIG_GLOBAL, "[core]`n`tlongpaths = true`n`tprotectNTFS = false`n")
    $env:XDG_CONFIG_HOME = $temp
    $env:GIT_DEFAULT_REF_FORMAT = 'files'
    git init --quiet --bare --template= "--object-format=$format" $repository
    if ($LASTEXITCODE -ne 0) { Fail 'git could not make a repository for the scan' }
    [IO.File]::WriteAllText("$repository/objects/info/alternates", "$objects`n")
    if (Test-Path -LiteralPath $shallow) { Copy-Item -LiteralPath $shallow $repository }
    $n = 0
    $refs = foreach ($commit in $commits) {
        $n++
        $commit.StartsWith('^') ? "$($commit.Substring(1)) refs/old/$n`n" : "$commit refs/new/$n`n"
    }
    [IO.File]::WriteAllText("$repository/packed-refs", -join $refs)

    $env:GIT_DIR = $repository
    $env:GIT_ATTR_SOURCE = git hash-object -t tree /dev/null
    if ($LASTEXITCODE -ne 0) { Fail 'git could not name the empty tree' }
}

<#
.DESCRIPTION
Scans every new commit, and gives their number.
#>
function Test-Range {
    $range = '--glob=refs/new', '--not', '--glob=refs/old'
    $commits = @(git rev-list @range)
    if ($LASTEXITCODE -ne 0) { Fail 'git could not read the commits' }
    foreach ($sha in $commits) { Test-Commit $sha }
    return $commits.Count
}

$temp = Join-Path ([IO.Path]::GetTempPath()) "leakguard-$([guid]::NewGuid())"
$repository = Join-Path $temp 'repository'
$null = New-Item -ItemType Directory $temp
try {
    if ($Mode -eq 'pre-commit') {
        $scope = 'staged changes'
        $head = git rev-parse --verify --quiet HEAD
        $index, $gitFolder = git rev-parse --path-format=absolute --git-path index --git-dir
        if ($LASTEXITCODE -ne 0) { Fail 'git could not find the staged files' }
        Enter-Repository
        if ($head) { [IO.File]::WriteAllText("$repository/HEAD", "$head`n") }
        if (Test-Path -LiteralPath $index) { Copy-Item -LiteralPath $index "$repository/index" }
        Get-ChildItem -LiteralPath $gitFolder -Filter 'sharedindex.*' | Copy-Item -Destination $repository
        Test-Diff (Get-Diff 'diff', '--cached') ''
    }
    elseif ($Mode -eq 'ci') {
        $range, $textFile = $HookArgs
        if (-not $range) { Fail 'ci needs a range of commits' }
        Enter-Repository $range
        $scope = "$(Test-Range) commit(s)"
        if ($textFile) { Add-Source @{ Place = 'text'; Line = 1; Text = Get-Content -LiteralPath $textFile -Encoding utf8 } }
    }
    else {
        $remote = $HookArgs ? $HookArgs[0] : ''
        $isConfigured = $remote -and (@(git remote) -contains $remote)
        $exclude = $isConfigured ? @('--not', "--remotes=$remote") : @()

        $tips = @()
        foreach ($refLine in [Console]::In.ReadToEnd() -split "`r?`n") {
            $parts = $refLine.Trim() -split '\s+'
            if ($parts.Count -lt 4) { continue }
            $localSha, $remoteRef = $parts[1..2]
            if ($localSha -match '^0+$') { continue }
            $tips += "$localSha^{commit}"
            Add-Source @{ Place = "$($localSha.Substring(0, 7)):branch name"; Line = $tips.Count; Text = $remoteRef }
        }
        $commitCount = 0
        if ($tips) {
            Enter-Repository ($tips + $exclude)
            $commitCount = Test-Range
        }
        $scope = "$commitCount pushed commit(s)"
    }
    if ($sources.Count) { Test-Credential }
}
finally { Remove-Item -LiteralPath $temp -Recurse -Force }

foreach ($f in $findings) {
    $place = $hiddenFiles[$f.Place] ?? ($f.Place -replace '\p{C}', '?')
    [Console]::Error.WriteLine("leakguard: $($f.Rule) ${place}:$($f.Line)")
}
if ($findings.Count -gt 0) {
    $rules = ($findings.Rule | Select-Object -Unique) -join ', '
    Fail "$($findings.Count) finding(s) in $scope [$rules]; $Mode blocked"
}
Write-Host "leakguard: clean ($scope)"
exit 0
