param([string]$Docx = "")
$ErrorActionPreference = "Stop"
if (-not $Docx) {
    $Docx = (Get-ChildItem (Join-Path $PSScriptRoot "..\docs") -Filter "*.docx" |
             Select-Object -First 1).FullName
}
$Docx = (Resolve-Path $Docx).Path
$Pdf = [IO.Path]::ChangeExtension($Docx, ".pdf")
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $doc = $word.Documents.Open($Docx, $false, $true)
    $doc.ExportAsFixedFormat($Pdf, 17)
    $doc.Close($false)
} finally {
    try { $word.Quit() } catch {}
}
Write-Host "saved $Pdf"
