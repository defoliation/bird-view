param(
    [string]$Python = "python",
    [string]$MakeNSIS = "makensis.exe",
    [string]$ModelDir,
    [string]$OutputDir,
    [string]$NSISLicense
)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$version = & $Python -B -c "import sys,tomllib; print(tomllib.load(open(sys.argv[1],'rb'))['project']['version'])" (Join-Path $root 'pyproject.toml')
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+$') {throw 'Invalid version.'}
if (-not $OutputDir) { $OutputDir = Join-Path (Split-Path $root -Parent) "bird-view-releases\$version" }
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
if ($OutputDir.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase) -or $OutputDir -eq $root) { throw 'Choose an output directory outside the source tree.' }
$build = Join-Path $OutputDir "intermediate"
$app = Join-Path $build 'dist\BirdView'
$setup = Join-Path $OutputDir "BirdView-Setup-$version-x64.exe"
$icon = Join-Path $build 'birdview.ico'
$remove = Join-Path $build 'files.nsh'
$env:ORT_DISABLE_TELEMETRY = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONPATH = Join-Path $root "src"
function Assert-BirdBuildSuccess { if ($LASTEXITCODE -ne 0) {throw "Build command failed ($LASTEXITCODE)"} }
New-Item -Path $build -ItemType Directory -Force | Out-Null
if(-not $ModelDir) { $ModelDir = Join-Path $build 'weights' }
New-Item -Path $ModelDir -ItemType Directory -Force | Out-Null
& $Python -B (Join-Path $root 'scripts\check_public.py')
Assert-BirdBuildSuccess
& $Python -B -c "import sys; from pathlib import Path; from birdview.core.models import install; install(Path(sys.argv[1]))" $ModelDir
Assert-BirdBuildSuccess
if (Test-Path -LiteralPath $app) { throw "Use a new build directory for each release." }
if (-not $NSISLicense) {
    $nsisDir = Split-Path -Parent (Get-Command $MakeNSIS -ErrorAction Stop).Source
    $NSISLicense = @( (Join-Path $nsisDir 'COPYING'), (Join-Path (Split-Path $nsisDir -Parent) 'COPYING') ) |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
}
if (-not $NSISLicense) { throw 'Specify -NSISLicense with the path to NSIS COPYING.' }
$notices = Join-Path $build 'licenses'
& $Python -B (Join-Path $root 'scripts\collect_licenses.py') $notices --nsis $NSISLicense
Assert-BirdBuildSuccess

& $Python -B (Join-Path $PSScriptRoot 'icon.py') $icon
Assert-BirdBuildSuccess
$params = @('--windowed','--onedir','--noupx','--name','BirdView','--icon',$icon,
    '--distpath',(Join-Path $build 'dist'),'--workpath',(Join-Path $build 'work'),'--specpath',$build,
    '--add-data',($notices+';licenses'),
    '--collect-data','tzdata','--exclude-module','cryptography',
    '--collect-data','birdview','--collect-binaries','onnxruntime','--collect-binaries','av',
    '--add-data',($icon+';.'),'--add-data',((Join-Path $root 'LICENSE')+';.'),
    '--add-data',((Join-Path $root 'THIRD_PARTY_NOTICES.md')+';.'),
    '--add-data',((Join-Path $ModelDir 'bird.onnx')+';weights'),
    '--add-data',((Join-Path $ModelDir 'dinov2-small.onnx')+';weights'),
    '--exclude-module','playwright','--exclude-module','py7zr',
    (Join-Path $PSScriptRoot 'launcher.py'))
& $Python -B -m PyInstaller @params
Assert-BirdBuildSuccess
if (-not (Test-Path -LiteralPath "$app\BirdView.exe")) {throw "Application missing"}
foreach ($required in @('birdview\web\templates\console.html','birdview\web\templates\gallery.html','licenses\inventory.json','weights\bird.onnx','weights\dinov2-small.onnx')) {
    if (!(Test-Path -LiteralPath (Join-Path "$app\_internal" $required))) {throw "Required payload missing: $required"}
}
$lines = @()
foreach ($f in Get-ChildItem -LiteralPath $app -Recurse -Force -File) {
    $relative = $f.FullName.Substring($app.Length+1).Replace('$','$$')
    $lines += ('Delete "$INSTDIR\' + $relative + '"')
}
foreach ($dir in Get-ChildItem -LiteralPath $app -Directory -Recurse -Force | Sort-Object { $_.FullName.Length } -Descending) {
    $relative = $dir.FullName.Substring($app.Length+1).Replace('$','$$')
    $lines += ('RMDir "$INSTDIR\' + $relative + '"')
}
[IO.File]::WriteAllLines($remove,$lines,[Text.UTF8Encoding]::new($true))
if(Test-Path -LiteralPath $setup){throw 'Installer exists. Choose a new output folder.'}
& $MakeNSIS /INPUTCHARSET UTF8 /V2 "/DVERSION=$version" "/DAPPDIR=$app" "/DICONFILE=$icon" "/DREMOVELIST=$remove" "/DOUTPUT=$setup" (Join-Path $PSScriptRoot 'setup.nsi')
Assert-BirdBuildSuccess
$hash=(Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash.ToLowerInvariant()
[IO.File]::WriteAllText("$setup.sha256",$hash+'  '+[IO.Path]::GetFileName($setup)+[Environment]::NewLine)
Write-Output $setup
