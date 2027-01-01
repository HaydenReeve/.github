<#
.DESCRIPTION
Reports each comment outside comment-based help.
#>
function Measure-DocumentationComment {
    [OutputType([Microsoft.Windows.PowerShell.ScriptAnalyzer.Generic.DiagnosticRecord[]])]
    param([System.Management.Automation.Language.Token[]]$Token)
    $keep = '^#(!|Requires\b)|^#\s*(end)?region\b|^<#PSScriptInfo\b|' +
    '(?m)^\s*\.(SYNOPSIS|DESCRIPTION|PARAMETER|EXAMPLE|INPUTS|OUTPUTS|NOTES|LINK)\b'
    $licence = '^\W+(Copyright|SPDX-|Licensed under|MIT License|\(c\)|©)'
    $top = $true
    $licensed = $false
    foreach ($each in $Token | Where-Object Kind -NE 'NewLine') {
        if ($each.Kind -ne 'Comment') {
            $top = $false
            continue
        }
        $licensed = $top -and ($licensed -or $each.Text -match $licence)
        if ($licensed -or $each.Text -match $keep -or $each.Extent.File -like '*.psd1') { continue }
        [Microsoft.Windows.PowerShell.ScriptAnalyzer.Generic.DiagnosticRecord]@{
            Message  = 'Delete this comment, or move it into the documentation comment when it prevents a mistake.'
            Extent   = $each.Extent
            RuleName = 'documentation-comments-powershell'
            Severity = 'Warning'
        }
    }
}
