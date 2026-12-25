# Edit Chemistry SI & Thesis Appendix (v2.0.7) - Windows One-Click Installer
# Encoding: UTF-8 with BOM + CRLF (Windows PowerShell 5.1 safe)

$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}

$SkillName = "edit-si-experimental-procedures"
$SrcDir = (Split-Path -Parent $MyInvocation.MyCommand.Path).TrimEnd('\')
$ScriptsDir = Join-Path $SrcDir "scripts"
$ReqFile = Join-Path $ScriptsDir "requirements.txt"
$SkillMd = Join-Path $SrcDir "SKILL.md"
$PyVersion = "3.12.10"

Write-Host "========================================================================" -ForegroundColor Cyan
Write-Host "  Edit Chemistry SI & Thesis Appendix v2.0.7 - 一键全自动安装工具" -ForegroundColor Cyan
Write-Host "  流程：先装 Skill -> 自动检测/安装 Python -> 国内镜像装依赖 -> 环境体检" -ForegroundColor Cyan
Write-Host "========================================================================" -ForegroundColor Cyan
Write-Host ""

# Guard: ensure archive was actually extracted
if (-not (Test-Path -LiteralPath $SkillMd) -or -not (Test-Path -LiteralPath $ReqFile)) {
    Write-Host "[错误] 未找到 SKILL.md 或 scripts\requirements.txt。" -ForegroundColor Red
    Write-Host "       请先对压缩包右键【全部解压】，再进入解压后的文件夹双击运行。" -ForegroundColor Yellow
    exit 1
}

# =====================================================================
# Helper Functions
# =====================================================================
function Copy-SkillClean {
    param(
        [string]$Source,
        [string]$Target,
        [string]$Label
    )
    $srcNorm = [IO.Path]::GetFullPath($Source).TrimEnd('\')
    $dstNorm = [IO.Path]::GetFullPath($Target).TrimEnd('\')
    if ($srcNorm -ieq $dstNorm) {
        Write-Host ("  [跳过] {0} 已在目标目录运行: {1}" -f $Label, $dstNorm) -ForegroundColor DarkGray
        return $true
    }
    try {
        if (-not (Test-Path -LiteralPath $dstNorm)) {
            New-Item -ItemType Directory -Force -Path $dstNorm | Out-Null
        }
        $files = Get-ChildItem -LiteralPath $srcNorm -Recurse -File -Force
        $copied = 0
        foreach ($f in $files) {
            $rel = $f.FullName.Substring($srcNorm.Length).TrimStart('\')
            # Skip bytecode / cache folders
            if ($rel -match '(^|\\)__pycache__(\\|$)') { continue }
            if ($rel -match '\.(pyc|pyo)$') { continue }
            $dstFile = Join-Path $dstNorm $rel
            $dstParent = Split-Path -Parent $dstFile
            if (-not (Test-Path -LiteralPath $dstParent)) {
                New-Item -ItemType Directory -Force -Path $dstParent | Out-Null
            }
            Copy-Item -LiteralPath $f.FullName -Destination $dstFile -Force
            $copied++
        }
        Write-Host ("  [OK] 已安装到 {0} ({1} 个文件): {2}" -f $Label, $copied, $dstNorm) -ForegroundColor Green
        return $true
    } catch {
        Write-Host ("  [警告] 复制到 {0} 失败: {1}" -f $Label, $_.Exception.Message) -ForegroundColor Yellow
        return $false
    }
}

function Test-PythonCandidate {
    param(
        [string]$Exe,
        [string[]]$PrefixArgs = @()
    )
    if (-not $Exe) { return $null }
    $resolved = $null
    if ([IO.Path]::IsPathRooted($Exe)) {
        if (-not (Test-Path -LiteralPath $Exe)) { return $null }
        $resolved = $Exe
    } else {
        $cmd = Get-Command $Exe -ErrorAction SilentlyContinue
        if (-not $cmd) { return $null }
        $resolved = $cmd.Source
    }
    if ($resolved -match '(?i)\\WindowsApps\\') {
        # Skip Microsoft Store alias stub unless py launcher points to a real exe
        if ($Exe -ne 'py') { return $null }
    }
    try {
        $code = "import sys; print(sys.executable); print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}'); print(int(sys.version_info >= (3,9)))"
        $out = & $resolved @PrefixArgs -c $code 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $out) { return $null }
        $lines = @($out | ForEach-Object { "$_".Trim() } | Where-Object { $_ -ne "" })
        if ($lines.Count -lt 3) { return $null }
        $realExe = $lines[0]
        $ver = $lines[1]
        $ok = $lines[2]
        if ($realExe -match '(?i)\\WindowsApps\\') { return $null }
        if ($ok -ne "1") { return $null }
        return [PSCustomObject]@{
            Exe     = $resolved
            Args    = $PrefixArgs
            RealExe = $realExe
            Version = $ver
            Display = if ($PrefixArgs.Count -gt 0) { "$Exe $($PrefixArgs -join ' ')" } else { $realExe }
        }
    } catch {
        return $null
    }
}

function Find-WorkingPython {
    # 1. Windows py launcher
    $cand = Test-PythonCandidate -Exe "py" -PrefixArgs @("-3")
    if ($cand) { return $cand }

    # 2. PATH commands
    foreach ($name in @("python", "python3")) {
        $cand = Test-PythonCandidate -Exe $name
        if ($cand) { return $cand }
    }

    # 3. Common local install & Conda directories (not yet on PATH)
    $pathPatterns = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python3*\python.exe"),
        "C:\Python3*\python.exe",
        "D:\Python3*\python.exe",
        (Join-Path $env:USERPROFILE "anaconda3\python.exe"),
        (Join-Path $env:USERPROFILE "miniconda3\python.exe"),
        (Join-Path $env:LOCALAPPDATA "anaconda3\python.exe"),
        (Join-Path $env:LOCALAPPDATA "miniconda3\python.exe"),
        "D:\Anaconda\python.exe",
        "D:\Anaconda3\python.exe",
        "D:\Miniconda3\python.exe",
        "C:\Anaconda3\python.exe",
        "C:\ProgramData\anaconda3\python.exe",
        "C:\ProgramData\miniconda3\python.exe"
    )
    $foundPaths = New-Object System.Collections.Generic.List[string]
    foreach ($pat in $pathPatterns) {
        try {
            $matches = @(Get-Item -Path $pat -ErrorAction SilentlyContinue | Sort-Object FullName -Descending)
            foreach ($m in $matches) {
                if (-not $foundPaths.Contains($m.FullName)) {
                    $foundPaths.Add($m.FullName)
                }
            }
        } catch {}
    }
    foreach ($p in $foundPaths) {
        $cand = Test-PythonCandidate -Exe $p
        if ($cand) { return $cand }
    }
    return $null
}

function Refresh-EnvPath {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $combined = @($machine, $user) | Where-Object { $_ }
    if ($combined.Count -gt 0) {
        $env:Path = ($combined -join ";")
    }
}

function Test-ValidPeExe {
    param([string]$FilePath)
    if (-not (Test-Path -LiteralPath $FilePath)) { return $false }
    try {
        $fi = Get-Item -LiteralPath $FilePath
        if ($fi.Length -lt 15MB) { return $false }
        $fs = [IO.File]::OpenRead($FilePath)
        try {
            $b0 = $fs.ReadByte()
            $b1 = $fs.ReadByte()
            return ($b0 -eq 0x4D -and $b1 -eq 0x5A) # "MZ"
        } finally {
            $fs.Close()
        }
    } catch {
        return $false
    }
}

function Install-Python312 {
    $is64 = [Environment]::Is64BitOperatingSystem
    $arch = [Environment]::GetEnvironmentVariable("PROCESSOR_ARCHITECTURE")
    $tmpInstaller = Join-Path $env:TEMP ("python-{0}-amd64-setup.exe" -f $PyVersion)

    if ($is64 -and $arch -ne "ARM64") {
        $urls = @(
            @{ Name = "npmmirror 国内镜像"; Url = "https://registry.npmmirror.com/-/binary/python/$PyVersion/python-$PyVersion-amd64.exe" },
            @{ Name = "Python 官方网站";  Url = "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-amd64.exe" }
        )
        foreach ($item in $urls) {
            Write-Host ("  正在从 {0} 下载 Python {1}（约 27 MB）..." -f $item.Name, $PyVersion) -ForegroundColor Cyan
            try {
                if (Test-Path -LiteralPath $tmpInstaller) {
                    Remove-Item -LiteralPath $tmpInstaller -Force -ErrorAction SilentlyContinue
                }
                $oldProg = $ProgressPreference
                $ProgressPreference = 'SilentlyContinue'
                try {
                    Invoke-WebRequest -Uri $item.Url -OutFile $tmpInstaller -UseBasicParsing -TimeoutSec 120
                } finally {
                    $ProgressPreference = $oldProg
                }
                if (-not (Test-ValidPeExe -FilePath $tmpInstaller)) {
                    Write-Host ("  [提示] 下载文件校验未通过（可能遇到网络代理或拦截页面），尝试下一个源..." ) -ForegroundColor Yellow
                    continue
                }
                Write-Host "  [OK] 下载完成，正在静默安装 Python 3.12（免管理员权限，自动加入 PATH）..." -ForegroundColor Green
                $proc = Start-Process -FilePath $tmpInstaller -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_test=0 Include_pip=1 SimpleInstall=1" -Wait -PassThru
                if ($proc.ExitCode -eq 0) {
                    Write-Host "  [OK] Python 3.12 安装完成！" -ForegroundColor Green
                    return $true
                } else {
                    Write-Host ("  [警告] Python 安装程序返回错误码 {0}。" -f $proc.ExitCode) -ForegroundColor Yellow
                }
            } catch {
                Write-Host ("  [提示] 从 {0} 下载/安装失败: {1}" -f $item.Name, $_.Exception.Message) -ForegroundColor Yellow
            } finally {
                if (Test-Path -LiteralPath $tmpInstaller) {
                    Remove-Item -LiteralPath $tmpInstaller -Force -ErrorAction SilentlyContinue
                }
            }
        }
    }

    # Fallback: winget
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if ($winget) {
        Write-Host "  正在尝试通过 winget 安装 Python 3.12..." -ForegroundColor Cyan
        & $winget.Source install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
        if ($LASTEXITCODE -eq 0) {
            Write-Host "  [OK] winget 安装 Python 3.12 完成！" -ForegroundColor Green
            return $true
        }
    }
    return $false
}

# =====================================================================
# [1/4] Install Skill FIRST (zero Python dependency!)
# =====================================================================
Write-Host "[1/4] 正在自动安装 Skill 到本机 AI 工具目录（免手动复制）..." -ForegroundColor White
$targets = @(
    @{ Check = (Join-Path $env:USERPROFILE ".codex");              Dst = (Join-Path $env:USERPROFILE ".codex\skills\$SkillName");              Label = "Codex" },
    @{ Check = (Join-Path $env:USERPROFILE ".claude");             Dst = (Join-Path $env:USERPROFILE ".claude\skills\$SkillName");             Label = "Claude Code" },
    @{ Check = (Join-Path $env:USERPROFILE ".gemini\antigravity"); Dst = (Join-Path $env:USERPROFILE ".gemini\config\skills\$SkillName");      Label = "Antigravity" },
    @{ Check = (Join-Path $env:USERPROFILE ".cursor");             Dst = (Join-Path $env:USERPROFILE ".cursor\skills\$SkillName");             Label = "Cursor" },
    @{ Check = (Join-Path $env:USERPROFILE ".dsh");                Dst = (Join-Path $env:USERPROFILE ".dsh\skills\$SkillName");                Label = "DSH Next" }
)

$installedLabels = New-Object System.Collections.Generic.List[string]
foreach ($t in $targets) {
    if (Test-Path -LiteralPath $t.Check) {
        if (Copy-SkillClean -Source $SrcDir -Target $t.Dst -Label $t.Label) {
            $installedLabels.Add($t.Label)
        }
    }
}
if ($installedLabels.Count -eq 0) {
    $fallbackDst = Join-Path $env:USERPROFILE ".agents\skills\$SkillName"
    if (Copy-SkillClean -Source $SrcDir -Target $fallbackDst -Label "通用 Agent 目录") {
        $installedLabels.Add("通用 Agent 目录")
    }
}
Write-Host ""

# =====================================================================
# [2/4] Detect existing Python 3.9+
# =====================================================================
Write-Host "[2/4] 正在检测本机 Python 3.9+ 环境..." -ForegroundColor White
$py = Find-WorkingPython
if ($py) {
    Write-Host ("  [OK] 已检测到 Python {0}: {1}" -f $py.Version, $py.RealExe) -ForegroundColor Green
} else {
    Write-Host "  [提示] 未检测到可用的 Python 3.9+，准备自动下载安装 Python $PyVersion..." -ForegroundColor Yellow
}
Write-Host ""

# =====================================================================
# [3/4] Auto-install Python 3.12 if missing (continues in same window!)
# =====================================================================
$pyReady = $false
if ($py) {
    $pyReady = $true
} else {
    Write-Host "[3/4] 正在自动安装 Python $PyVersion（国内镜像优先，无需关窗口重开）..." -ForegroundColor White
    $okInst = Install-Python312
    Refresh-EnvPath
    $py = Find-WorkingPython
    if (-not $py) {
        # Check exact default per-user path directly in case PATH hasn't propagated
        $defaultPy = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
        $py = Test-PythonCandidate -Exe $defaultPy
    }
    if ($py) {
        $pyReady = $true
        Write-Host ("  [OK] 已就绪 Python {0}: {1}" -f $py.Version, $py.RealExe) -ForegroundColor Green
    } else {
        Write-Host ""
        Write-Host "  [警告] 自动安装 Python 失败（可能处于离线/受限网络环境）。" -ForegroundColor Yellow
        Write-Host "         Skill 文件【已经安装好】，补装 Python 后重新双击本脚本即可补齐依赖：" -ForegroundColor Yellow
        Write-Host "         1. 打开 https://www.python.org/downloads/windows/" -ForegroundColor Yellow
        Write-Host "         2. 安装时底部【务必勾选】 Add python.exe to PATH" -ForegroundColor Yellow
        Write-Host "         3. 安装完成后重新双击本脚本" -ForegroundColor Yellow
        if (-not $okInst) {
            Write-Host "         （或先确认电脑可访问网络后再重试）" -ForegroundColor DarkGray
        }
    }
    Write-Host ""
}
if ($pyReady -and $py -and -not $okInst) {
    Write-Host "[3/4] 本机已有可用 Python，跳过下载安装。" -ForegroundColor DarkGray
    Write-Host ""
}

# =====================================================================
# [4/4] Install pip packages + self-check + MestReNova detection
# =====================================================================
$depsOk = $false
$mnovaMsg = "未检测"
if ($pyReady -and $py) {
    Write-Host "[4/4] 正在安装依赖包（python-docx / numpy / Pillow / PyMuPDF）..." -ForegroundColor White
    $pipSources = @(
        @{ Name = "清华镜像源"; Args = @("-i", "https://pypi.tuna.tsinghua.edu.cn/simple") },
        @{ Name = "阿里云镜像源"; Args = @("-i", "https://mirrors.aliyun.com/pypi/simple/", "--trusted-host", "mirrors.aliyun.com") },
        @{ Name = "PyPI 官方源"; Args = @() }
    )
    foreach ($src in $pipSources) {
        Write-Host ("  尝试通过 {0} 安装..." -f $src.Name) -ForegroundColor Cyan
        $pipArgs = @()
        $pipArgs += $py.Args
        $pipArgs += @("-m", "pip", "install", "--disable-pip-version-check", "--timeout", "30", "--retries", "2", "-r", $ReqFile)
        $pipArgs += $src.Args
        & $py.Exe @pipArgs
        if ($LASTEXITCODE -eq 0) {
            $depsOk = $true
            break
        }
        Write-Host ("  [提示] {0} 安装失败，尝试下一个源..." -f $src.Name) -ForegroundColor Yellow
    }

    if ($depsOk) {
        Write-Host ""
        Write-Host "  正在进行环境自检..." -ForegroundColor White
        $checkOut = & $py.Exe @($py.Args) -c "import docx, numpy, PIL, fitz; print('OK')" 2>$null
        if ($LASTEXITCODE -eq 0 -and ("$checkOut").Trim() -eq "OK") {
            Write-Host "  [OK] 全部 4 个 Python 依赖包加载正常！" -ForegroundColor Green
        } else {
            $depsOk = $false
            Write-Host "  [警告] 依赖包导入自检未通过，请截图反馈。" -ForegroundColor Red
        }

        $env:EDIT_SI_SCRIPTS_DIR = $ScriptsDir
        $mnovaCheck = & $py.Exe @($py.Args) -c "import os, sys; sys.path.insert(0, os.environ['EDIT_SI_SCRIPTS_DIR']); from prepare_nmr_assets import find_mnova_exe; p = find_mnova_exe(); print(p if p else '')" 2>$null
        $env:EDIT_SI_SCRIPTS_DIR = $null
        $mnovaPath = ("$mnovaCheck").Trim()
        if ($LASTEXITCODE -eq 0 -and $mnovaPath) {
            $mnovaMsg = "已检测到: $mnovaPath"
            Write-Host "  [OK] 已检测到 MestReNova: $mnovaPath" -ForegroundColor Green
        } else {
            $mnovaMsg = "未检测到（仅导出 .mnova 需 MestReNova 14+，HRMS/IR/ECD/单晶/Bruker 不受影响）"
            Write-Host "  [提示] $mnovaMsg" -ForegroundColor Yellow
        }
    } else {
        Write-Host "  [警告] 依赖安装未成功（可能离线或网络受限）。Skill 已装好，联网后重新双击即可。" -ForegroundColor Red
    }
} else {
    Write-Host "[4/4] 暂未检测到 Python，跳过依赖安装与自检。" -ForegroundColor DarkGray
}

# =====================================================================
# Summary
# =====================================================================
Write-Host ""
Write-Host "========================================================================" -ForegroundColor Cyan
if ($installedLabels.Count -gt 0 -and $pyReady -and $depsOk) {
    Write-Host "  全部安装完成！请【重启你的 AI 软件】，即可直接使用。" -ForegroundColor Green
    Write-Host ("  已安装 AI 工具: {0}" -f ($installedLabels -join " / ")) -ForegroundColor Green
    Write-Host ("  Python 环境:    {0} ({1})" -f $py.Version, $py.RealExe) -ForegroundColor Green
    Write-Host ("  MestReNova:     {0}" -f $mnovaMsg) -ForegroundColor White
    Write-Host ""
    Write-Host '  示例话术: "A文件夹是核磁，B是高分辨，C是单晶，帮我整成毕业论文格式"' -ForegroundColor White
    Write-Host "========================================================================" -ForegroundColor Cyan
    exit 0
} else {
    Write-Host "  安装部分完成，请查看上方黄色/红色提示后重试：" -ForegroundColor Yellow
    Write-Host ("  Skill 安装状态: {0}" -f $(if ($installedLabels.Count -gt 0) { "已安装 (" + ($installedLabels -join " / ") + ")" } else { "未安装" })) -ForegroundColor White
    Write-Host ("  Python 状态:    {0}" -f $(if ($pyReady) { "已就绪 (" + $py.Version + ")" } else { "未安装" })) -ForegroundColor White
    Write-Host ("  依赖包状态:     {0}" -f $(if ($depsOk) { "全部正常" } else { "待安装" })) -ForegroundColor White
    Write-Host "========================================================================" -ForegroundColor Cyan
    exit 1
}
