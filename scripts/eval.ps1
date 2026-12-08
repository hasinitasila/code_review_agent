param(
    [ValidateSet('mock', 'gemini')]
    [string]$Mode = 'mock',
    [ValidateSet('all', 'standard', 'injection')]
    [string]$Suite = 'all',
    [int]$MaxCases = 0,
    [double]$Cooldown = -1,
    [string]$OutputPrefix = '',
    [switch]$Yes
)

$repoRoot = Split-Path -Parent $PSScriptRoot
$cacheTmp = Join-Path $repoRoot '.cache\tmp'
New-Item -ItemType Directory -Force -Path $cacheTmp | Out-Null
$env:TMP = $cacheTmp
$env:TEMP = $cacheTmp

$venvPython = Join-Path $repoRoot 'backend\.venv\Scripts\python.exe'
$evalScript = Join-Path $repoRoot 'evals\run_eval.py'

$argsList = @($evalScript, '--mode', $Mode, '--suite', $Suite)
if ($MaxCases -gt 0) {
    $argsList += @('--max-cases', $MaxCases)
}
if ($Cooldown -ge 0) {
    $argsList += @('--cooldown', $Cooldown)
}
if ($OutputPrefix) {
    $argsList += @('--output-prefix', $OutputPrefix)
}
if ($Yes) {
    $argsList += '--yes'
}

& $venvPython @argsList
exit $LASTEXITCODE
