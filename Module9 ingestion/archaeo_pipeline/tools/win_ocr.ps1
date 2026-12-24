param(
    [string]$ImagePath = "",
    [string]$ImagesJson = "",
    [double]$Upscale = 1.0,
    [int]$RotateDeg = 0
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
Add-Type -AssemblyName System.Drawing

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await($WinRtTask, $ResultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}

[Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.DataWriter, Windows.Storage.Streams, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime] | Out-Null

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language('en-US')))
if (-not $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}

function Map-RectToOriginal {
    param([double]$x, [double]$y, [double]$w, [double]$h, [int]$origW, [int]$origH, [double]$scale, [int]$rotDeg)
    $sx1 = $x / $scale
    $sy1 = $y / $scale
    $sx2 = ($x + $w) / $scale
    $sy2 = ($y + $h) / $scale

    if ($rotDeg -eq 90) {
        # Rotated 90 CW: (xr, yr) came from (origX = yr, origY = origH - 1 - xr)
        $ox1 = $sy1
        $ox2 = $sy2
        $oy1 = $origH - $sx2
        $oy2 = $origH - $sx1
    } elseif ($rotDeg -eq 270) {
        # Rotated 270 CW (90 CCW): (xr, yr) came from (origX = origW - 1 - yr, origY = xr)
        $ox1 = $origW - $sy2
        $ox2 = $origW - $sy1
        $oy1 = $sx1
        $oy2 = $sx2
    } else {
        $ox1 = $sx1; $oy1 = $sy1; $ox2 = $sx2; $oy2 = $sy2
    }

    $cx1 = [Math]::Max(0, [Math]::Min($origW, [int][Math]::Floor($ox1)))
    $cy1 = [Math]::Max(0, [Math]::Min($origH, [int][Math]::Floor($oy1)))
    $cx2 = [Math]::Max($cx1, [Math]::Min($origW, [int][Math]::Ceiling($ox2)))
    $cy2 = [Math]::Max($cy1, [Math]::Min($origH, [int][Math]::Ceiling($oy2)))
    return @($cx1, $cy1, $cx2, $cy2)
}

function Invoke-OcrSingle {
    param([string]$path, [double]$scaleFactor, [int]$rotDeg)
    $absPath = (Resolve-Path $path).Path
    $srcImg = [System.Drawing.Image]::FromFile($absPath)
    $origW = $srcImg.Width
    $origH = $srcImg.Height

    $workBmp = New-Object System.Drawing.Bitmap($srcImg)
    $srcImg.Dispose()

    if ($rotDeg -eq 90) {
        $workBmp.RotateFlip([System.Drawing.RotateFlipType]::Rotate90FlipNone)
    } elseif ($rotDeg -eq 270) {
        $workBmp.RotateFlip([System.Drawing.RotateFlipType]::Rotate270FlipNone)
    }

    $effScale = $scaleFactor
    if ($effScale -gt 1.0) {
        $newW = [int][Math]::Round($workBmp.Width * $effScale)
        $newH = [int][Math]::Round($workBmp.Height * $effScale)
        $scaledBmp = New-Object System.Drawing.Bitmap($newW, $newH)
        $g = [System.Drawing.Graphics]::FromImage($scaledBmp)
        $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $g.DrawImage($workBmp, 0, 0, $newW, $newH)
        $g.Dispose()
        $workBmp.Dispose()
        $workBmp = $scaledBmp
    } else {
        $effScale = 1.0
    }

    $ms = New-Object System.IO.MemoryStream
    $workBmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $bytes = $ms.ToArray()
    $ms.Dispose()
    $workBmp.Dispose()

    $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
    $writer = New-Object Windows.Storage.Streams.DataWriter($stream.GetOutputStreamAt(0))
    $writer.WriteBytes($bytes)
    $null = Await ($writer.StoreAsync()) ([uint32])
    $null = Await ($writer.FlushAsync()) ([bool])
    $stream.Seek(0)

    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    $stream.Dispose()

    $lines = @()
    foreach ($line in $result.Lines) {
        $words = @()
        $lx1 = [int]::MaxValue; $ly1 = [int]::MaxValue; $lx2 = 0; $ly2 = 0
        foreach ($w in $line.Words) {
            $r = $w.BoundingRect
            $box = Map-RectToOriginal -x $r.X -y $r.Y -w $r.Width -h $r.Height -origW $origW -origH $origH -scale $effScale -rotDeg $rotDeg
            if ($box[0] -lt $lx1) { $lx1 = $box[0] }
            if ($box[1] -lt $ly1) { $ly1 = $box[1] }
            if ($box[2] -gt $lx2) { $lx2 = $box[2] }
            if ($box[3] -gt $ly2) { $ly2 = $box[3] }
            $words += @{
                text = $w.Text
                bbox_px = $box
            }
        }
        if ($words.Count -eq 0) { continue }
        $lines += @{
            text = $line.Text
            bbox_px = @($lx1, $ly1, $lx2, $ly2)
            words = $words
            rotation_deg = $rotDeg
            upscale = $effScale
        }
    }

    return @{
        image = $absPath
        width_px = $origW
        height_px = $origH
        rotation_deg = $rotDeg
        upscale = $effScale
        text = $result.Text
        lines = $lines
    }
}

if ($ImagesJson -ne "") {
    $jobs = Get-Content -Raw -Path $ImagesJson | ConvertFrom-Json
    $results = @()
    foreach ($job in $jobs) {
        $sc = if ($null -ne $job.upscale) { [double]$job.upscale } else { 1.0 }
        $rt = if ($null -ne $job.rotate_deg) { [int]$job.rotate_deg } else { 0 }
        $results += (Invoke-OcrSingle -path $job.path -scaleFactor $sc -rotDeg $rt)
    }
    $results | ConvertTo-Json -Depth 7
} elseif ($ImagePath -ne "") {
    (Invoke-OcrSingle -path $ImagePath -scaleFactor $Upscale -rotDeg $RotateDeg) | ConvertTo-Json -Depth 7
} else {
    throw "Provide either -ImagePath or -ImagesJson"
}
