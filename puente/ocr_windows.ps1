# OCR de Windows (Windows.Media.Ocr) para Neutron: lee una imagen y devuelve JSON con cada línea y su caja.
# Sin instalar nada: usa el motor de OCR que trae Windows 10/11 y los idiomas instalados en el equipo.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File ocr_windows.ps1 -Imagen <ruta> [-Idioma es]
# Salida (stdout, UTF-8): {"idioma": "es-ES", "ancho": n, "alto": n, "lineas": [{"texto": "...", "x": n, "y": n, "w": n, "h": n}]}
# o {"error": "..."}. Solo lee la imagen: no escribe nada ni usa la red.
param(
    [Parameter(Mandatory = $true)][string]$Imagen,
    [string]$Idioma = ""
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Salir($objeto) {
    $objeto | ConvertTo-Json -Depth 5 -Compress
    exit 0
}

try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
    $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
    $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
    $null = [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]

    $metodo = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq "IAsyncOperation``1" } | Select-Object -First 1
    function Esperar($operacion, [Type]$tipo) {
        $tarea = $metodo.MakeGenericMethod($tipo).Invoke($null, @($operacion))
        $null = $tarea.Wait(60000)
        return $tarea.Result
    }

    $ruta = (Resolve-Path -LiteralPath $Imagen).Path
    $archivo = Esperar ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ruta)) ([Windows.Storage.StorageFile])
    $flujo = Esperar ($archivo.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decodificador = Esperar ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($flujo)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Esperar ($decodificador.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])

    $motor = $null
    if ($Idioma) {
        $lengua = New-Object Windows.Globalization.Language $Idioma
        if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lengua)) {
            $motor = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lengua)
        }
    }
    if ($null -eq $motor) { $motor = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
    if ($null -eq $motor) {
        $disponibles = ([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object { $_.LanguageTag }) -join ", "
        Salir @{ error = "Windows no tiene un idioma de OCR instalado (disponibles: $disponibles)" }
    }
    $resultado = Esperar ($motor.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

    $lineas = @()
    foreach ($linea in $resultado.Lines) {
        $x1 = [double]::MaxValue; $y1 = [double]::MaxValue; $x2 = 0; $y2 = 0
        foreach ($palabra in $linea.Words) {
            $r = $palabra.BoundingRect
            if ($r.X -lt $x1) { $x1 = $r.X }; if ($r.Y -lt $y1) { $y1 = $r.Y }
            if ($r.X + $r.Width -gt $x2) { $x2 = $r.X + $r.Width }; if ($r.Y + $r.Height -gt $y2) { $y2 = $r.Y + $r.Height }
        }
        $lineas += @{ texto = $linea.Text; x = [int]$x1; y = [int]$y1; w = [int]($x2 - $x1); h = [int]($y2 - $y1) }
    }
    $flujo.Dispose()
    Salir @{ idioma = $motor.RecognizerLanguage.LanguageTag; ancho = $bitmap.PixelWidth; alto = $bitmap.PixelHeight; lineas = $lineas }
}
catch {
    Salir @{ error = "$($_.Exception.Message)" }
}
