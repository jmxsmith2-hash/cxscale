# Set up CXscale on Windows (one .venv here): setup.bat runs this. It installs CXscale, puts a shortcut on the
# desktop, then offers to download the LDraw parts library, to get Blender (4.2 downloaded into CXscale's folder, or the newest with winget), and to open CXscale.
# -Yes answers yes to all of that. With no one to answer (input redirected) it asks nothing.
param([switch]$Yes)
$ErrorActionPreference = "Stop"

function Ask([string]$question) {
    if ($Yes) { return $true }
    if ([Console]::IsInputRedirected) { return $false }
    $answer = Read-Host "$question [Y/n]"
    return -not ($answer -match '^[nN]')
}

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    # Python 3.11 or newer: the py launcher if it knows one, else whatever `python` is on the PATH
    $python = $null
    $ErrorActionPreference = "Continue"
    foreach ($cmd in @(@("py", "-3.13"), @("py", "-3.12"), @("py", "-3.11"), @("python"))) {
        try {
            $ok = & $cmd[0] @($cmd[1..($cmd.Length)] | Where-Object { $_ }) -c "import sys; print(sys.version_info >= (3, 11))" 2>$null
            if ($ok -eq "True") { $python = $cmd; break }
        } catch { }
    }
    $ErrorActionPreference = "Stop"
    if (-not $python) { Write-Host "Python 3.11 or newer is needed. Install it from python.org, then run setup.bat again."; exit 1 }
    & $python[0] @($python[1..($python.Length)] | Where-Object { $_ }) -m venv .venv
}
# The LDraw parts library downloads while the rest installs (it needs nothing from CXscale), if it isn't here already
$fetching = $null
$askedLdraw = $false
& .venv\Scripts\python.exe scripts\fetch_ldraw.py --check *> $null
if ($LASTEXITCODE -ne 0) {
    $askedLdraw = $true
    Write-Host "CXscale needs the LDraw parts library (the shapes of every brick part)."
    Write-Host "  (Have BrickLink Studio? Say no: its library is found by itself.)"
    if (Ask "Download it into $HOME\.cxscale\ldraw while the rest installs? It is about 100 MB, done once.") {
        $fetching = Start-Process -FilePath ".venv\Scripts\python.exe" -ArgumentList "scripts\fetch_ldraw.py" -WindowStyle Hidden -PassThru
    } else {
        Write-Host "  Later: open CXscale and press Download the LDraw library, or run: .venv\Scripts\cxscale setup"
    }
}

# uv installs the same packages several times quicker than pip, when it's there
if (Get-Command uv -ErrorAction SilentlyContinue) {
    & uv pip install --python .venv\Scripts\python.exe -e .
} else {
    & .venv\Scripts\python.exe -m pip install --disable-pip-version-check --upgrade pip
    & .venv\Scripts\python.exe -m pip install --disable-pip-version-check -e .
}

# A shortcut on the desktop that opens CXscale with no terminal window
$desktop = [Environment]::GetFolderPath("Desktop")
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut((Join-Path $desktop "CXscale.lnk"))
$link.TargetPath = Join-Path $root ".venv\Scripts\pythonw.exe"
$link.Arguments = "-m cxscale"
$link.WorkingDirectory = $root
$link.Description = "Print any brick set at 1x to 10x"
$link.IconLocation = (Join-Path $root "src\cxscale\app\static\cxscale.ico") + ",0"
$link.Save()
Write-Host "Added a CXscale shortcut to your desktop."

# What is still missing: the LDraw parts library, Blender, or both
$lg = Join-Path $root ".venv\Scripts\cxscale.exe"
function Missing([string]$what) {
    $ErrorActionPreference = "Continue"
    $found = (& $lg doctor --json 2>$null | Out-String) | ConvertFrom-Json
    return $null -eq $found.$what
}

Write-Host ""
if ($fetching) {
    # the download started before the install: wait for it, saying how far it is, then unpack it
    $cxhome = if ($env:CXSCALE_HOME) { $env:CXSCALE_HOME } else { Join-Path $HOME ".cxscale" }
    $said = Join-Path $cxhome "ldraw-download\progress.txt"
    while (-not $fetching.HasExited) {
        $line = if (Test-Path $said) { (Get-Content $said -ErrorAction SilentlyContinue | Select-Object -First 1) } else { "" }
        if ($line -match '^(\d+) (\d+)$' -and [long]$Matches[2] -gt 0) {
            Write-Host -NoNewline ("`rDownloading the LDraw library: {0} of {1} MB " -f [math]::Floor([long]$Matches[1] / 1MB), [math]::Floor([long]$Matches[2] / 1MB))
        }
        Start-Sleep -Seconds 1
    }
    Write-Host ""
    $ErrorActionPreference = "Continue"; & $lg setup; $ErrorActionPreference = "Stop"
} elseif ((-not $askedLdraw) -and (Missing "ldraw")) {
    Write-Host "CXscale needs the LDraw parts library (the shapes of every brick part)."
    if (Ask "Download it now into $HOME\.cxscale\ldraw? It is a large download, done once.") {
        $ErrorActionPreference = "Continue"; & $lg setup; $ErrorActionPreference = "Stop"
    } else {
        Write-Host "  Later: open CXscale and press Download the LDraw library, or run: .venv\Scripts\cxscale setup"
    }
}

if (Missing "blender") {
    Write-Host ""
    Write-Host "CXscale needs Blender 4.0 or later (free) to repair the parts' meshes. It is not installed, or not where CXscale looks."
    # first the Blender CXscale is tested with (4.2, its checksum checked); winget would bring the newest, untested
    if (Ask "Download Blender 4.2 into CXscale's folder now (about 380 MB from blender.org; nothing installed on the system)?") {
        $ErrorActionPreference = "Continue"; & $lg setup --blender | Out-Null; $ErrorActionPreference = "Stop"
    } elseif ((Get-Command winget -ErrorAction SilentlyContinue) -and (Ask "Install the newest Blender with winget instead (winget install BlenderFoundation.Blender)?")) {
        $ErrorActionPreference = "Continue"
        winget install --id BlenderFoundation.Blender -e --accept-source-agreements --accept-package-agreements
        $ErrorActionPreference = "Stop"
    }
    if (Missing "blender") {
        Write-Host "  Get it from https://www.blender.org/download/ and install it, or run: winget install BlenderFoundation.Blender"
        Write-Host "  Or let CXscale download it into its own folder: $lg setup --blender"
    }
    Write-Host "  If it is somewhere else, set BLENDER to blender.exe's path (or blender_path in $HOME\.cxscale\settings.json)."
}

Write-Host ""
$ErrorActionPreference = "Continue"
& $lg doctor
$ErrorActionPreference = "Stop"
Write-Host ""
if ((Missing "ldraw") -or (Missing "blender")) {
    Write-Host "Almost there. Once LDraw and Blender are found, run setup.bat again (or open CXscale: its Parts library page has a button for each)."
} else {
    Write-Host "All set."
}
Write-Host "Open CXscale from the desktop shortcut (or CXscale.bat). To quit it: .venv\Scripts\cxscale stop"
if (Ask "Open CXscale now?") {
    Start-Process -FilePath (Join-Path $root ".venv\Scripts\pythonw.exe") -ArgumentList "-m", "cxscale" -WorkingDirectory $root
}
