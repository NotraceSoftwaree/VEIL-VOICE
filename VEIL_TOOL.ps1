# VEIL VOICE 0.3.4 Windows launcher/build helper.
# PowerShell 5.1+; avoids nested CMD 'call' quoting and Python launcher assumptions.
param(
    [ValidateSet('run', 'install', 'build', 'debug')]
    [string]$Mode = 'run'
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $Root

function Say([string]$Message) { Write-Host $Message }
function Fail([string]$Message) { throw $Message }
function Assert-LastExit([string]$Step) {
    if ($LASTEXITCODE -ne 0) { Fail "$Step failed (exit code $LASTEXITCODE)." }
}
function Check-Extracted {
    if ($Root -match '(?i)[\\/]Rar\$') {
        Fail "Opened inside WinRAR temporary folder. EXTRACT THE ENTIRE ZIP first, then run from a permanent folder."
    }
    foreach ($relative in @('main.py','audio_engine.py','dsp.py','requirements.txt','assets\veil.ico')) {
        if (-not (Test-Path -LiteralPath (Join-Path $Root $relative))) {
            Fail "Missing $relative. Do not run .bat from inside WinRAR. Right-click ZIP > Extract all, then run RUN_VEIL.bat inside VEIL_VOICE."
        }
    }
}

# Find Python 3.11+ 64-bit even if it is not on PATH.
# Handles python.org installations, Microsoft Store aliases, and Python Install Manager.
function Test-PythonCandidate([string]$Exe, [string[]]$Prefix = @()) {
    if ([string]::IsNullOrWhiteSpace($Exe)) { return $null }
    $Exe = [Environment]::ExpandEnvironmentVariables($Exe.Trim().Trim('"'))
    if (-not (Test-Path -LiteralPath $Exe -PathType Leaf)) { return $null }
    try {
        # Do not assume that the file is a real Python executable; Store placeholders exist.
        $probe = 'import sys,struct; assert sys.version_info >= (3,11) and struct.calcsize("P") == 8; print("VEIL_PYTHON_OK:" + sys.executable)'
        $previous = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            $raw = & $Exe @Prefix -c $probe 2>&1
            $status = $LASTEXITCODE
        } finally { $ErrorActionPreference = $previous }
        if ($status -ne 0) { return $null }
        $reply = @($raw) | ForEach-Object { [string]$_ } | Where-Object { $_.StartsWith('VEIL_PYTHON_OK:') } | Select-Object -Last 1
        if (-not $reply) { return $null }
        $real = ([string]$reply).Substring('VEIL_PYTHON_OK:'.Length).Trim()
        # Launchers from WindowsApps are shims; use them rather than an inaccessible AppX package path.
        if ($Prefix.Count -eq 0 -and $Exe -match '(?i)\\Microsoft\\WindowsApps\\') { return $Exe }
        if ($real -and (Test-Path -LiteralPath $real -PathType Leaf)) { return $real }
        if ($Prefix.Count -eq 0) { return $Exe }
    } catch { }
    return $null
}
function Add-Candidate($Collection, [string]$Path, [string[]]$Prefix = @()) {
    if (-not [string]::IsNullOrWhiteSpace($Path)) {
        [void]$Collection.Add(@{Exe=$Path; Prefix=@($Prefix)})
    }
}
function Find-Python {
    $candidates = New-Object System.Collections.ArrayList
    $cacheDir = Join-Path $env:LOCALAPPDATA 'VEIL_VOICE'
    $cacheFile = Join-Path $cacheDir 'python-path.txt'
    if (Test-Path -LiteralPath $cacheFile) {
        try { Add-Candidate $candidates ([IO.File]::ReadAllText($cacheFile).Trim()) } catch { }
    }
    # Registered python.org interpreters (per-user, machine-wide, 32-bit registry view).
    foreach ($key in @('HKCU:\Software\Python\PythonCore','HKLM:\SOFTWARE\Python\PythonCore','HKLM:\SOFTWARE\WOW6432Node\Python\PythonCore')) {
        if (-not (Test-Path $key)) { continue }
        foreach ($version in @(Get-ChildItem $key -ErrorAction SilentlyContinue)) {
            $ip = Join-Path $version.PSPath 'InstallPath'
            if (-not (Test-Path $ip)) { continue }
            try {
                $reg = Get-Item $ip
                Add-Candidate $candidates ([string]$reg.GetValue('ExecutablePath', ''))
                $directory = [string]$reg.GetValue('', '')
                if ($directory) { Add-Candidate $candidates (Join-Path $directory 'python.exe') }
            } catch { }
        }
    }
    # Standard CPython installs, winget, modern Python Install Manager and Store aliases.
    $local = $env:LOCALAPPDATA
    $pf = $env:ProgramFiles
    $pfx86 = [Environment]::GetFolderPath('ProgramFilesX86')
    $locations = @()
    foreach ($ver in @('313','314','312','311','315')) {
        foreach ($base in @($local, $pf, $pfx86)) {
            if (-not $base) { continue }
            $locations += (Join-Path $base "Programs\Python\Python$ver\python.exe")
            $locations += (Join-Path $base "Python$ver\python.exe")
            $locations += (Join-Path $base "Programs\Python\Python$ver-64\python.exe")
        }
        $short = $ver.Insert(1, '.')
        $locations += (Join-Path $local "Python\pythoncore-$short-64\python.exe")
        $locations += (Join-Path $local "Microsoft\WindowsApps\python$short.exe")
    }
    $locations += (Join-Path $local 'Microsoft\WindowsApps\python.exe')
    $locations += (Join-Path $local 'Microsoft\WindowsApps\python3.exe')
    foreach ($exe in $locations) { Add-Candidate $candidates $exe }
    # Search only shallow installation roots, not the entire disk.
    foreach ($folder in @(
        (Join-Path $local 'Programs\Python'),
        (Join-Path $local 'Python'),
        (Join-Path $local 'Microsoft\WindowsApps'),
        (Join-Path $pf 'Python')
    )) {
        if (-not (Test-Path -LiteralPath $folder -PathType Container)) { continue }
        try {
            foreach ($file in @(Get-ChildItem -LiteralPath $folder -Filter 'python*.exe' -File -ErrorAction SilentlyContinue)) {
                Add-Candidate $candidates $file.FullName
            }
            foreach ($subdir in @(Get-ChildItem -LiteralPath $folder -Directory -ErrorAction SilentlyContinue)) {
                foreach ($exename in @('python.exe','python3.13.exe')) {
                    Add-Candidate $candidates (Join-Path $subdir.FullName $exename)
                }
            }
        } catch { }
    }
    # Store installations may register App Execution Aliases in nested package directories.
    try {
        $apps = @(Get-AppxPackage -Name 'PythonSoftwareFoundation.Python.3*' -ErrorAction SilentlyContinue)
        foreach ($app in $apps) {
            Add-Candidate $candidates (Join-Path $app.InstallLocation 'python.exe')
            if ($app.Name -match 'Python\.(3\.\d+)') {
                Add-Candidate $candidates (Join-Path $local "Microsoft\WindowsApps\python$($Matches[1]).exe")
            }
        }
    } catch { }
    # Optional python/py/pymanager commands and versioned aliases in PATH.
    foreach ($command in @('python.exe','python3.exe','python3.13.exe','python3.14.exe','python3.12.exe','python3.11.exe','py.exe','pymanager.exe')) {
        foreach ($found in @(Get-Command $command -All -ErrorAction SilentlyContinue)) {
            if ($found -and $found.CommandType -eq 'Application') {
                if ($command -eq 'py.exe' -or $command -eq 'pymanager.exe') {
                    Add-Candidate $candidates $found.Source @('-3')
                } else { Add-Candidate $candidates $found.Source }
            }
        }
    }
    # Reuse results from earlier checks and skip duplicates.
    $checked = @{}
    foreach ($candidate in $candidates) {
        $candidateExe = [string]$candidate.Exe
        $prefix = [string[]]@($candidate.Prefix)
        $key = $candidateExe.ToLowerInvariant() + '|' + ($prefix -join ' ')
        if ($checked.ContainsKey($key)) { continue }
        $checked[$key] = $true
        $valid = Test-PythonCandidate $candidateExe $prefix
        if ($valid) {
            try {
                if (-not (Test-Path -LiteralPath $cacheDir)) { New-Item -ItemType Directory -Force -Path $cacheDir | Out-Null }
                [IO.File]::WriteAllText($cacheFile, $valid)
            } catch { }
            return $valid
        }
    }

    Say '[INFO] Python not found automatically. Choose python.exe in a file dialog.'
    Say '[INFO] Usually under AppData\Local\Programs\Python\Python313\python.exe'
    # A GUI fallback avoids requiring PATH or the Python Launcher.
    $selected = $null
    try {
        Add-Type -AssemblyName System.Windows.Forms
        $dialog = New-Object System.Windows.Forms.OpenFileDialog
        $dialog.Title = 'VEIL VOICE - Select Python 3.11+ (64-bit) python.exe'
        $dialog.Filter = 'Python interpreter (python.exe)|python.exe;python3*.exe|Programs (*.exe)|*.exe'
        $dialog.CheckFileExists = $true
        $dialog.FileName = 'python.exe'
        if (Test-Path -LiteralPath (Join-Path $local 'Programs\Python')) {
            $dialog.InitialDirectory = Join-Path $local 'Programs\Python'
        } else { $dialog.InitialDirectory = $local }
        if ($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
            $selected = $dialog.FileName
        }
        $dialog.Dispose()
    } catch {
        Say ('[INFO] File dialog could not open: ' + $_.Exception.Message)
    }
    if (-not $selected) {
        Say 'Paste the full path to python.exe (or press Enter to cancel):'
        $selected = Read-Host 'Python path'
    }
    if (-not [string]::IsNullOrWhiteSpace($selected)) {
        $valid = Test-PythonCandidate $selected
        if ($valid) {
            try {
                if (-not (Test-Path -LiteralPath $cacheDir)) { New-Item -ItemType Directory -Force -Path $cacheDir | Out-Null }
                [IO.File]::WriteAllText($cacheFile, $valid)
            } catch { }
            return $valid
        }
        Fail "Selected executable is not working Python 3.11+ 64-bit: $selected"
    }
    return $null
}

function Make-Venv([string]$Folder, [string]$Python) {
    $venvPython = Join-Path $Folder 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython)) {
        Say '[1/2] Creating Python environment...'
        & $Python -m venv $Folder
        Assert-LastExit 'Creating Python environment'
    }
    if (-not (Test-Path -LiteralPath $venvPython)) { Fail 'Could not create Python environment.' }
    return $venvPython
}
function Install-Requires([string]$Python, [bool]$BuildTools) {
    if (-not $BuildTools) {
        $oldPreference = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            & $Python -c 'import PySide6, sounddevice, scipy, numpy' 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) {
                Say '[OK] Python libraries already installed.'
                return
            }
        } finally { $ErrorActionPreference = $oldPreference }
    }
    Say '[2/2] Installing required Python libraries (internet required first time)...'
    & $Python -m pip install --disable-pip-version-check -r (Join-Path $Root 'requirements.txt')
    Assert-LastExit 'Installing requirements'
    if ($BuildTools) {
        & $Python -m pip install --disable-pip-version-check 'pyinstaller>=6.10,<7'
        Assert-LastExit 'Installing PyInstaller'
    }
}
function Setup-Venv([bool]$BuildTools) {
    $python = Find-Python
    if (-not $python) {
        Fail 'Python 3.11+ (64-bit) was not detected or selected. In CMD try: python --version, where python, or locate python.exe in Windows Installed Apps settings.'
    }
    Say "[OK] Python detected: $python"
    if ($BuildTools) { $dir = Join-Path $Root '.venv_build' }
    else { $dir = Join-Path $Root '.venv' }
    $vp = Make-Venv $dir $python
    Install-Requires $vp $BuildTools
    return $vp
}
function Find-Iscc {
    $check = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($check) { return $check.Source }
    foreach ($path in @(
        'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
        'C:\Program Files\Inno Setup 6\ISCC.exe',
        'C:\Program Files (x86)\Inno Setup 7\ISCC.exe',
        'C:\Program Files\Inno Setup 7\ISCC.exe',
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
    )) { if (Test-Path -LiteralPath $path) { return $path } }
    return $null
}

try {
    Check-Extracted
    if ($Mode -eq 'build') {
        Say '===== VEIL VOICE : BUILD WINDOWS APP & INSTALLER ====='
        $vp = Setup-Venv $true
        Say '[TEST] Audio and driver package checks...'
        & $vp -m unittest discover -p 'test_*.py' -v
        Assert-LastExit 'Unit tests'
        Say '[BUILD] Creating standalone GUI EXE (no console)...'
        & $vp -m PyInstaller --noconfirm --clean --windowed --onedir --name VeilVoice --icon (Join-Path $Root 'assets\veil.ico') --collect-all sounddevice --collect-all _sounddevice_data --collect-all pycaw main.py
        Assert-LastExit 'PyInstaller'
        $exe = Join-Path $Root 'dist\VeilVoice\VeilVoice.exe'
        if (-not (Test-Path $exe)) { Fail 'PyInstaller did not create VeilVoice.exe.' }
        Say "[OK] Standalone app: $exe"
        $iscc = Find-Iscc
        if (-not $iscc) {
            Say '[INFO] Inno Setup not installed. Attempting installation via winget...'
            $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
            if ($winget) {
                try {
                    & $winget.Source install --id JRSoftware.InnoSetup -e -s winget --accept-package-agreements --accept-source-agreements
                    $iscc = Find-Iscc
                } catch {
                    Say '[WARNING] Inno Setup installation was not successful.'
                }
            }
        }
        if ($iscc) {
            Say '[BUILD] Creating Setup.exe...'
            & $iscc (Join-Path $Root 'installer.iss')
            Assert-LastExit 'Inno Setup'
            $setup = Join-Path $Root 'dist\installer\VEIL_VOICE_Setup.exe'
            if (-not (Test-Path $setup)) { Fail 'Inno Setup did not create Setup.exe.' }
            Say "[OK] Installer: $setup"
            Start-Process -FilePath explorer.exe -ArgumentList ('"' + (Split-Path -Parent $setup) + '"')
        } else {
            Say '[INFO] Setup.exe needs Inno Setup: https://jrsoftware.org/isdl.php'
            Say '[OK] The portable Windows application EXE is ready.'
            Start-Process -FilePath explorer.exe -ArgumentList ('"' + (Split-Path -Parent $exe) + '"')
        }
    } else {
        Say '===== VEIL VOICE : WINDOWS LAUNCH ====='
        $vp = Setup-Venv $false
        $main = Join-Path $Root 'main.py'
        if ($Mode -eq 'install') {
            Say '[OK] Installed. Start via RUN_VEIL.bat.'
        } elseif ($Mode -eq 'debug') {
            Say '[DEBUG] Launching in this console...'
            & $vp $main
            Assert-LastExit 'Running app'
        } else {
            $pw = Join-Path (Split-Path -Parent $vp) 'pythonw.exe'
            if (-not (Test-Path -LiteralPath $pw)) { $pw = $vp }
            Start-Process -FilePath $pw -ArgumentList ('"' + $main + '"') -WorkingDirectory $Root
            Say '[OK] Launch requested. VEIL VOICE should open in a separate window.'
        }
    }
    exit 0
} catch {
    Write-Host ''
    Write-Host '[ERROR] ' -NoNewline -ForegroundColor Red
    Write-Host $_.Exception.Message
    Write-Host 'If it persists, copy this message and send it for diagnosis.'
    exit 1
}
