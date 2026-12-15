param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
$previousPython = $env:LAUNCHER_PYTHON
Push-Location (Join-Path $PSScriptRoot '..')
try {
    if (Test-Path -LiteralPath $Python -PathType Leaf) {
        $Python = (Resolve-Path -LiteralPath $Python).ProviderPath
    }
    & $Python -m unittest discover -s tests -q
    if ($LASTEXITCODE) { throw 'Python tests failed.' }
    foreach ($test in Get-ChildItem -LiteralPath 'tests/integration' -Filter '*.py') {
        & $Python $test.FullName
        if ($LASTEXITCODE) { throw "Integration test failed: $($test.Name)" }
    }
    $env:LAUNCHER_PYTHON = $Python
    npm test --prefix tests/ui
    if ($LASTEXITCODE) { throw 'Browser tests failed.' }
    npm test --prefix skin-service
    if ($LASTEXITCODE) { throw 'Skin service tests failed.' }
} finally {
    $env:LAUNCHER_PYTHON = $previousPython
    Pop-Location
}
