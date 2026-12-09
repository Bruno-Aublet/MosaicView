# Compile MosaicViewThumbnails.dll (64 bits) et la copie dans bin\.
# Demande les Build Tools de Visual Studio avec « Developpement Desktop en C++ »,
# et Rust (rustup) pour les documents DjVu.
# Lancement : powershell -ExecutionPolicy Bypass -File thumbnail_provider\build.ps1

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vs = $null
if (Test-Path $vswhere) {
    $vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
}
if (-not $vs) {
    Write-Error 'Compilateur C++ introuvable : installer les Build Tools de Visual Studio.'
}
# Bibliotheque Rust des documents DjVu (djvu_cover\), liee a la DLL par
# CMake. Bibliotheque C de Microsoft integree comme celle de la DLL
# (crt-static), et memes protections (control-flow-guard). --locked : les
# versions de Cargo.lock, jamais d'autres
$cargo = Join-Path $env:USERPROFILE '.cargo\bin\cargo.exe'
if (-not (Test-Path $cargo)) {
    Write-Error 'Rust introuvable : installer rustup (https://rustup.rs).'
}
$env:RUSTFLAGS = '-C target-feature=+crt-static -C control-flow-guard'
& $cargo build --release --locked --manifest-path djvu_cover\Cargo.toml --target-dir build\djvu_cover
if ($LASTEXITCODE) { exit $LASTEXITCODE }

# CMake fourni avec les Build Tools ; le generateur Visual Studio trouve
# lui-meme le compilateur
$cmake = Join-Path $vs 'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'

& $cmake -S . -B build -G 'Visual Studio 17 2022' -A x64
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $cmake --build build --config Release
if ($LASTEXITCODE) { exit $LASTEXITCODE }

New-Item -ItemType Directory -Force bin | Out-Null
Copy-Item build\Release\MosaicViewThumbnails.dll bin\ -Force
"DLL compilee : $PSScriptRoot\bin\MosaicViewThumbnails.dll"
# DLL d'essai (exports de tests\), jamais livree : reste dans build\
"DLL d'essai : $PSScriptRoot\build\Release\MosaicViewThumbnailsTest.dll"
