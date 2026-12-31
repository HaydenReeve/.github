<#
.DESCRIPTION
Reports each comment outside comment-based help.
#>
function Measure-DocumentationComment {
    [OutputType([Microsoft.Windows.PowerShell.ScriptAnalyzer.Generic.DiagnosticRecord[]])]
    param([System.Management.Automation.Language.Token[]]$Token)
    $keep = '^#(!|Requires\b)|^#\s*(end)?region\b|Copyright \(c\)|SPDX-License-Identifier|(?m)^\s*\.(SYNOPSIS|DESCRIPTION)\b'
    foreach ($comment in $Token | Where-Object { $_.Kind -eq 'Comment' -and $_.Text -notmatch $keep }) {
        [Microsoft.Windows.PowerShell.ScriptAnalyzer.Generic.DiagnosticRecord]@{
            Message  = 'Delete this comment, or move it into the documentation comment when it prevents a mistake.'
            Extent   = $comment.Extent
            RuleName = 'documentation-comments-powershell'
            Severity = 'Warning'
        }
    }
}
