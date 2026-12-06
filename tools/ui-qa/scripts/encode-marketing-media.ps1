$ErrorActionPreference = 'Stop'
$showcase = Join-Path $PSScriptRoot '../../../apps/web/public/showcase'
$posters = @('creator-price','creator-odds','creator-race','line','bar','pie','donut',
  'demo-market','demo-market-story','demo-wind-chart','demo-wind-studio',
  'demo-wind-story','demo-wind-photo','demo-wind-editorial')
foreach ($name in $posters) {
  ffmpeg -hide_banner -loglevel error -y -i (Join-Path $showcase "$name.png") `
    -c:v libwebp -lossless 1 -compression_level 6 (Join-Path $showcase "$name.webp")
  if ($LASTEXITCODE -ne 0) { throw "Could not encode $name poster" }
}
ffmpeg -hide_banner -loglevel error -y -i (Join-Path $showcase 'creator-odds.mp4') `
  -an -c:v libx264 -preset slow -tune animation -crf 22 -pix_fmt yuv420p `
  -color_range tv -colorspace bt709 -color_primaries bt709 -color_trc bt709 `
  -movflags +faststart (Join-Path $showcase 'creator-odds-stream.mp4')
if ($LASTEXITCODE -ne 0) { throw 'Could not encode the featured reel' }
