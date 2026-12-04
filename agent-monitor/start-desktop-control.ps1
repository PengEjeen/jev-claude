param(
    [ValidatePattern('^[A-Za-z0-9._-]+$')][string]$Distribution = 'Ubuntu-22.04',
    [ValidatePattern('^/[^"\r\n]+$')][string]$Repo = '/home/pengejeen/myport/jev-claude',
    [ValidateRange(1,65535)][int]$Port = 8765,
    [string]$ComposerId = '',
    [string]$SendId = '',
    [string]$Projects = '',
    [switch]$Inspect
)

$ErrorActionPreference = 'Stop'
if ([Threading.Thread]::CurrentThread.GetApartmentState() -ne 'STA') {
    throw 'Start this launcher with powershell.exe -STA.'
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
$arguments = "--distribution $Distribution --exec python3 `"$Repo/agent-monitor/server.py`" --port $Port --control --control-key-stdin"
$precon = '/home/pengejeen/p6-ai-precon'
$wslRoot = '\\wsl.localhost\' + $Distribution
$extraProjects = @($Projects -split ';' | Where-Object { $_ })
foreach ($project in $extraProjects) {
    if ($project -notmatch '^[a-zA-Z0-9_-]+=/[^"\r\n]+$') { throw 'Use -Projects with entries in ALIAS=/project/path form.' }
    $arguments += " --project `"$project`""
}
if (-not ($extraProjects -like 'p6-ai-precon=*') -and
    (Test-Path ($wslRoot + $precon.Replace('/', '\')) -PathType Container)) {
    $arguments += " --project p6-ai-precon=$precon"
}
$process.StartInfo.Arguments = $arguments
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

    Start-Process "$url/#control=$token"
    $secureKey = ConvertTo-SecureString -String $token -AsPlainText -Force
    $inbox = $wslRoot + ($Repo + '/agent-monitor/inbox').Replace('/', '\')
    & (Join-Path $PSScriptRoot 'windows-bridge.ps1') -Url $url -Inbox $inbox `
        -ControlKey $secureKey -ComposerId $ComposerId -SendId $SendId
} finally {
    if ($started -and -not $process.HasExited) {
        $process.StandardInput.Close()
        [void]$process.WaitForExit(4000)
    }
    $process.Dispose()
}
