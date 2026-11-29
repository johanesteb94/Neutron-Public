<#
Deja Neutron (el orquestador) listo en ESTE equipo. Se puede correr las veces que haga
falta: lo que ya está bien no se toca (unos 5 s si todo está bien). Neutron.bat lo
corre en cada arranque con -Silencioso: solo muestra lo que arregla o lo que falta.

  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -DescargarModelos
#>
#   -SinClaude: no toca la configuración de Claude Code (para probar una copia sin pisar la instalada)
param([switch]$DescargarModelos, [switch]$Silencioso, [switch]$SinClaude)

$ErrorActionPreference = "Stop"
$raiz = Split-Path $PSScriptRoot -Parent
Set-Location $raiz
# El PATH del registro, no el de la ventana: si Node u OpenCode se instalaron con la
# ventana ya abierta, esta no los ve y el setup creería que faltan.
$env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
function Paso($t) { if (-not $Silencioso) { Write-Host "`n== $t" -ForegroundColor Cyan } }
function AlDia($t = "al día") { if (-not $Silencioso) { Write-Host "  $t" } }
function Aviso($t) { Write-Host "  ! $t" -ForegroundColor Yellow }
# Corre un .exe solo para saber si funciona. En PowerShell 5.1, con "Stop", lo
# que el .exe escribe en stderr es un error fatal aunque se redirija.
function Funciona([scriptblock]$cmd) {
    $ErrorActionPreference = "Continue"
    & $cmd *> $null
    return ($LASTEXITCODE -eq 0)
}

# Entornos que viajan en la USB. Un .venv apunta al Python del equipo donde se creó (pyvenv.cfg,
# «home»): en otro equipo no arranca. Borrarlo falla si algo lo tiene abierto (un .pyd cargado no se
# puede borrar: pasó el 2026-10-28 con el MCP que abrió Claude Code, y quedó a medio borrar) y al
# volver habría que rehacerlo. Por eso se aparta como .venv-<equipo> y, si ya hay uno apartado que
# sirve en este equipo, se usa ese: ir y volver entre dos equipos no reinstala nada.
function PythonDe($dir) {
    $cfg = Join-Path $dir "pyvenv.cfg"
    if (-not (Test-Path $cfg)) { return $null }
    $m = Select-String -Path $cfg -Pattern '^\s*home\s*=\s*(.+?)\s*$' | Select-Object -First 1
    if ($m) { return $m.Matches[0].Groups[1].Value } else { return $null }
}
function SirveAqui($dir) { $h = PythonDe $dir; return [bool]($h -and (Test-Path (Join-Path $h "python.exe"))) }
function EquipoDe($dir) {  # lo anota este setup en cada entorno; uno sin marca es de antes
    $marca = Join-Path $dir "equipo-neutron.txt"
    if (Test-Path $marca) { return (Get-Content $marca -TotalCount 1).Trim() }
    return "otro-equipo"
}
function DetenerQuienLoUsa($dir) {
    # Los procesos que corren con el Python de ese entorno (el MCP de una ventana de Claude Code, un
    # panel viejo) y el intérprete que lanzan: mientras vivan, Windows no deja mover ni borrar.
    $base = (Resolve-Path $dir).Path.TrimEnd('\') + '\'
    $todos = @(Get-CimInstance Win32_Process)
    $suyos = @($todos | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($base, [StringComparison]::OrdinalIgnoreCase) })
    $ids = @($suyos | ForEach-Object { $_.ProcessId })
    $suyos += @($todos | Where-Object { ($ids -contains $_.ParentProcessId) -and $_.Name -like "python*" })
    foreach ($p in $suyos) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
    if ($suyos.Count) {
        Write-Host "  cerré $($suyos.Count) proceso(s) de Neutron que usaban ese entorno (en Claude Code: /mcp y reconectar)"
        Start-Sleep -Seconds 2
    }
}
function Apartar($dir, $nombre) {
    # Moverlo a un lado es instantáneo y no deja nada a medias; borrarlo queda para cuando nadie lo use.
    DetenerQuienLoUsa $dir
    $padre = Split-Path (Resolve-Path $dir).Path -Parent
    if (Test-Path (Join-Path $padre $nombre)) { $nombre += "-" + (Get-Date -Format "yyyyMMdd-HHmmss") }
    try { Rename-Item $dir $nombre -ErrorAction Stop }
    catch { throw "No pude apartar $dir ($($_.Exception.Message)). Cierra Neutron y las ventanas de Claude Code y vuelve a abrir Neutron.bat." }
    return $nombre
}
function BorrarApartados($padre) {  # lo roto que se apartó; si algo aún lo tiene abierto, al próximo arranque
    Get-ChildItem $padre -Directory -Force -Filter ".venv-roto*" -ErrorAction SilentlyContinue |
        ForEach-Object { try { Remove-Item $_.FullName -Recurse -Force -ErrorAction Stop } catch { } }
}

# 1. Python 3.12 y el entorno del puente
Paso "Entorno de Python"
$py = ".venv\Scripts\python.exe"
if ((Test-Path .venv) -and -not (SirveAqui .venv)) {
    $origen = EquipoDe .venv
    $guardado = Apartar .venv ".venv-$origen"
    $de = if ($origen -eq "otro-equipo") { "de otro equipo" } else { "de $origen" }
    Write-Host "  llegó el entorno ${de}: quedó guardado en $guardado, para cuando vuelvas allá"
}
if (-not (Test-Path .venv)) {
    $propio = Get-ChildItem -Directory -Force -Filter ".venv-*" | Where-Object { $_.Name -notlike ".venv-roto*" -and (SirveAqui $_.FullName) } |
        Select-Object -First 1
    if ($propio) { Rename-Item $propio.FullName ".venv"; Write-Host "  de vuelta al entorno de este equipo ($($propio.Name))" }
}
$sano = $false
if (Test-Path $py) { $sano = Funciona { & $py -c "import mcp, fastapi, yaml, psutil, truststore, webview" } }
# El Python del .venv funciona pero falta alguna dependencia nueva: instalarla, sin rehacer el entorno.
if (-not $sano -and (Test-Path $py) -and (Funciona { & $py -c "import sys" })) {
    if (Get-Command uv -ErrorAction SilentlyContinue) { uv pip install -q -p .venv -r requirements.txt }
    else { & $py -m pip install -q -r requirements.txt }
    $sano = Funciona { & $py -c "import mcp, fastapi, yaml, psutil, truststore, webview" }
    if ($sano) { Write-Host "  dependencias nuevas instaladas" }
}
if (-not $sano) {
    if (Test-Path .venv) { $null = Apartar .venv ".venv-roto" }   # de este equipo, pero su Python ya no arranca
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        uv venv -q -p 3.12 .venv; uv pip install -q -p .venv -r requirements.txt
    } else {
        if (-not (Funciona { py -3.12 --version })) { throw "Falta Python 3.12: instálalo desde python.org (marca 'py launcher') y repite." }
        py -3.12 -m venv .venv; & $py -m pip install -q -r requirements.txt
    }
    Write-Host "  entorno creado"
} else { AlDia }
# Requisitos al día aunque el entorno arranque: uno de este equipo recuperado, o código nuevo traído del otro
# equipo, no tiene lo que se agregó después (2026-11-05: llegó Playwright y el .venv de la oficina no lo tenía).
# La huella de requirements.txt queda anotada en el .venv; si cambia, se instala lo que falte.
$huella = (Get-FileHash requirements.txt -Algorithm SHA256).Hash
$anotada = if (Test-Path .venv\requisitos-neutron.txt) { (Get-Content .venv\requisitos-neutron.txt -Raw).Trim() } else { "" }
if ($huella -ne $anotada) {
    if (Get-Command uv -ErrorAction SilentlyContinue) { uv pip install -q -p .venv -r requirements.txt }
    else { & $py -m pip install -q -r requirements.txt }
    if ($LASTEXITCODE -eq 0) {
        Set-Content .venv\requisitos-neutron.txt $huella -Encoding ascii
        if ($anotada) { Write-Host "  requisitos nuevos instalados" }
    } else { Aviso "no se pudieron instalar los requisitos nuevos (requirements.txt); se reintenta al próximo arranque" }
}
if ((EquipoDe .venv) -ne $env:COMPUTERNAME) { Set-Content .venv\equipo-neutron.txt $env:COMPUTERNAME -Encoding ascii }
BorrarApartados $raiz

# 2. Llaves
Paso "Llaves (.env)"
if (-not (Test-Path .env)) {
    if (Test-Path .env.ejemplo) { Copy-Item .env.ejemplo .env }
    else { Set-Content .env "# Tus llaves (opcionales). Ponlas desde el panel: Doctor, Tus llaves." -Encoding ascii }
    Write-Host "  .env creado. Las llaves son opcionales: sin ellas funciona con lo gratuito; se ponen en el panel (Doctor, Tus llaves)."
}
if (-not (Select-String -Path .env -Pattern '^OPENCODE_SERVER_PASSWORD=.+' -Quiet)) {
    $clave = & $py -c "import secrets;print(secrets.token_urlsafe(24))"
    $envTxt = Get-Content .env | Where-Object { $_ -notmatch '^OPENCODE_SERVER_PASSWORD=' }
    Set-Content .env ($envTxt + "OPENCODE_SERVER_PASSWORD=$clave") -Encoding utf8
    Write-Host "  contraseña de opencode serve generada"
} else { AlDia }

# 3. OpenCode
Paso "OpenCode"
if (-not (Get-Command opencode -ErrorAction SilentlyContinue)) {
    if (Get-Command npm -ErrorAction SilentlyContinue) {
        # npm escribe avisos en stderr aunque instale bien: que no tumben el script.
        if (Funciona { npm install -g opencode-ai }) { Write-Host "  instalado: $(opencode --version)" }
        else { Aviso "npm no pudo instalar opencode-ai. Prueba a mano: npm install -g opencode-ai" }
    } else { Aviso "Falta Node.js (nodejs.org) para instalar OpenCode. Sin él no hay ejecutor de código." }
} else { AlDia "$(opencode --version)" }

# 4. Ollama y el modelo de resúmenes
Paso "Ollama"
# Los modelos se leen de la API y no con "ollama list": si Ollama no estaba
# abierto, ese comando lo arranca, el servidor hereda la salida y el script
# se queda esperando para siempre.
function ModelosOllama {
    try { (Invoke-RestMethod http://127.0.0.1:11434/api/tags -TimeoutSec 5).models.name -join "`n" } catch { $null }
}
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    $modelos = ModelosOllama
    if ($null -eq $modelos) {
        Start-Process ollama -ArgumentList serve -WindowStyle Hidden
        for ($i = 0; $i -lt 20 -and $null -eq $modelos; $i++) { Start-Sleep 1; $modelos = ModelosOllama }
    }
    if ($null -eq $modelos) { Aviso "Ollama no responde en 127.0.0.1:11434. Ábrelo y repite." }
    # (?m)^ : el nombre exacto al inicio de la línea. Sin eso, «andreymaznyak/qwen2.5-coder-32k:14b»
    # (otro modelo) pasaba por el nuestro (2026-10-23).
    elseif ($modelos -match '(?m)^qwen2\.5-coder-32k(:|$)') { AlDia }
    elseif ($modelos -notmatch '(?m)^qwen2\.5-coder:7b' -and -not $DescargarModelos) {
        # Ollama es el último recurso (resúmenes de proyectos solo_local): no insistir en cada arranque.
        if (-not $Silencioso) { Aviso "Falta qwen2.5-coder:7b (4,7 GB), solo para resúmenes locales. Repite con -DescargarModelos." }
    } else {
        if ($modelos -notmatch '(?m)^qwen2\.5-coder:7b') { ollama pull qwen2.5-coder:7b }
        ollama create qwen2.5-coder-32k -f opencode\qwen-coder-32k.Modelfile | Out-Null
        Write-Host "  qwen2.5-coder-32k creado (contexto 32k)"
    }
} elseif (-not $Silencioso) { Aviso "Ollama no está instalado (ollama.com): sin resúmenes locales (opcional)." }

# 5. Sandbox de pruebas
Paso "Sandbox"
$sandboxPy = "sandbox\.venv\Scripts\python.exe"
$hecho = $false
if (-not (Test-Path sandbox\.git)) {
    Copy-Item plantillas\sandbox sandbox -Recurse -Force
    Push-Location sandbox
    git init -q -b main; git -c core.autocrlf=false add -A; git -c user.name=Neutron -c user.email=neutron@localhost commit -q -m "Sandbox inicial"
    Pop-Location
    Write-Host "  creado en sandbox\"; $hecho = $true
}
if (-not ((Test-Path $sandboxPy) -and (Funciona { & $sandboxPy -c "import pytest" }))) {
    if (Test-Path sandbox\.venv) { $null = Apartar sandbox\.venv ".venv-roto" }   # de otro equipo (es pequeño: se rehace)
    BorrarApartados sandbox
    if (Get-Command uv -ErrorAction SilentlyContinue) { uv venv -q -p 3.12 sandbox\.venv; uv pip install -q -p sandbox\.venv pytest }
    else { py -3.12 -m venv sandbox\.venv; & $sandboxPy -m pip install -q pytest }
    Write-Host "  entorno del sandbox creado"; $hecho = $true
}
if (-not $hecho) { AlDia }

# 6. Claude Code: skill y servidor MCP
Paso "Claude Code"
if ($SinClaude) { AlDia "omitido (-SinClaude)" }
else { & $py scripts\instalar_claude.py | Where-Object { -not $Silencioso -or $_ -notmatch 'al día' } }

if (-not $Silencioso) { Write-Host "`nListo. Arranca con Neutron.bat" -ForegroundColor Green }
