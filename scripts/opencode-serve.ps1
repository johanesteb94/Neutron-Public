<#
Levanta OpenCode como servidor, solo en este equipo y con contraseña.

  .\scripts\opencode-serve.ps1            # puerto 4096
  .\scripts\opencode-serve.ps1 -Puerto 4097
#>
param([int]$Puerto = 4096)

. (Join-Path $PSScriptRoot "entorno.ps1")
if (-not $env:OPENCODE_SERVER_PASSWORD) { throw "Falta OPENCODE_SERVER_PASSWORD en .env." }
opencode serve --port $Puerto --hostname 127.0.0.1
