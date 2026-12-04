$ErrorActionPreference = 'Continue'

$repoRoot = Split-Path -Parent $PSScriptRoot
$cacheTmp = Join-Path $repoRoot '.cache\tmp'
New-Item -ItemType Directory -Force -Path $cacheTmp | Out-Null
$env:TMP = $cacheTmp
$env:TEMP = $cacheTmp

$results = @()
$overallExit = 0

function Invoke-CheckStep {
    param(
        [string]$Name,
        [string]$WorkingDir,
        [scriptblock]$Command
    )

    Write-Host "`n=== $Name ===" -ForegroundColor Cyan
    Push-Location $WorkingDir
    try {
        & $Command
        $exitCode = $LASTEXITCODE
    }
    catch {
        Write-Host $_ -ForegroundColor Red
        $exitCode = 1
    }
    finally {
        Pop-Location
    }

    $passed = ($exitCode -eq 0)
    if (-not $passed) {
        $script:overallExit = 1
    }

    $script:results += [PSCustomObject]@{
        Step   = $Name
        Status = if ($passed) { 'PASS' } else { 'FAIL' }
        Exit   = $exitCode
    }
}

$backendDir = Join-Path $repoRoot 'backend'
$frontendDir = Join-Path $repoRoot 'frontend'
$venvPython = Join-Path $backendDir '.venv\Scripts\python.exe'

Invoke-CheckStep -Name 'Backend pytest' -WorkingDir $backendDir -Command {
    & $venvPython -m pytest -v
}

Invoke-CheckStep -Name 'Frontend Vitest' -WorkingDir $frontendDir -Command {
    npm test
}

Invoke-CheckStep -Name 'Frontend Lint (oxlint)' -WorkingDir $frontendDir -Command {
    npm run lint
}

Invoke-CheckStep -Name 'Frontend Build (vite)' -WorkingDir $frontendDir -Command {
    npm run build
}

Write-Host "`n=== Summary ===" -ForegroundColor Cyan
$results | Format-Table -AutoSize

if ($overallExit -ne 0) {
    Write-Host "One or more checks failed." -ForegroundColor Red
} else {
    Write-Host "All checks passed." -ForegroundColor Green
}

exit $overallExit
