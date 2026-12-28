# Distribution and Repo default to the WSL distribution and repository this launcher was started from:
# start-desktop-control.sh passes them as JEV_WSL_DISTRO / JEV_WSL_REPO, and a launcher opened from a
# \\wsl.localhost\<distro>\... path derives them from its own location. Explicit parameters always win.
# -NoDashboard skips opening the dashboard tab in the browser; everything else runs as usual.
# The ChatGPT desktop app and windows-bridge.ps1, which operates it, run on a separate Windows desktop that is
# never shown. -NoBridge starts neither. -Bridge is the old name of what is now the default and changes nothing.
param(
    [string]$Distribution = '',
    [string]$Repo = '',
    [ValidateRange(1,65535)][int]$Port = 8765,
    [string]$ComposerId = '',
    [string]$SendId = '',
    [string]$Projects = '',
    [switch]$Inspect,
    [switch]$NoDashboard,
    [switch]$NoBridge,
    [switch]$Bridge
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

# Full path of the desktop app: from a running process, otherwise from the installed package.
function Get-ChatGptPath {
    $path = Get-Process -Name ChatGPT -ErrorAction SilentlyContinue | Where-Object Path | Select-Object -First 1 -ExpandProperty Path
    if ($path) { return $path }
    foreach ($package in @(Get-AppxPackage -Name OpenAI.* | Sort-Object { [version]$_.Version } -Descending)) {
        foreach ($application in @((Get-AppxPackageManifest $package).Package.Applications.Application)) {
            if ([string]$application.Executable -match '(?:^|[\\/])ChatGPT\.exe\z') {
                return (Join-Path $package.InstallLocation $application.Executable.Replace('/', '\'))
            }
        }
    }
    throw 'the ChatGPT desktop app is not installed'
}

# Ends a ChatGPT the user has open, only after a yes in this console. Throws with the reason otherwise.
function Close-UserChatGpt([bool]$Interactive) {
    $running = 'ChatGPT is already open and only one copy can run'
    if (-not (Get-Process -Name ChatGPT -ErrorAction SilentlyContinue)) { return }
    if (-not $Interactive) { throw "$running. This console cannot ask whether to close it" }
    Write-Host 'ChatGPT is already open. To run it hidden for the bridge it has to be closed first; unsent text in it may be lost.'
    Write-Host 'Close ChatGPT now? (y/N) ' -NoNewline   # Read-Host shows no prompt of its own when input is a pipe
    try { $answer = Read-Host } catch { $answer = '' }
    if ($answer -notmatch '^\s*(?:y|yes)\s*\z') { throw "$running, and it was left open" }
    foreach ($process in @(Get-Process -Name ChatGPT -ErrorAction SilentlyContinue)) {
        if ($process.MainWindowHandle -ne [IntPtr]::Zero) { [void]$process.CloseMainWindow() }
    }
    for ($attempt = 0; $attempt -lt 20 -and (Get-Process -Name ChatGPT -ErrorAction SilentlyContinue); $attempt++) { Start-Sleep -Milliseconds 300 }
    # Closing the window usually leaves the app running in the background.
    Get-Process -Name ChatGPT -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    for ($attempt = 0; $attempt -lt 10 -and (Get-Process -Name ChatGPT -ErrorAction SilentlyContinue); $attempt++) { Start-Sleep -Milliseconds 300 }
    if (Get-Process -Name ChatGPT -ErrorAction SilentlyContinue) { throw 'ChatGPT could not be closed' }
}

# Never contains the control key: that goes through the bridge's stdin.
function Get-BridgeCommand([string]$Script, [string]$Url, [string]$Inbox, [string]$ComposerId, [string]$SendId, [bool]$Inspect) {
    $command = 'powershell.exe -NoProfile -NonInteractive -STA -ExecutionPolicy Bypass -File'
    $values = @($Script, '-Url', $Url)
    if ($Inbox) { $values += '-Inbox', $Inbox }
    if ($ComposerId) { $values += '-ComposerId', $ComposerId }
    if ($SendId) { $values += '-SendId', $SendId }
    foreach ($value in $values) {
        if ($value -match '["\r\n]') { throw "Quotes and line breaks are not allowed in: $value" }
        $command += ' "' + $value.TrimEnd('\') + '"'
    }
    if ($Inspect) { return $command + ' -Inspect' }
    return $command + ' -KeyFromStdin'
}

# Starts the app, then the bridge, on the hidden desktop. Throws with the reason; the caller stops both.
function Start-HiddenChat([bool]$Interactive, [string]$BridgeCommand, [string]$Key) {
    $appPath = Get-ChatGptPath   # before closing: a running copy tells its own path
    Close-UserChatGpt $Interactive
    [JevHiddenDesktop]::Open("JevChat$PID")
    [void][JevHiddenDesktop]::Start("`"$appPath`"", $false)
    # A ChatGPT opened meanwhile would take over and end this one: the bridge starts only if ours stays.
    for ($attempt = 0; $attempt -lt 50; $attempt++) {
        if ([JevHiddenDesktop]::Shown) { throw 'a ChatGPT window appeared on your desktop' }
        if (-not [JevHiddenDesktop]::IsAppRunning()) { throw 'ChatGPT ended right after it was started' }
        Start-Sleep -Milliseconds 40
    }
    [void][JevHiddenDesktop]::Start($BridgeCommand, $true)
    if ($Key) { [JevHiddenDesktop]::Input.WriteLine($Key); [JevHiddenDesktop]::Input.Flush() }
}

# Watches until $Until is true, passing on what the bridge prints. Returns why the hidden app was stopped, or ''.
function Watch-HiddenChat([scriptblock]$Until) {
    $line = [JevHiddenDesktop]::Output.ReadLineAsync()
    while (-not (& $Until)) {
        if ([JevHiddenDesktop]::Shown) { return 'a ChatGPT window appeared on your desktop' }
        if (-not [JevHiddenDesktop]::IsAppRunning()) { [JevHiddenDesktop]::Stop(); return 'the hidden ChatGPT ended' }
        if ($line.IsCompleted) {
            if ($null -eq $line.Result) { [JevHiddenDesktop]::Stop(); return 'the bridge ended' }
            Write-Host $line.Result
            $line = [JevHiddenDesktop]::Output.ReadLineAsync()
            continue
        }
        Start-Sleep -Milliseconds 40
    }
    return ''
}

Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using Microsoft.Win32.SafeHandles;

// A separate Win32 desktop that is never switched to, and a job that ends everything started on it with the launcher.
public static class JevHiddenDesktop {
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct StartupInfo {
        public int Size; public string Reserved, Desktop, Title;
        public int X, Y, Width, Height, CharsX, CharsY, Fill, Flags;
        public short Show, Reserved2Size; public IntPtr Reserved2, Input, Output, Error;
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct ProcessInfo { public IntPtr Process, Thread; public int ProcessId, ThreadId; }
    [StructLayout(LayoutKind.Sequential)]
    private struct ExtendedLimits {   // JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        public long ProcessTime, JobTime; public uint LimitFlags;
        public UIntPtr MinSet, MaxSet; public uint ActiveProcesses; public UIntPtr Affinity; public uint Priority, Scheduling;
        public ulong Io1, Io2, Io3, Io4, Io5, Io6; public UIntPtr ProcessMemory, JobMemory, PeakProcess, PeakJob;
    }
    private delegate bool WindowCallback(IntPtr window, IntPtr extra);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr CreateDesktop(string name, IntPtr device, IntPtr mode, int flags, uint access, IntPtr security);
    [DllImport("user32.dll")] private static extern bool EnumDesktopWindows(IntPtr desktop, WindowCallback callback, IntPtr extra);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll")] private static extern int GetWindowThreadProcessId(IntPtr window, out int process);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool CreateProcess(string file, StringBuilder command, IntPtr processSecurity, IntPtr threadSecurity, bool inherit,
        uint flags, IntPtr environment, string directory, ref StartupInfo startup, out ProcessInfo process);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern IntPtr CreateJobObject(IntPtr security, string name);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool SetInformationJobObject(IntPtr job, int kind, ref ExtendedLimits limits, int size);
    [DllImport("kernel32.dll", SetLastError = true)] private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll")] private static extern bool TerminateJobObject(IntPtr job, uint code);
    [DllImport("kernel32.dll")] private static extern bool TerminateProcess(IntPtr process, uint code);
    [DllImport("kernel32.dll")] private static extern bool IsProcessInJob(IntPtr process, IntPtr job, out bool result);
    [DllImport("kernel32.dll")] private static extern uint ResumeThread(IntPtr thread);
    [DllImport("kernel32.dll")] private static extern IntPtr OpenProcess(uint access, bool inherit, int process);
    [DllImport("kernel32.dll")] private static extern uint WaitForSingleObject(IntPtr handle, uint milliseconds);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    private static extern bool QueryFullProcessImageName(IntPtr process, uint flags, StringBuilder path, ref int size);
    [DllImport("kernel32.dll")] private static extern bool CloseHandle(IntPtr handle);
    [DllImport("kernel32.dll", SetLastError = true)] private static extern bool CreatePipe(out IntPtr read, out IntPtr write, IntPtr security, int size);
    [DllImport("kernel32.dll", SetLastError = true)] private static extern bool SetHandleInformation(IntPtr handle, uint mask, uint flags);

    private static IntPtr desktop, job, app;
    private static string desktopName;
    public static volatile bool Shown;   // set by Watch, which has already stopped everything by then
    public static StreamWriter Input;    // the bridge's stdin: carries the control key, so it is in no command line or file
    public static StreamReader Output;

    private static void Require(bool ok, string step) {
        if (!ok) throw new InvalidOperationException(step + " failed (Windows error " + Marshal.GetLastWin32Error() + ").");
    }

    public static void Open(string name) {
        desktopName = name;
        desktop = CreateDesktop(name, IntPtr.Zero, IntPtr.Zero, 0, 0x10000000, IntPtr.Zero);
        Require(desktop != IntPtr.Zero, "CreateDesktop");
        job = CreateJobObject(IntPtr.Zero, null);
        Require(job != IntPtr.Zero, "CreateJobObject");
        ExtendedLimits limits = new ExtendedLimits();
        limits.LimitFlags = 0x2000;   // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: also covers a launcher that is killed
        Require(SetInformationJobObject(job, 9, ref limits, Marshal.SizeOf(typeof(ExtendedLimits))), "SetInformationJobObject");
    }

    public static int Start(string command, bool piped) {
        StartupInfo startup = new StartupInfo();
        startup.Size = Marshal.SizeOf(typeof(StartupInfo));
        startup.Desktop = "WinSta0\\" + desktopName;
        IntPtr keyRead = IntPtr.Zero, keyWrite = IntPtr.Zero, logRead = IntPtr.Zero, logWrite = IntPtr.Zero;
        if (piped) {
            Require(CreatePipe(out keyRead, out keyWrite, IntPtr.Zero, 0) && CreatePipe(out logRead, out logWrite, IntPtr.Zero, 0), "CreatePipe");
            Require(SetHandleInformation(keyRead, 1, 1) && SetHandleInformation(logWrite, 1, 1), "SetHandleInformation");
            startup.Flags = 0x100; startup.Input = keyRead; startup.Output = logWrite; startup.Error = logWrite;
        }
        ProcessInfo process;
        // CREATE_SUSPENDED: nothing runs before it is in the job. CREATE_NO_WINDOW for the console bridge.
        bool ok = CreateProcess(null, new StringBuilder(command), IntPtr.Zero, IntPtr.Zero, piped, piped ? 0x08000004u : 4u,
            IntPtr.Zero, null, ref startup, out process);
        int error = Marshal.GetLastWin32Error();
        if (piped) {
            CloseHandle(keyRead); CloseHandle(logWrite);
            Input = new StreamWriter(new FileStream(new SafeFileHandle(keyWrite, true), FileAccess.Write), new UTF8Encoding(false));
            Output = new StreamReader(new FileStream(new SafeFileHandle(logRead, true), FileAccess.Read), Encoding.UTF8);
        }
        if (!ok) throw new InvalidOperationException("CreateProcess failed (Windows error " + error + ").");
        if (!AssignProcessToJobObject(job, process.Process)) {
            error = Marshal.GetLastWin32Error();
            TerminateProcess(process.Process, 1);
            CloseHandle(process.Thread); CloseHandle(process.Process);
            throw new InvalidOperationException("AssignProcessToJobObject failed (Windows error " + error + ").");
        }
        if (!piped) {
            // Its own thread: a blocked console or a slow request must not delay it.
            Thread watch = new Thread(Watch);
            watch.IsBackground = true;
            watch.Start();
        }
        ResumeThread(process.Thread);
        CloseHandle(process.Thread);
        if (piped) CloseHandle(process.Process); else app = process.Process;
        return process.ProcessId;
    }

    // False once the app has exited, also when it handed over to a ChatGPT that was already running.
    public static bool IsAppRunning() { return app != IntPtr.Zero && WaitForSingleObject(app, 0) == 0x102; }

    private static bool IsChatGpt(int id) {
        IntPtr process = OpenProcess(0x1000, false, id);
        if (process == IntPtr.Zero) return false;
        try {
            bool started;
            if (job != IntPtr.Zero && IsProcessInJob(process, job, out started) && started) return true;
            StringBuilder path = new StringBuilder(1024);
            int size = path.Capacity;
            return QueryFullProcessImageName(process, 0, path, ref size) &&
                path.ToString().EndsWith("\\ChatGPT.exe", StringComparison.OrdinalIgnoreCase);
        } finally { CloseHandle(process); }
    }

    // True when a window of ChatGPT, or of anything started here, is visible on the caller's (the user's) desktop.
    public static bool IsShown() {
        HashSet<int> owners = new HashSet<int>();
        EnumDesktopWindows(IntPtr.Zero, delegate(IntPtr window, IntPtr extra) {
            int id;
            if (IsWindowVisible(window)) { GetWindowThreadProcessId(window, out id); owners.Add(id); }
            return true;
        }, IntPtr.Zero);
        foreach (int id in owners) {
            if (IsChatGpt(id)) return true;
        }
        return false;
    }

    private static void Watch() {
        while (!IsShown()) Thread.Sleep(30);
        Shown = true;
        Stop();
    }

    public static void Stop() { if (job != IntPtr.Zero) TerminateJobObject(job, 0); }
}
'@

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

$url = "http://127.0.0.1:$Port"
$bridgeScript = Join-Path $PSScriptRoot 'windows-bridge.ps1'
# start-desktop-control.sh says whether it has a terminal: some WSL terminals reach Windows as a pipe.
$interactive = -not [Console]::IsInputRedirected -or $env:JEV_WSL_TTY -eq '1'
if ($Inspect) {
    try {
        Start-HiddenChat $interactive (Get-BridgeCommand $bridgeScript $url '' $ComposerId $SendId $true) ''
        $ended = Watch-HiddenChat { $false }
        if ($ended -ne 'the bridge ended') { throw "Inspection stopped: $ended." }
    } finally { [JevHiddenDesktop]::Stop() }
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

    $inbox = Get-WslUncPath -Distribution $Distribution -Path (Join-RepoPath -Repo $Repo -Child 'agent-monitor/inbox')
    $hidden = $false
    $blocked = ''
    if (-not $NoBridge) {
        try {
            Start-HiddenChat $interactive (Get-BridgeCommand $bridgeScript $url $inbox $ComposerId $SendId $false) $token
            $hidden = $true
        } catch {
            [JevHiddenDesktop]::Stop()
            $blocked = $_.Exception.Message
        }
    }
    if (-not $NoDashboard) {
        # A one-time ticket instead of the control key: the address is on the browser's command line.
        $ticket = (Invoke-RestMethod -Uri "$url/api/control" -Method Post -Headers @{ 'X-JEV-Control' = $token } `
            -ContentType 'application/json' -Body '{"action":"ticket"}' -TimeoutSec 5).ticket
        Start-Process "$url/open/$ticket"
    }
    Write-Host "Agent Monitor is running at $url. Press Ctrl+C to stop."
    if ($hidden) {
        Write-Host 'ChatGPT runs hidden for the bridge and shows no window. To use it yourself, press Ctrl+C here and open ChatGPT as usual.'
        $blocked = Watch-HiddenChat { $process.HasExited }
    }
    if ($blocked) {
        Write-Warning "The ChatGPT bridge is not running: $blocked. The page uses copy and paste instead. Start the launcher again to retry."
    }
    while (-not $process.HasExited) { Start-Sleep -Milliseconds 500 }
} finally {
    [JevHiddenDesktop]::Stop()   # ends only the app and bridge started here
    if ($started -and -not $process.HasExited) {
        $process.StandardInput.Close()
        [void]$process.WaitForExit(4000)
    }
    $process.Dispose()
}
