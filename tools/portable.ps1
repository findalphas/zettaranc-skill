# Windows PowerShell 5.1。只运行项目代码，不更改用户技能、系统路径和执行策略。
param([switch]$Portable,[switch]$Check)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = [IO.Path]::GetDirectoryName($PSScriptRoot)
$privatePath = Join-Path $root 'private'
$hashes = @{
    'amd64' = '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
    'arm64' = 'e3468b4af2bec7dd6390a271f347213b1a18658b0bf33a9d2b73554a2fba536e'
    'win32' = 'f1543601436a99754e06c366269424551fe78fd204a17d08b159ff6e64ac0128'
}

function Assert-ZettaPath([string]$Path) {
    if (([IO.File]::GetAttributes($Path) -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "目录或文件是外部链接，已停止使用 $Path"
    }
}

function Get-ZettaSha([IO.Stream]$Stream) {
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($algorithm.ComputeHash($Stream)).Replace('-','').ToLowerInvariant() }
    finally { $algorithm.Dispose() }
}

function Save-ZettaArchive([string]$Link,[string]$Path,[string]$Expected) {
    Write-Host "首次使用需要从 Python 官网下载约 12 MB，仅保存在项目的 private 目录。"
    Write-Host $Link
    Write-Host "预期 SHA-256 $Expected"
    $answer = Read-Host '同意下载并使用这个便携版 Python 吗？输入 Y 同意，直接回车取消'
    if ($answer -ne 'Y') { throw '已取消。未下载任何文件。' }
    Add-Type -AssemblyName System.Net.Http
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    # Windows PowerShell 5.1 中的旧版 HttpClient 不一定读取环境变量。
    $direct = @($env:NO_PROXY -split ',' | ForEach-Object { $_.Trim().TrimStart('.') })
    if ($env:HTTPS_PROXY -and $direct -notcontains '*' -and $direct -notcontains 'python.org' -and $direct -notcontains 'www.python.org') {
        $proxyUri = $null
        if (-not [Uri]::TryCreate($env:HTTPS_PROXY,[UriKind]::Absolute,[ref]$proxyUri) -or
            $proxyUri.Scheme -notin @('http','https') -or $proxyUri.UserInfo) {
            throw '请使用系统代理或将官网压缩包保存至 private，再离线运行。'
        }
        $handler.Proxy = [Net.WebProxy]::new($proxyUri)
    }
    $client = [Net.Http.HttpClient]::new($handler)
    $file = Join-Path $privatePath ([Guid]::NewGuid().ToString('N')+'.part')
    try {
        $client.Timeout = [TimeSpan]::FromSeconds(90)
        $client.MaxResponseContentBufferSize = 16000000
        try {
            $blob = $client.GetByteArrayAsync($Link).GetAwaiter().GetResult()
        } catch {
            Write-Host '无法通过系统网络连接到 Python 官网。请用浏览器从上方官网地址下载原 ZIP，保持证书验证开启。'
            Write-Host $_.Exception.GetBaseException().Message
            $choice = Read-Host '将已下载 ZIP 拖入这里或粘贴完整文件路径后回车。直接回车可退出'
            if (-not $choice) { throw "也可手工保存到 $Path 后重新启动。" }
            $choice = $choice.Trim().Trim('"')
            if ($choice -notmatch '^[A-Za-z]:\\.+\.zip$' -or -not [IO.File]::Exists($choice)) {
                throw '请选择本机 ZIP 文件。'
            }
            Assert-ZettaPath $choice
            if ([IO.FileInfo]::new($choice).Length -gt 16000000) { throw '压缩包过大，已停止。' }
            $blob = [IO.File]::ReadAllBytes($choice)
        }
        $memory = [IO.MemoryStream]::new($blob)
        try {
            if ((Get-ZettaSha $memory) -ne $Expected) { throw '下载内容的 SHA-256 不匹配，拒绝执行。' }
        } finally { $memory.Dispose() }
        $output = [IO.File]::Open($file,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        try { $output.Write($blob,0,$blob.Length) } finally { $output.Dispose() }
        [IO.File]::Move($file,$Path)
    } finally { $client.Dispose() }
}

function Get-ZettaRuntime {
    if ([Environment]::OSVersion.Version.Major -lt 10) {
        throw '此版本便携 Python 3.14 需要受支持的 Windows 系统。请升级系统或改用支持 Python 3.14 的电脑。'
    }
    $cpu = $env:PROCESSOR_ARCHITEW6432
    if (-not $cpu) { $cpu = $env:PROCESSOR_ARCHITECTURE }
    $arch = switch ($cpu) {
        'AMD64' { 'amd64' }
        'ARM64' { 'arm64' }
        'x86'   { 'win32' }
        default { throw '未识别系统架构。请安装适用的 Python 3.14 或更高版本。' }
    }
    $base = 'python-3.14.11-embed-'+$arch
    $path = Join-Path $privatePath ($base+'.zip')
    $runtime = Join-Path $privatePath $base
    $expected = $hashes[$arch]
    $link = "https://www.python.org/ftp/python/3.14.11/$base.zip"
    [void][IO.Directory]::CreateDirectory($privatePath)
    Assert-ZettaPath $privatePath
    if (-not [IO.File]::Exists($path)) { Save-ZettaArchive $link $path $expected }
    Assert-ZettaPath $path
    Add-Type -AssemblyName System.IO.Compression
    $zipFile = [IO.File]::OpenRead($path)
    try {
        if ((Get-ZettaSha $zipFile) -ne $expected) { throw "缓存压缩包的 SHA-256 不符，请先移走 $path" }
        $zipFile.Position = 0
        $archive = [IO.Compression.ZipArchive]::new($zipFile,[IO.Compression.ZipArchiveMode]::Read,$true)
        try {
            $create = -not [IO.Directory]::Exists($runtime)
            $dir = $runtime
            if ($create) {
                $dir = Join-Path $privatePath ('stage-'+[Guid]::NewGuid().ToString('N'))
                [void][IO.Directory]::CreateDirectory($dir)
            }
            Assert-ZettaPath $dir
            foreach ($entry in $archive.Entries) {
                if ($entry.FullName -notmatch '^[a-zA-Z0-9_][a-zA-Z0-9_.-]+$') { throw '压缩包目录结构异常。' }
                $destination = Join-Path $dir $entry.FullName
                $data = [IO.MemoryStream]::new()
                try {
                    if ($entry.FullName -eq 'python314._pth') {
                        # 目录相对 private/python-3.14.11-embed-架构，移动整个项目后仍可使用。
                        $lines = @('python314.zip','.','..\..','..\..\zettaranc-research\scripts','..\..\tools','')
                        $content = [Text.Encoding]::ASCII.GetBytes(($lines -join [Environment]::NewLine))
                        $data.Write($content,0,$content.Length)
                    } else {
                        $original = $entry.Open()
                        try { $original.CopyTo($data) } finally { $original.Dispose() }
                    }
                    if ($create) {
                        $output = [IO.File]::Open($destination,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
                        try { $data.Position = 0; $data.CopyTo($output) } finally { $output.Dispose() }
                    }
                    Assert-ZettaPath $destination
                    $current = [IO.File]::OpenRead($destination)
                    try {
                        $data.Position = 0
                        if ((Get-ZettaSha $data) -ne (Get-ZettaSha $current)) { throw "便携文件校验失败 $destination" }
                    } finally { $current.Dispose() }
                } finally { $data.Dispose() }
            }
            if ([IO.Directory]::GetFileSystemEntries($dir).Length -ne $archive.Entries.Count) {
                throw "便携解释器目录包含额外内容，已停止。请核对 $dir"
            }
            if ($create) { [IO.Directory]::Move($dir,$runtime) }
        } finally { $archive.Dispose() }
    } finally { $zipFile.Dispose() }
    Write-Host "Python 3.14.11 ($arch) 便携包及运行文件校验通过。"
    return Join-Path $runtime 'python.exe'
}

function Find-ZettaInstalled {
    # 只查询已注册运行时，不让 Python 启动器安装新版本。
    $launcher = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue
    if (-not $launcher -or $launcher.Source -match '\\Microsoft\\WindowsApps\\') { return }
    try { $paths = & $launcher.Source -0p 2>$null } catch { return }
    foreach ($line in $paths) {
        if ($line -match '([A-Za-z]:\\.*\\python\.exe)\s*$') {
            $exe = $Matches[1]
            if ($exe -notmatch '\\Microsoft\\WindowsApps\\' -and [IO.File]::Exists($exe)) {
                try { & $exe -I -S -B -c "import sys;sys.exit(sys.version_info[:2] < (3,14))" *> $null } catch { continue }
                if ($LASTEXITCODE -eq 0) { return $exe }
            }
        }
    }
}

try {
    $python = $null
    if (-not $Portable) { $python = Find-ZettaInstalled }
    if (-not $python) { $python = Get-ZettaRuntime }
    Push-Location -LiteralPath $root
    try {
        if ($Check) {
            & $python -I -B -X utf8 start.py --no-install
            if ($LASTEXITCODE -eq 0) { & $python -I -B -X utf8 start.py --no-install --check }
        } else {
            & $python -I -B -X utf8 start.py --workbench --open --no-install
        }
        $code = $LASTEXITCODE
    } finally { Pop-Location }
    exit $code
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    if ($_.Exception.InnerException) { Write-Host $_.Exception.GetBaseException().Message -ForegroundColor Red }
    exit 1
}
