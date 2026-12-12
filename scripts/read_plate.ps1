# Windows PowerShell 5.1. Run once per image. Output is an unreviewed OCR sidecar.
param(
    [Parameter(Mandatory=$true)][string]$Image,
    [Parameter(Mandatory=$true)][string]$OutFile,
    [string]$Language = 'en-US'
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$convertTask = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and
        $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1 } |
    Select-Object -First 1

function Wait-OcrResult($operation, $resultType) {
    $task = $convertTask.MakeGenericMethod($resultType).Invoke($null,@($operation))
    $task.GetAwaiter().GetResult()
}
$path = (Resolve-Path -LiteralPath $Image).Path
$dest = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutFile)
if (Test-Path -LiteralPath $dest) { throw "Output exists, choose a new path." }
$inputBytes = [IO.File]::ReadAllBytes($path)
$memory = [IO.MemoryStream]::new($inputBytes)
$stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($memory)
try {
    $decoder = Wait-OcrResult ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Wait-OcrResult ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($Language))
    if (-not $engine) { throw "Windows OCR language not installed: $Language" }
    $result = Wait-OcrResult ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    $lines = foreach ($line in $result.Lines) {
        $boxes = $line.Words.BoundingRect
        $x = ($boxes.X | Measure-Object -Minimum).Minimum
        $y = ($boxes.Y | Measure-Object -Minimum).Minimum
        $right = ($boxes | ForEach-Object { $_.X + $_.Width } | Measure-Object -Maximum).Maximum
        $bottom = ($boxes | ForEach-Object { $_.Y + $_.Height } | Measure-Object -Maximum).Maximum
        [ordered]@{ text = $line.Text; box = @($x,$y,$right,$bottom) }
    }
    $body = [ordered]@{
        engine = "Windows.Media.Ocr/$Language"
        image_sha256 = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($inputBytes)).Replace('-','').ToLowerInvariant()
        width = $bitmap.PixelWidth
        height = $bitmap.PixelHeight
        lines = @($lines)
    } | ConvertTo-Json -Depth 5
    [IO.File]::WriteAllText($dest, $body, [Text.UTF8Encoding]::new($false))
} finally {
    if ($bitmap) { $bitmap.Dispose() }
    $stream.Dispose()
    $memory.Dispose()
}
