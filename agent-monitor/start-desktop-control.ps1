# Distribution and Repo default to the WSL distribution and repository this launcher was started from:
# start-desktop-control.sh passes them as JEV_WSL_DISTRO / JEV_WSL_REPO, and a launcher opened from a
# \\wsl.localhost\<distro>\... path derives them from its own location. Explicit parameters always win.
# -NoDashboard skips opening the dashboard tab in the browser; everything else runs as usual.
param(
    [string]$Distribution = '',
    [string]$Repo = '',
    [ValidateRange(1,65535)][int]$Port = 8765,
    [string]$ComposerId = '',
    [string]$SendId = '',
    [string]$Projects = '',
    [switch]$Inspect,
    [switch]$NoDashboard
)

# Precedence: explicit parameter ($null when not given; an explicit empty value is rejected), then the
# launcher's own \\wsl.localhost\<distro>\... location, then the environment set by start-desktop-control.sh.
function Resolve-LaunchTarget($Distribution, $Repo, [string]$ScriptRoot, [string]$EnvDistribution, [string]$EnvRepo) {
    $uncDistribution = ''
    $uncRepo = ''
    if ($ScriptRoot -match '^\\\\(?:wsl\.localhost|wsl\$)\\([^\\]+)((?:\\[^\\]+)*)\\agent-monitor\\?\z') {
        $uncDistribution = $Matches[1]
        $uncRepo = $Matches[2].Replace('\', '/')
        if (-not $uncRepo) { $uncRepo = '/' }
    }
    $resolvedDistribution = if ($null -ne $Distribution) { [string]$Distribution } elseif ($uncDistribution) { $uncDistribution } else { $EnvDistribution }
    $resolvedRepo = if ($null -ne $Repo) { [string]$Repo } elseif ($uncRepo) { $uncRepo } else { $EnvRepo }
    if (-not $resolvedDistribution) { throw 'Could not tell which WSL distribution to use. Run start-desktop-control.sh from WSL or pass -Distribution.' }
    if (-not $resolvedRepo) { throw 'Could not tell where the repository is. Run start-desktop-control.sh from WSL or pass -Repo /path/to/repo.' }
    if ($resolvedDistribution -cnotmatch '^[A-Za-z0-9._-]+\z') { throw "Invalid WSL distribution name: $resolvedDistribution" }
    # \p{Cc} covers CR, LF, tab and U+0085; U+2028/U+2029 are the remaining Unicode line breaks.
    if ($resolvedRepo -notmatch '^/[^"''\p{Cc}\u2028\u2029]*\z') { throw "Repo must be an absolute WSL path without quotes, control characters or line breaks: $resolvedRepo" }
    return @{ Distribution = $resolvedDistribution; Repo = $resolvedRepo }
}

function Join-RepoPath([string]$Repo, [string]$Child) {
    return $Repo.TrimEnd('/') + '/' + $Child
}

function Get-WslUncPath([string]$Distribution, [string]$Path) {
    return '\\wsl.localhost\' + $Distribution + $Path.Replace('/', '\')
}

function Get-MonitorArguments([string]$Distribution, [string]$Repo, [int]$Port, [string]$Projects) {
    $server = Join-RepoPath -Repo $Repo -Child 'agent-monitor/server.py'
    $arguments = "--distribution $Distribution --exec python3 `"$server`" --port $Port --control --control-key-stdin"
    foreach ($project in @($Projects -split ';' | Where-Object { $_ })) {
        if ($project -notmatch '^[a-zA-Z0-9_-]+=/[^"\r\n]+$') { throw 'Use -Projects with entries in ALIAS=/project/path form.' }
        $arguments += " --project `"$project`""
    }
    return $arguments
}

$ErrorActionPreference = 'Stop'
if ([Threading.Thread]::CurrentThread.GetApartmentState() -ne 'STA') {
    throw 'Start this launcher with powershell.exe -STA.'
}

$envDistribution = [string]$env:JEV_WSL_DISTRO
if (-not $envDistribution) { $envDistribution = [string]$env:WSL_DISTRO_NAME }
if (-not $Inspect) {  # -Inspect only talks to the ChatGPT window and needs neither
    $target = Resolve-LaunchTarget -Distribution $PSBoundParameters['Distribution'] -Repo $PSBoundParameters['Repo'] -ScriptRoot $PSScriptRoot `
        -EnvDistribution $envDistribution -EnvRepo ([string]$env:JEV_WSL_REPO)
    $Distribution = $target.Distribution
    $Repo = $target.Repo
}

if (-not (Get-Process -Name ChatGPT -ErrorAction SilentlyContinue)) {
    $app = Get-StartApps | Where-Object Name -eq 'ChatGPT' | Select-Object -First 1
    if (-not $app) { throw 'Install or open the Windows ChatGPT desktop app, then run the launcher again.' }
    Start-Process explorer.exe ('shell:AppsFolder\' + $app.AppID)
}

$url = "http://127.0.0.1:$Port"
if ($Inspect) {
    & (Join-Path $PSScriptRoot 'windows-bridge.ps1') -Url $url -ComposerId $ComposerId -SendId $SendId -Inspect
    return
}
$bytes = New-Object byte[] 32
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
$token = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')

$process = New-Object System.Diagnostics.Process
$process.StartInfo.FileName = Join-Path $env:WINDIR 'System32\wsl.exe'
$process.StartInfo.Arguments = Get-MonitorArguments -Distribution $Distribution -Repo $Repo -Port $Port -Projects $Projects
$process.StartInfo.UseShellExecute = $false
$process.StartInfo.RedirectStandardInput = $true
$started = $false
try {
    $started = $process.Start()
    if (-not $started) { throw 'WSL process did not start.' }
    $process.StandardInput.WriteLine($token)
    $process.StandardInput.Flush()

    $deadline = [DateTime]::UtcNow.AddSeconds(18)
    $ready = $false
    while ([DateTime]::UtcNow -lt $deadline -and -not $process.HasExited) {
        try {
            $state = Invoke-RestMethod -Uri "$url/api/control" -Method Post `
                -Headers @{ 'X-JEV-Control' = $token } -ContentType 'application/json' `
                -Body '{"action":"state"}' -TimeoutSec 2
            if ($null -ne $state.projects) { $ready = $true; break }
        } catch { Start-Sleep -Milliseconds 350 }
    }
    if (-not $ready) { throw "Agent Monitor could not start on port $Port. An existing monitor may already be using it." }

    if (-not $NoDashboard) {
        Start-Process "$url/#control=$token"
    }
    $secureKey = ConvertTo-SecureString -String $token -AsPlainText -Force
    $inbox = Get-WslUncPath -Distribution $Distribution -Path (Join-RepoPath -Repo $Repo -Child 'agent-monitor/inbox')
    & (Join-Path $PSScriptRoot 'windows-bridge.ps1') -Url $url -Inbox $inbox `
        -ControlKey $secureKey -ComposerId $ComposerId -SendId $SendId
} finally {
    if ($started -and -not $process.HasExited) {
        $process.StandardInput.Close()
        [void]$process.WaitForExit(4000)
    }
    $process.Dispose()
}
