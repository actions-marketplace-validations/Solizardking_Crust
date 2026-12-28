param(
    [switch]$SkipProofBuild
)

$ErrorActionPreference = 'Stop'

$PackageRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$RepoRoot = (Resolve-Path (Join-Path $PackageRoot '..\..')).Path
$Python = Join-Path $RepoRoot '.venv\Scripts\python.exe'
$Crust = Join-Path $RepoRoot 'crust'
$Node = (Get-Command node -ErrorAction Stop).Source

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Pinned repository-local Python environment is missing: $Python"
}
if (-not (Test-Path -LiteralPath $Crust -PathType Leaf)) {
    throw "Crust CLI entry point is missing: $Crust"
}

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )
    Write-Host "`n=== $Label ===" -ForegroundColor Cyan
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with exit code $LASTEXITCODE"
    }
}

Push-Location $RepoRoot
try {
    $Source = Join-Path $PackageRoot 'stake_plan.crust'
    $ProofDir = Join-Path $PackageRoot 'proof-build'
    $ProofReceipt = Join-Path $ProofDir 'defai05_stake_plan.proof.json'
    $Replay = Join-Path $PackageRoot 'scripts\replay-proof.py'
    $LiteSvmReplay = Join-Path $PackageRoot 'scripts\replay_litesvm.py'
    $EvidenceBuilder = Join-Path $PackageRoot 'scripts\build_evidence_record.py'
    $HashScript = Join-Path $PackageRoot 'scripts\make-hashes.py'
    $MakeExample = Join-Path $PackageRoot 'scripts\create-example.cjs'
    $TestFiles = @(Get-ChildItem -LiteralPath (Join-Path $PackageRoot 'test') -Filter '*.test.cjs' -File | Sort-Object Name | ForEach-Object { $_.FullName })

    if ($TestFiles.Count -lt 1) { throw 'No test files were found.' }

    Invoke-Checked 'Generate deterministic example plan' $Node @($MakeExample)
    Invoke-Checked 'Crust source check' $Python @($Crust, 'check', $Source)

    if (-not $SkipProofBuild) {
        Invoke-Checked 'Build and prove the Crust model' $Python @($Crust, 'program', $Source, '--out-dir', $ProofDir)
    }

    Invoke-Checked 'Replay saved proof receipt' $Python @($Replay)
    Invoke-Checked 'Crust CLI receipt comparison' $Python @($Crust, 'program', $Source, '--receipt', $ProofReceipt)
    $env:PYTHONPATH = Join-Path $RepoRoot 'sdk\python'
    Invoke-Checked 'Run local LiteSVM replay' $Python @($LiteSvmReplay)
    Invoke-Checked 'Check Python evidence scripts compile' $Python @('-m', 'py_compile', $Replay, $LiteSvmReplay, $EvidenceBuilder, $HashScript)
    Invoke-Checked 'Generate SHA-256 manifest' $Python @($HashScript)
    Invoke-Checked 'Run Node test suite' $Node (@('--test') + $TestFiles)
    Invoke-Checked 'Verify SHA-256 manifest' $Python @($HashScript, '--check')
    Invoke-Checked 'Build repository evidence record' $Python @($EvidenceBuilder)
    Invoke-Checked 'Validate repository evidence record' $Python @((Join-Path $RepoRoot 'scripts\check_evidence.py'), (Join-Path $RepoRoot 'evidence\records\defai05-offline-devnet-studio.json'))

    Write-Host "`nALL LOCAL DEFAI-05 CHECKS PASSED" -ForegroundColor Green
    Write-Host 'No network, wallet, signing or broadcasting action was performed.'
}
finally {
    Pop-Location
}
