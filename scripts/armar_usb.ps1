# Arma «Neutron para llevar»: el instalador y el código de Neutron, listos para la memoria USB.
# Uso:  powershell -ExecutionPolicy Bypass -File scripts\armar_usb.ps1 [-Destino <carpeta>] [-Construir [-SinVideo]]
#   -Destino   dónde dejarlo (por omisión, Neutron-USB junto a esta copia de Neutron).
#   -Construir arma primero un instalador nuevo con scripts\instalador.ps1 (con HVE; si no lo encuentra, se detiene:
#              -SinVideo lo arma sin video local a propósito).
# Estructura:  Neutron para llevar\1 - Instalar Neutron   (NeutronSetup-*.exe + LEEME)
#              Neutron para llevar\2 - Codigo de Neutron  (Neutron-codigo-<fecha>-<commit>.bundle + LEEME)
# No copia llaves ni datos: eso viaja por OneDrive. Sin administrador.
param([string]$Destino = "", [switch]$Construir, [switch]$SinVideo)
$ErrorActionPreference = "Stop"
$raiz = Split-Path $PSScriptRoot -Parent

if ($Construir) {
    $extra = @(); if ($SinVideo) { $extra += "-SinVideo" }
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "instalador.ps1") @extra
    if ($LASTEXITCODE -ne 0) { throw "No se pudo armar el instalador." }
}
$instalador = Get-ChildItem (Join-Path $raiz "dist\entregas") -Filter "NeutronSetup-*.exe" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime | Select-Object -Last 1
if (-not $instalador) { throw "No hay instalador en dist\entregas: corre este script con -Construir." }

if (-not $Destino) { $Destino = Join-Path (Split-Path $raiz -Parent) "Neutron-USB" }
$carpeta = Join-Path $Destino "Neutron para llevar"
$inst = Join-Path $carpeta "1 - Instalar Neutron"
$cod = Join-Path $carpeta "2 - Codigo de Neutron"
New-Item -ItemType Directory -Force -Path $inst, $cod | Out-Null
# Lo de la versión anterior (estructura vieja sin subcarpetas) se quita para no confundir.
Get-ChildItem $carpeta -File -Filter "NeutronSetup-*.exe" | Remove-Item -Force
Get-ChildItem $carpeta -File -Filter "LEEME - instalar*" | Remove-Item -Force
# 1) El programa: solo el instalador más reciente.
Get-ChildItem $inst -Filter "NeutronSetup-*.exe" | Where-Object Name -ne $instalador.Name | Remove-Item -Force
Copy-Item $instalador.FullName (Join-Path $inst $instalador.Name) -Force
Copy-Item (Join-Path $raiz "docs\Guia de Neutron.html") (Join-Path $inst "Guia de Neutron.html") -Force
Copy-Item (Join-Path $PSScriptRoot "LEEME-otro-equipo.txt") (Join-Path $inst "LEEME - instalar en otro equipo.txt") -Force

# 2) El código: un .zip con la carpeta lista para usar (se descomprime y se abre Neutron.bat; no hay que saber git).
#    Lleva el historial (.git) para que Claude u OpenCode sigan allá. NO lleva lo de cada equipo (.venv, cachés,
#    worktrees, datos, builds) ni las llaves (.env) ni equipo.yaml: eso viaja por OneDrive o es de cada equipo.
$ErrorActionPreference = "Continue"
$commit = (& git -C $raiz rev-parse --short HEAD 2>$null)
$ErrorActionPreference = "Stop"
if (-not $commit) { $commit = "sin-commit" }
$fecha = Get-Date -Format "yyyy-MM-dd"
$zip = Join-Path $cod "Neutron-codigo-$fecha-$commit.zip"
Get-ChildItem $cod -File | Where-Object { $_.Name -like "Neutron-codigo-*" -and $_.FullName -ne $zip } | Remove-Item -Force
$tmp = Join-Path $env:TEMP ("neutron-codigo-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$carpetaCodigo = Join-Path $tmp "Orquestador Ia"
$fuera = @(".venv", ".venv-*", "cache-uv", "worktrees", "datos", "dist", "build", "app", "releases", "__pycache__",
           ".pytest_cache", ".neutron", "node_modules")
& robocopy $raiz $carpetaCodigo /E /XD @fuera /XF ".env" "equipo.yaml" "equipo.yaml.antes-*" "*.pyc" /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "No se pudo preparar la copia del código (robocopy $LASTEXITCODE)." }
if (Test-Path (Join-Path $carpetaCodigo ".env")) { throw "La copia del código traía .env: no se arma el zip." }
if (Test-Path $zip) { Remove-Item $zip -Force }
# Compress-Archive se salta las carpetas ocultas (.git): se usa el compresor de .NET, que las incluye.
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($carpetaCodigo, $zip, [System.IO.Compression.CompressionLevel]::Optimal, $true)
Remove-Item $tmp -Recurse -Force
Copy-Item (Join-Path $PSScriptRoot "LEEME-desarrollo.txt") (Join-Path $cod "LEEME - codigo de Neutron.txt") -Force

$version = Get-Content (Join-Path $raiz "dist\Neutron\VERSION.txt") -ErrorAction SilentlyContinue
Set-Content -Path (Join-Path $carpeta "VERSION.txt") -Encoding UTF8 -Value @(
    "Programa (instalador): $version", "Codigo (main): $commit · $fecha")
# El .bat para guardar en la memoria va AFUERA de lo que se copia (allá no serviría).
Copy-Item (Join-Path $PSScriptRoot "Guardar en mi memoria.bat") (Join-Path $Destino "Guardar en mi memoria.bat") -Force

$mb = [math]::Round(((Get-ChildItem $carpeta -Recurse -File | Measure-Object Length -Sum).Sum) / 1MB)
Write-Host ""
Write-Host "  Listo: $carpeta ($mb MB)"
Write-Host "  Programa: $($instalador.Name) · versión $version"
Write-Host "  Código:   $(Split-Path $zip -Leaf)"
Write-Host "  Para guardarlo en tu memoria: doble clic en «Guardar en mi memoria.bat» de $Destino"
