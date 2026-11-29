<#
Carga el .env del orquestador en la sesión actual y apunta OpenCode a la
configuración del repo. Lo usan los demás scripts; también sirve a mano:

  . .\scripts\entorno.ps1
#>

$raiz = Split-Path $PSScriptRoot -Parent
$archivoEnv = Join-Path $raiz ".env"
if (-not (Test-Path $archivoEnv)) {
    throw "Falta $archivoEnv. Copia .env.ejemplo a .env y pega tus llaves."
}
foreach ($linea in Get-Content $archivoEnv -Encoding UTF8) {
    if ($linea -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim().Trim('"'), "Process")
    }
}
$env:OPENCODE_CONFIG = Join-Path $raiz "opencode\opencode.json"
