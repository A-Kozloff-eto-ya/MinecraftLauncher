[CmdletBinding()]
param(
    [string]$Python = 'python',
    [Parameter(Mandatory)]
    [string]$Compiler,
    [string]$OutputDirectory,
    [string]$BuildDirectory
)

$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$compilerExe = (Get-Command $Compiler -CommandType Application).Source
$buildDir = if ($BuildDirectory) { $BuildDirectory } else { Join-Path $project 'build\installer' }
if (!$OutputDirectory) {
    $OutputDirectory = Join-Path $project 'dist\installer'
}

$architecture = & $Python -c 'import platform; print(platform.machine().lower())'
if ($LASTEXITCODE -ne 0 -or $architecture -ne 'amd64') {
    throw 'Build the installer with 64-bit x86 Python.'
}

New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$OutputDirectory = (Resolve-Path -LiteralPath $OutputDirectory).Path
$distDir = Join-Path $buildDir 'dist'
& $Python -m PyInstaller --noconfirm --distpath $distDir --workpath $buildDir (Join-Path $PSScriptRoot 'launcher.spec')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }

$appFiles = Join-Path $distDir 'MinecraftLauncher'
& $compilerExe /Q "/DAppFiles=$appFiles" "/O$OutputDirectory" (Join-Path $PSScriptRoot 'setup.iss')
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed.' }
