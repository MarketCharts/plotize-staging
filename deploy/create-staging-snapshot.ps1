param([Parameter(Mandatory)][string]$Destination)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$target = [IO.Path]::GetFullPath($Destination)
if ($target -eq $root -or $target.StartsWith($root + [IO.Path]::DirectorySeparatorChar,
        [StringComparison]::OrdinalIgnoreCase) -or (Test-Path -LiteralPath $target)) {
    throw 'Destination must be a new directory outside the source checkout.'
}

$top = @('.dockerignore','.gitignore','AGENTS.md','Dockerfile.api','README.md',
    'compose.yaml','pyproject.toml','requirements-ci.txt','output/.gitkeep',
    '.railway/railway.ts')
$prefixes = @('.github/workflows/','src/datareel/','docs/','tests/',
    'apps/web/src/','apps/web/scripts/','apps/web/e2e/',
    'apps/renderer/src/','apps/renderer/scripts/','apps/renderer/examples/',
    'tools/ui-qa/config/','tools/ui-qa/fixtures/','tools/ui-qa/scripts/')
$appFiles = '^(apps/(web|renderer)/(Dockerfile|README\.md|\.gitignore|package(-lock)?\.json|tsconfig\.json|next-env\.d\.ts|next\.config\.ts|remotion\.config\.ts|playwright(\.[a-z]+)?\.config\.ts|openapi\.json))$'
$public = '^apps/web/public/(brand/plotize-[a-z-]+\.svg|demo/(player\.(js|css)|index\.html|font-[a-f0-9]+\.css|(wind|gpt5-market)-(original|ink|paper)-[01]\.json)|showcase/(bar|donut|line|pie|hero|creator-(odds(-stream)?|price|race)|demo-(market(-story)?|wind-(story|chart|editorial|photo|studio)))\.(mp4|png|webp))$'
$samples = '^data/(ai_market_share_(wide|long)|ai_model_scores_wide|count_series|currency_series|custom_weight_kg|example_probability_series|number_series|percent_series|probability_series|review_problematic|multi_files/(anthropic|google|openai|other))\.csv$'
$deny = '(?i)(^|/)(\.git|\.env[^/]*|node_modules|__pycache__|\.next[^/]*|ui-qa-results|artifacts|backups|test-results|private)(/|$)|\.(sqlite[^/]*|db[^/]*|pem|key|pfx|log|tsbuildinfo)$'

$paths = @(git -C $root -c core.quotepath=false ls-files --cached --others --exclude-standard)
if ($LASTEXITCODE) { throw 'Could not enumerate the source checkout.' }
New-Item -ItemType Directory -Path $target | Out-Null
$count = 0
foreach ($path in ($paths | Sort-Object -Unique)) {
    if ($path -match '^tools/ui-qa/(PHASE[0-9]+|RESULTS|CODEX_PROMPT)\.md$') { continue }
    $name = $path
    $template = $path -match '^(\.env\.example|apps/web/\.env\.example|deploy/(\.env|railway/(web|api|preview|export|billing)\.env)\.example)$'
    if ($template) {
        $name = $path -replace '\.env\.example$', 'settings.variables.example'
        if ($path -match '/railway/') { $name = $path -replace '\.env\.example$', '.variables.example' }
    } elseif ($path -match $deny) {
        continue
    } elseif ($path -notin $top -and $path -notmatch $appFiles -and $path -notmatch $public -and
        $path -notmatch $samples -and $path -notmatch '^deploy/[^/]+\.(py|ps1|sql)$' -and
        $path -notmatch '^tools/ui-qa/[^/]+\.(md|py|json)$' -and
        -not ($prefixes | Where-Object { $path.StartsWith($_, [StringComparison]::Ordinal) })) {
        continue
    }

    $source = Join-Path $root $path
    if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { continue }
    $cursor = Get-Item -LiteralPath $source -Force
    while ($cursor.FullName -ne $root) {
        if ($cursor.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Refusing to copy linked path: $path"
        }
        if ($cursor -is [IO.FileInfo]) { $cursor = $cursor.Directory }
        else { $cursor = $cursor.Parent }
    }
    $output = Join-Path $target $name
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($output)) | Out-Null
    Copy-Item -LiteralPath $source -Destination $output
    $count++
}
foreach ($required in @('apps/web/public/demo/player.js','apps/web/public/showcase/demo-wind-story.mp4',
    'src/datareel/public-template-projects.json','.railway/railway.ts')) {
    if (-not (Test-Path -LiteralPath (Join-Path $target $required) -PathType Leaf)) {
        throw "Missing required release file: $required"
    }
}
Write-Output "Copied $count allowlisted files to $target. No Git history was copied."
