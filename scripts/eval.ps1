param(
    [ValidateSet('mock', 'gemini')]
    [string]$Mode = 'mock',
    [ValidateSet('all', 'standard', 'injection')]
    [string]$Suite = 'all',
    [ValidateSet('all', 'static', 'final')]
    [string]$Stage = 'all',
    [int]$MaxCases = 0,
    [double]$Cooldown = -1,
    [string]$OutputPrefix = '',
    [string]$Compare = '',
    [switch]$Quick,
    [switch]$Yes
)

$repoRoot = Split-Path -Parent $PSScriptRoot
$cacheTmp = Join-Path $repoRoot '.cache\tmp'
New-Item -ItemType Directory -Force -Path $cacheTmp | Out-Null
$env:TMP = $cacheTmp
$env:TEMP = $cacheTmp

$venvPython = Join-Path $repoRoot 'backend\.venv\Scripts\python.exe'
$evalScript = Join-Path $repoRoot 'evals\run_eval.py'

$argsList = @($evalScript, '--mode', $Mode, '--suite', $Suite, '--stage', $Stage)
if ($MaxCases -gt 0) {
    $argsList += @('--max-cases', $MaxCases)
}
if ($Cooldown -ge 0) {
    $argsList += @('--cooldown', $Cooldown)
}
if ($OutputPrefix) {
    $argsList += @('--output-prefix', $OutputPrefix)
}
if ($Compare) {
    $argsList += @('--compare', $Compare)
}
if ($Quick) {
    $argsList += '--quick'
}
if ($Yes) {
    $argsList += '--yes'
}

& $venvPython @argsList
exit $LASTEXITCODE
