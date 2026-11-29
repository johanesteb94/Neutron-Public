<#
Arma el instalador de Neutron: dist\entregas\NeutronSetup-<versión>.exe (el dueño, 2026-11-07: «un .exe de verdad»).

  powershell -ExecutionPolicy Bypass -File scripts\instalador.ps1

1. construir_app.ps1 -Repartir arma dist\Neutron (sin nada personal) y prueba que sirve el panel.
2. Se anota la versión (fecha y commit) en dist\Neutron\VERSION.txt.
3. Inno Setup (ISCC) compila scripts\neutron.iss. Sin Inno Setup: winget install --id JRSoftware.InnoSetup -e --scope user

Instalar: doble clic en NeutronSetup-<versión>.exe en cada equipo (no pide administrador). La primera vez que se
abre trae de OneDrive («Neutron memorias») las llaves, las memorias, el tablero y el historial (puente\nube.py).
Actualizar: el instalador nuevo encima; conserva datos, proyectos.yaml, .env y equipo.yaml.
#>
param([switch]$SinVideo)
$ErrorActionPreference = "Stop"
$raiz = Split-Path $PSScriptRoot -Parent
Set-Location $raiz

# Dónde está HVE, el video local (2026-11-17: en la oficina no estaba junto al código y el instalador salió sin video).
# Se busca, en orden: lo que diga equipo.yaml (video_local.hve), junto a la carpeta del código, y el que trae el Neutron
# ya instalado en este equipo (su carpeta la anota el desinstalador de Inno Setup). Gana el primero completo (con su
# npm ci hecho). Se busca ANTES de compilar: si falta, se avisa en un segundo y no tras varios minutos.
$candidatos = @()
$equipo = Join-Path $raiz "equipo.yaml"
if (Test-Path $equipo) {
    $m = Select-String -Path $equipo -Pattern '^\s+hve:\s*(.+?)\s*$' | Select-Object -First 1
    if ($m) { $candidatos += $m.Matches[0].Groups[1].Value.Trim('"', "'") }
}
$candidatos += Join-Path (Split-Path $raiz -Parent) "herramientas\hve"
foreach ($clave in @("HKCU:", "HKLM:")) {
    $reg = Get-ItemProperty "$clave\Software\Microsoft\Windows\CurrentVersion\Uninstall\{A3E1C7B2-5D44-4F0E-9B61-7C2D8E3F4A10}_is1" -ErrorAction SilentlyContinue
    if ($reg -and $reg.InstallLocation) { $candidatos += Join-Path $reg.InstallLocation "herramientas\hve" }
}
# Sin Join-Path: con una unidad que no está conectada (la memoria E:) Join-Path se cae en vez de decir «no está».
$hve = $candidatos | Where-Object { $_ -and (Test-Path -LiteralPath ($_.TrimEnd('\', '/') + "\skills\code-based-films\engine\node_modules") -ErrorAction SilentlyContinue) } |
    Select-Object -First 1
if (-not $hve -and -not $SinVideo) {
    throw ("No encontré HVE completo (con node_modules) en: " + ($candidatos -join " · ") +
           ". Ponlo en una de esas carpetas, o corre con -SinVideo para armar el instalador sin video local.")
}

& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "construir_app.ps1") -Repartir
if ($LASTEXITCODE -ne 0) { throw "No se pudo armar dist\Neutron: mira el mensaje de arriba." }

$commit = ""
if (Get-Command git -ErrorAction SilentlyContinue) {
    $ErrorActionPreference = "Continue"
    $commit = (& git rev-parse --short HEAD 2>$null)
    $ErrorActionPreference = "Stop"
}
$version = Get-Date -Format "yyyy.MM.dd"
[System.IO.File]::WriteAllText((Join-Path $raiz "dist\Neutron\VERSION.txt"), "$version $commit`n")

# Las herramientas viajan DENTRO del instalador (el dueño, 2026-11-17: un solo ejecutable completo; copiar muchos
# archivos por OneDrive puede parecerle actividad rara al antivirus). HVE sin sus renders ni su .git.
if ($hve) {
    $destinoHve = Join-Path $raiz "dist\Neutron\herramientas\hve"
    $ErrorActionPreference = "Continue"
    & robocopy $hve $destinoHve /MIR /R:1 /W:1 /NFL /NDL /NJH /NJS /NP /XD out .git /XF "hello*.png" | Out-Null
    $ErrorActionPreference = "Stop"
    Write-Host "  HVE (video local) va dentro del instalador (desde $hve)"
} else { Write-Host "  Sin HVE (-SinVideo): el instalador sale sin video local" }

$iscc = @(
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $iscc) { throw "Falta Inno Setup: winget install --id JRSoftware.InnoSetup -e --scope user" }
$ErrorActionPreference = "Continue"   # ISCC escribe su avance en stderr
& $iscc /Q "/DVersion=$version" (Join-Path $PSScriptRoot "neutron.iss")
$codigo = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($codigo -ne 0) { throw "Inno Setup no pudo generar el instalador." }
$salida = Join-Path $raiz "dist\entregas\NeutronSetup-$version.exe"
# Una copia en OneDrive («Neutron memorias\instalador») para instalar o actualizar en el otro equipo sin memoria USB.
# Un solo archivo; quedan los dos más recientes.
$bases = @($env:OneDriveCommercial, $env:OneDrive, $env:OneDriveConsumer) + @(Get-ChildItem $env:USERPROFILE -Directory -Filter "OneDrive*" -ErrorAction SilentlyContinue | ForEach-Object FullName)
$memorias = $bases | Where-Object { $_ -and (Test-Path (Join-Path $_ "Neutron memorias")) } | Select-Object -First 1
if ($memorias) {
    $carpetaOD = Join-Path $memorias "Neutron memorias\instalador"
    New-Item -ItemType Directory -Force -Path $carpetaOD | Out-Null
    Copy-Item $salida (Join-Path $carpetaOD (Split-Path $salida -Leaf)) -Force
    Copy-Item (Join-Path $raiz "docs\Guia de Neutron.html") (Join-Path $carpetaOD "Guia de Neutron.html") -Force
    Get-ChildItem $carpetaOD -Filter "NeutronSetup-*.exe" | Sort-Object LastWriteTime -Descending | Select-Object -Skip 2 | Remove-Item -Force -ErrorAction SilentlyContinue
    Write-Host "  Copia en OneDrive: $carpetaOD"
}
Write-Host ""
Write-Host "  Listo: $salida"
Write-Host "  Llévalo al otro equipo (el disco portátil sirve) y ábrelo: no pide administrador."
