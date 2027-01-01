# Runs PSScriptAnalyzer on the files. `lint` writes the findings as SARIF, and `tidy` formats each file in place.
param([string]$Version, [string]$Mode, [Parameter(ValueFromRemainingArguments)][string[]]$Files)

$ErrorActionPreference = 'Stop'
Import-Module PSScriptAnalyzer -RequiredVersion $Version
$levels = @{ Error = 'error'; ParseError = 'error'; Warning = 'warning'; Information = 'note' }

$results = foreach ($file in $Files) {
    if ($Mode -eq 'tidy') {
        $text = Get-Content -LiteralPath $file -Raw
        # The formatter stops at a file that mixes two kinds of line ending.
        if ($text -match "(?<!`r)`n") { $text = $text.Replace("`r`n", "`n") }
        if ($text -and ($tidy = Invoke-Formatter $text) -cne (Get-Content -LiteralPath $file -Raw)) {
            $mark = (Get-Content -LiteralPath $file -AsByteStream -TotalCount 1) -eq 0xEF
            Set-Content -LiteralPath $file $tidy -NoNewline -Encoding ($mark ? 'utf8BOM' : 'utf8NoBOM')
        }
        continue
    }
    $path = [WildcardPattern]::Escape($file)
    # A script can print for a person with `Write-Host`, and PowerShell 7 reads UTF-8 without a byte order mark.
    $settings = @{
        ExcludeRules        = 'PSAvoidUsingWriteHost', 'PSUseBOMForUnicodeEncodedFile'
        CustomRulePath      = "$PSScriptRoot/comments.psm1"
        IncludeDefaultRules = $true
    }
    foreach ($finding in Invoke-ScriptAnalyzer -Path $path -Settings $settings) {
        $place = @{
            artifactLocation = @{ uri = $finding.ScriptPath -replace '\\', '/' }
            region           = @{
                startLine   = [int]$finding.Extent.StartLineNumber
                startColumn = [int]$finding.Extent.StartColumnNumber
                endLine     = [int]$finding.Extent.EndLineNumber
                endColumn   = [int]$finding.Extent.EndColumnNumber
            }
        }
        @{
            ruleId    = $finding.RuleName
            level     = $levels["$($finding.Severity)"]
            message   = @{ text = $finding.Message }
            locations = @(@{ physicalLocation = $place })
        }
    }
}
if ($Mode -eq 'lint') {
    @{ runs = @(@{ results = @($results) }) } | ConvertTo-Json -Depth 9 -Compress -EscapeHandling EscapeNonAscii
}
