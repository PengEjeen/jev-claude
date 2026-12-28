"""Portability of start-desktop-control.sh / start-desktop-control.ps1.

The shell launcher is run against a fake powershell.exe and wslpath, so nothing on the desktop starts.
The PowerShell tests load only the helper functions from the launcher (skipped without powershell.exe).
"""
import base64
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

MONITOR = Path(__file__).resolve().parent.parent
REPO = MONITOR.parent
PS1 = MONITOR / 'start-desktop-control.ps1'
SH = MONITOR / 'start-desktop-control.sh'

FAKE_POWERSHELL = '''#!/usr/bin/env bash
printf 'DISTRO=%s\\n' "${JEV_WSL_DISTRO-<unset>}"
printf 'REPO=%s\\n' "${JEV_WSL_REPO-<unset>}"
printf 'WSLENV=%s\\n' "${WSLENV-<unset>}"
printf 'TTY=%s\\n' "${JEV_WSL_TTY-<unset>}"
printf 'REPO_HEX=%s\\n' "$(printf %s "${JEV_WSL_REPO-}" | od -An -tx1 | tr -d ' \\n')"
for a in "$@"; do printf 'ARG=%s\\n' "$a"; done
'''
FAKE_WSLPATH = '''#!/usr/bin/env bash
printf 'C:\\\\fake%s\\n' "${2//\\//\\\\}"
'''


class ShellLauncherTest(unittest.TestCase):
    def run_launcher(self, env_extra, *args, cwd=None, script=None, raw=False):
        with tempfile.TemporaryDirectory() as bindir:
            for name, body in (('powershell.exe', FAKE_POWERSHELL), ('wslpath', FAKE_WSLPATH)):
                path = Path(bindir, name)
                path.write_text(body)
                path.chmod(0o755)
            env = {k: v for k, v in os.environ.items() if k not in ('WSL_DISTRO_NAME', 'WSLENV', 'JEV_WSL_DISTRO', 'JEV_WSL_REPO')}
            env['PATH'] = bindir + os.pathsep + env.get('PATH', '')
            env.update(env_extra)
            result = subprocess.run(['bash', script or str(SH), *args], capture_output=True, text=True, env=env, timeout=30, cwd=cwd)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        if raw:
            return dict(line.split('=', 1) for line in lines if line.startswith('REPO_HEX='))
        values = dict(line.split('=', 1) for line in lines if not line.startswith('ARG='))
        values['ARGS'] = [line[4:] for line in lines if line.startswith('ARG=')]
        return values

    def test_passes_distribution_and_repo_from_wsl(self):
        out = self.run_launcher({'WSL_DISTRO_NAME': 'Debian-test'})
        self.assertEqual(out['DISTRO'], 'Debian-test')
        self.assertEqual(out['REPO'], str(REPO))
        self.assertIn('JEV_WSL_DISTRO', out['WSLENV'].split(':'))
        self.assertIn('JEV_WSL_REPO', out['WSLENV'].split(':'))

    def test_keeps_existing_wslenv(self):
        out = self.run_launcher({'WSL_DISTRO_NAME': 'Debian-test', 'WSLENV': 'FOO/p'})
        self.assertEqual(out['WSLENV'].split(':')[0], 'FOO/p')

    def test_tells_windows_whether_there_is_a_terminal(self):
        out = self.run_launcher({'WSL_DISTRO_NAME': 'Debian-test'})   # stdout is a pipe here
        self.assertIn('JEV_WSL_TTY', out['WSLENV'].split(':'))
        self.assertEqual(out['TTY'], '0')

    def test_passes_arguments_through(self):
        out = self.run_launcher({'WSL_DISTRO_NAME': 'Debian-test'}, '-NoDashboard', '-Repo', '/srv/other', '-Port', '8766')
        self.assertEqual(out['ARGS'][-5:], ['-NoDashboard', '-Repo', '/srv/other', '-Port', '8766'])
        self.assertIn('-STA', out['ARGS'])

    def test_relative_invocation_with_cdpath(self):
        out = self.run_launcher({'WSL_DISTRO_NAME': 'Debian-test', 'CDPATH': str(REPO)}, cwd=str(REPO),
                                script='agent-monitor/start-desktop-control.sh')
        self.assertEqual(out['REPO'], str(REPO))
        self.assertIn('C:\\fake' + str(MONITOR).replace('/', '\\') + '\\start-desktop-control.ps1', out['ARGS'])

    def test_forwards_exported_distribution_without_wsl_distro_name(self):
        out = self.run_launcher({'JEV_WSL_DISTRO': 'Debian-set'})
        self.assertEqual(out['DISTRO'], 'Debian-set')
        self.assertIn('JEV_WSL_DISTRO', out['WSLENV'].split(':'))

    def test_repo_path_ending_in_newline_is_kept(self):
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root, 'repo\n')
            (repo / 'agent-monitor').mkdir(parents=True)
            shutil.copy(SH, repo / 'agent-monitor' / SH.name)
            out = self.run_launcher({'WSL_DISTRO_NAME': 'Debian-test'}, script=str(repo / 'agent-monitor' / SH.name),
                                    raw=True)
        self.assertEqual(out['REPO_HEX'], str(repo).encode().hex())

    def test_without_distro_name_leaves_distribution_to_powershell(self):
        out = self.run_launcher({})
        self.assertEqual(out['DISTRO'], '<unset>')
        self.assertEqual(out['REPO'], str(REPO))


class StaticLauncherTest(unittest.TestCase):
    def test_no_personal_values(self):
        for path in (PS1, SH):
            text = path.read_text()
            for needle in ('pengejeen', 'Ubuntu-22.04', 'p6-ai-precon', 'precon'):
                self.assertNotIn(needle, text, f'{path.name} contains {needle}')

    def test_powershell_script_is_ascii(self):
        # Windows PowerShell 5.1 reads a script without BOM in the ANSI code page.
        PS1.read_bytes().decode('ascii')

    def test_dashboard_open_is_behind_no_dashboard_switch(self):
        text = PS1.read_text()
        self.assertRegex(text, r'\[switch\]\$NoDashboard')
        opens = [m.start() for m in re.finditer(r'Start-Process\s+"\$url/open/', text)]
        self.assertEqual(len(opens), 1)
        self.assertEqual(re.findall(r'^ *if \(.*', text[:opens[0]], re.M)[-1].strip(), 'if (-not $NoDashboard) {')

    def test_app_and_bridge_start_only_on_the_hidden_desktop(self):
        text = PS1.read_text()
        self.assertRegex(text, r'\[switch\]\$NoBridge')
        self.assertRegex(text, r'if \(-not \$NoBridge\) \{\s+try \{\s+Start-HiddenChat')
        # The dashboard is the only thing started on the user's desktop.
        self.assertEqual(re.findall(r'Start-Process\s+(\S+)', text), ['"$url/open/$ticket"'])
        self.assertNotRegex(text, r"AppsFolder|explorer\.exe|&\s*\(?.*windows-bridge")
        self.assertNotIn('SwitchDesktop', text)

    def test_control_key_only_goes_to_stdin_and_request_headers(self):
        for line in PS1.read_text().splitlines():
            if '$token' in line and not line.startswith('$token = '):
                self.assertRegex(line, r"StandardInput\.WriteLine\(\$token\)|'X-JEV-Control' = \$token|^\s+Start-HiddenChat .* \$token$")


PS_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('__PS1__', [ref]$null, [ref]$errors)
if ($errors.Count) { throw ('Parse error: ' + $errors[0].Message) }
foreach ($function in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
    if ('Resolve-LaunchTarget', 'Get-MonitorArguments', 'Get-WslUncPath', 'Join-RepoPath' -contains $function.Name) { Invoke-Expression $function.Extent.Text }
}
$names = $ast.ParamBlock.Parameters | ForEach-Object { $_.Name.VariablePath.UserPath }

$script:failures = @()
function Check($name, $actual, $expected) { if ($actual -ne $expected) { $script:failures += "$name (got '$actual')" } }
function Throws($name, [scriptblock]$block) {
    try { & $block; $script:failures += "$name (no error)" } catch { }
}

Check 'has NoDashboard' ($names -contains 'NoDashboard') $true
Check 'has Projects' ($names -contains 'Projects') $true

# $null means "not given on the command line"; the launcher passes $PSBoundParameters values.
$t = Resolve-LaunchTarget -Distribution 'Explicit' -Repo '/explicit/repo' -ScriptRoot '\\wsl.localhost\Unc\srv\x\agent-monitor' -EnvDistribution 'Env' -EnvRepo '/env/repo'
Check 'explicit distribution wins' $t.Distribution 'Explicit'
Check 'explicit repo wins' $t.Repo '/explicit/repo'

$t = Resolve-LaunchTarget -Distribution $null -Repo $null -ScriptRoot 'C:\fake' -EnvDistribution 'Env-1.0' -EnvRepo '/env/my repo'
Check 'env distribution' $t.Distribution 'Env-1.0'
Check 'env repo' $t.Repo '/env/my repo'

$t = Resolve-LaunchTarget -Distribution $null -Repo $null -ScriptRoot '\\wsl.localhost\Debian\home\someone\code\jev\agent-monitor' -EnvDistribution '' -EnvRepo ''
Check 'unc distribution' $t.Distribution 'Debian'
Check 'unc repo' $t.Repo '/home/someone/code/jev'

$t = Resolve-LaunchTarget -Distribution $null -Repo $null -ScriptRoot '\\wsl$\Ubuntu\opt\jev\agent-monitor' -EnvDistribution '' -EnvRepo ''
Check 'legacy unc distribution' $t.Distribution 'Ubuntu'
Check 'legacy unc repo' $t.Repo '/opt/jev'

$t = Resolve-LaunchTarget -Distribution $null -Repo $null -ScriptRoot '\\wsl.localhost\Ubuntu\srv\two\agent-monitor' -EnvDistribution 'Debian' -EnvRepo '/srv/one'
Check 'script location beats inherited env distribution' $t.Distribution 'Ubuntu'
Check 'script location beats inherited env repo' $t.Repo '/srv/two'

$t = Resolve-LaunchTarget -Distribution $null -Repo $null -ScriptRoot '\\wsl.localhost\Debian\agent-monitor' -EnvDistribution '' -EnvRepo ''
Check 'repo at filesystem root' $t.Repo '/'

Throws 'no distribution source' { Resolve-LaunchTarget -Distribution $null -Repo '/r' -ScriptRoot 'C:\x\agent-monitor' -EnvDistribution '' -EnvRepo '' }
Throws 'no repo source' { Resolve-LaunchTarget -Distribution 'D' -Repo $null -ScriptRoot 'C:\x\agent-monitor' -EnvDistribution '' -EnvRepo '' }
Throws 'bad env distribution' { Resolve-LaunchTarget -Distribution $null -Repo '/r' -ScriptRoot 'C:\x' -EnvDistribution 'bad name' -EnvRepo '' }
Throws 'bad env repo' { Resolve-LaunchTarget -Distribution 'D' -Repo $null -ScriptRoot 'C:\x' -EnvDistribution '' -EnvRepo 'relative/path' }
Throws 'explicit empty distribution' { Resolve-LaunchTarget -Distribution '' -Repo '/r' -ScriptRoot '\\wsl.localhost\U\r\agent-monitor' -EnvDistribution 'E' -EnvRepo '' }
Throws 'explicit empty repo' { Resolve-LaunchTarget -Distribution 'D' -Repo '' -ScriptRoot '\\wsl.localhost\U\r\agent-monitor' -EnvDistribution '' -EnvRepo '/e' }
Throws 'distribution with trailing newline' { Resolve-LaunchTarget -Distribution "Debian`n" -Repo '/r' -ScriptRoot 'C:\x' -EnvDistribution '' -EnvRepo '' }
Throws 'repo with single quote' { Resolve-LaunchTarget -Distribution 'D' -Repo "/srv/it's-a-repo" -ScriptRoot 'C:\x' -EnvDistribution '' -EnvRepo '' }
Throws 'repo with next-line character' { Resolve-LaunchTarget -Distribution 'D' -Repo ("/srv/a" + [char]0x85 + "b") -ScriptRoot 'C:\x' -EnvDistribution '' -EnvRepo '' }
Throws 'repo with line separator' { Resolve-LaunchTarget -Distribution 'D' -Repo ("/srv/a" + [char]0x2028 + "b") -ScriptRoot 'C:\x' -EnvDistribution '' -EnvRepo '' }
Throws 'repo with paragraph separator' { Resolve-LaunchTarget -Distribution 'D' -Repo ("/srv/a" + [char]0x2029 + "b") -ScriptRoot 'C:\x' -EnvDistribution '' -EnvRepo '' }
Throws 'repo with tab' { Resolve-LaunchTarget -Distribution 'D' -Repo "/srv/a`tb" -ScriptRoot 'C:\x' -EnvDistribution '' -EnvRepo '' }
Throws 'repo with trailing newline' { Resolve-LaunchTarget -Distribution 'D' -Repo "/srv/jev`n" -ScriptRoot 'C:\x' -EnvDistribution '' -EnvRepo '' }

Check 'unc path' (Get-WslUncPath -Distribution 'Debian' -Path '/home/someone/jev/agent-monitor/inbox') '\\wsl.localhost\Debian\home\someone\jev\agent-monitor\inbox'
Check 'repo root joins' (Join-RepoPath -Repo '/' -Child 'agent-monitor/inbox') '/agent-monitor/inbox'
Check 'repo trailing slash joins' (Join-RepoPath -Repo '/srv/jev/' -Child 'agent-monitor/inbox') '/srv/jev/agent-monitor/inbox'
$a = Get-MonitorArguments -Distribution 'Debian' -Repo '/' -Port 1 -Projects ''
Check 'root repo arguments' $a '--distribution Debian --exec python3 "/agent-monitor/server.py" --port 1 --control --control-key-stdin'

$a = Get-MonitorArguments -Distribution 'Debian' -Repo '/home/someone/jev' -Port 8766 -Projects ''
Check 'base arguments' $a '--distribution Debian --exec python3 "/home/someone/jev/agent-monitor/server.py" --port 8766 --control --control-key-stdin'
$a = Get-MonitorArguments -Distribution 'Debian' -Repo '/r' -Port 1 -Projects 'one=/p/one;two=/p/two'
Check 'extra projects' $a '--distribution Debian --exec python3 "/r/agent-monitor/server.py" --port 1 --control --control-key-stdin --project "one=/p/one" --project "two=/p/two"'
Throws 'bad project entry' { Get-MonitorArguments -Distribution 'D' -Repo '/r' -Port 1 -Projects 'nopath' }

__MORE__
if ($script:failures.Count) { Write-Output ('FAILED: ' + ($script:failures -join '; ')); exit 1 }
Write-Output 'OK'
'''


HIDDEN = r'''
foreach ($function in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) { Invoke-Expression $function.Extent.Text }
function Reason([scriptblock]$block) { try { & $block; return 'no error' } catch { return $_.Exception.Message } }

# Path of the app: the running process first, then whatever version is installed.
$script:running = @(); $script:log = @()
function Get-Process { param($Name, $ErrorAction) $script:running }
function Get-AppxPackage { param($Name) @([PSCustomObject]@{ Version = '9.0.0.0'; InstallLocation = 'C:\old' }, [PSCustomObject]@{ Version = '26.10.1.0'; InstallLocation = 'C:\new' }) }
function Get-AppxPackageManifest($package) {
    $apps = @([PSCustomObject]@{ Executable = 'app/helper.exe' }, [PSCustomObject]@{ Executable = 'app/ChatGPT.exe' })
    [PSCustomObject]@{ Package = [PSCustomObject]@{ Applications = [PSCustomObject]@{ Application = $apps } } }
}
Check 'path: newest installed package' (Get-ChatGptPath) 'C:\new\app\ChatGPT.exe'
$app = [PSCustomObject]@{ Path = 'D:\run\ChatGPT.exe'; MainWindowHandle = [IntPtr]5 }
$app | Add-Member ScriptMethod CloseMainWindow { $script:log += 'close'; return $true }
$script:running = @($app)
Check 'path: running process' (Get-ChatGptPath) 'D:\run\ChatGPT.exe'

# An open ChatGPT is never ended without a yes.
function Start-Sleep { }
function Write-Host { }
function Read-Host { $script:log += 'ask'; if ($null -eq $script:answer) { throw 'non-interactive' }; return $script:answer }
function Stop-Process { process { $script:log += 'end'; $script:running = @() } }
Check 'open: non-interactive says why' ((Reason { Close-UserChatGpt $false }) -like '*already open*cannot ask*') $true
Check 'open: non-interactive touches nothing' ($script:log -join ',') ''
foreach ($answer in 'n', '', 'yep', $null) {
    $script:log = @(); $script:answer = $answer
    Check "open: answer [$answer] says why" ((Reason { Close-UserChatGpt $true }) -like '*left open*') $true
    Check "open: answer [$answer] touches nothing" ($script:log -join ',') 'ask'
}
$script:log = @(); $script:answer = 'Y'
Check 'open: yes proceeds' (Reason { Close-UserChatGpt $true }) 'no error'
Check 'open: yes asks, closes, then ends' ($script:log -join ',') 'ask,close,end'
$script:log = @()
Check 'closed: proceeds without asking' ((Reason { Close-UserChatGpt $false }) + ($script:log -join ',')) 'no error'

$command = Get-BridgeCommand '\\wsl.localhost\D\my repo\windows-bridge.ps1' 'http://127.0.0.1:1' 'C:\in box\' '' 'send' $false
Check 'bridge command' $command 'powershell.exe -NoProfile -NonInteractive -STA -ExecutionPolicy Bypass -File "\\wsl.localhost\D\my repo\windows-bridge.ps1" "-Url" "http://127.0.0.1:1" "-Inbox" "C:\in box" "-SendId" "send" -KeyFromStdin'
Throws 'bridge command: quote' { Get-BridgeCommand 'b.ps1' 'u' '' 'a" -Command "x' '' $false }

# Order and safety with a fake desktop.
Add-Type -TypeDefinition @"
using System.Collections.Generic; using System.IO; using System.Text; using System.Threading.Tasks;
public class FakeOutput { public Queue<string> Lines = new Queue<string>(); public bool Open;
  public Task<string> ReadLineAsync() { return Lines.Count > 0 ? Task.FromResult(Lines.Dequeue()) : Open ? new TaskCompletionSource<string>().Task : Task.FromResult<string>(null); } }
public static class JevHiddenDesktop { public static List<string> Log = new List<string>(); public static bool Shown, Running = true;
  public static StringWriter Input = new StringWriter(); public static FakeOutput Output = new FakeOutput();
  public static void Open(string n) { Log.Add("open"); } public static int Start(string c, bool p) { Log.Add((p ? "bridge " : "app ") + c); return 1; }
  public static bool IsAppRunning() { return Running; } public static void Stop() { Log.Add("stop"); } }
"@
$script:running = @()
$log = [JevHiddenDesktop]::Log
Start-HiddenChat $false 'BRIDGE' 'the-secret-key'
Check 'start: app before bridge, no key in a command' ($log -join '|') 'open|app "C:\new\app\ChatGPT.exe"|bridge BRIDGE'
Check 'start: key on stdin' ([JevHiddenDesktop]::Input.ToString().Trim()) 'the-secret-key'
$log.Clear(); [JevHiddenDesktop]::Running = $false
Check 'start: app handed over' (Reason { Start-HiddenChat $false 'BRIDGE' 'k' }) 'ChatGPT ended right after it was started'
Check 'start: no bridge without our app' (($log -join '|') -like '*bridge*') $false
[JevHiddenDesktop]::Running = $true; [JevHiddenDesktop]::Shown = $true; $log.Clear()
Check 'start: visible window' ((Reason { Start-HiddenChat $false 'BRIDGE' 'k' }) -like '*appeared on your desktop*') $true
Check 'start: no bridge when visible' (($log -join '|') -like '*bridge*') $false
[JevHiddenDesktop]::Output.Open = $true
Check 'watch: visible window is reported' (Watch-HiddenChat { $false }) 'a ChatGPT window appeared on your desktop'
[JevHiddenDesktop]::Shown = $false; [JevHiddenDesktop]::Running = $false; $log.Clear()
Check 'watch: app ended' (Watch-HiddenChat { $false }) 'the hidden ChatGPT ended'
Check 'watch: bridge is stopped with the app' ($log -join '|') 'stop'
[JevHiddenDesktop]::Running = $true; [JevHiddenDesktop]::Output.Open = $false; [JevHiddenDesktop]::Output.Lines.Enqueue('line')
Check 'watch: bridge ended' (Watch-HiddenChat { $false }) 'the bridge ended'
'''

# The real helper with harmless windowless processes. In the second half its file name to look for is
# explorer.exe, which always has a visible window, so nothing has to be shown to test the watch.
DESKTOP = r'''
$source = ($ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.StringConstantExpressionAst] -and $n.Value -like '*class JevHiddenDesktop*' }, $true))[0].Value
Add-Type -TypeDefinition $source
Add-Type -TypeDefinition $source.Replace('JevHiddenDesktop', 'JevSeen').Replace('\ChatGPT.exe', '\explorer.exe')
$idle = 'conhost.exe --headless powershell.exe -NoProfile -Command "Start-Sleep 60"'
[JevHiddenDesktop]::Open("JevTest$PID")
$app = [JevHiddenDesktop]::Start($idle, $false)
$echo = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes(@"
`$t = Add-Type -PassThru -Name D -Namespace T -MemberDefinition '[DllImport("user32.dll")] public static extern System.IntPtr GetThreadDesktop(uint t); [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId(); [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern bool GetUserObjectInformation(System.IntPtr h, int i, System.Text.StringBuilder s, int n, out int o);'
`$b = New-Object Text.StringBuilder 256; `$n = 0
[void]`$t::GetUserObjectInformation(`$t::GetThreadDesktop(`$t::GetCurrentThreadId()), 2, `$b, 512, [ref]`$n)
[Console]::Out.WriteLine(`$b.ToString() + [Console]::In.ReadLine())
"@))
[void][JevHiddenDesktop]::Start("powershell.exe -NoProfile -NonInteractive -EncodedCommand $echo", $true)
[JevHiddenDesktop]::Input.WriteLine(':key'); [JevHiddenDesktop]::Input.Flush()
do { $line = [JevHiddenDesktop]::Output.ReadLine() } while ($line -like '*CLIXML*' -or $line -like '<Objs*')   # PowerShell's own progress noise
Check 'desktop: child runs hidden and reads stdin' $line "JevTest${PID}:key"
Check 'desktop: app running' ([JevHiddenDesktop]::IsAppRunning()) $true
Check 'desktop: nothing shown' ([JevHiddenDesktop]::IsShown() -or [JevHiddenDesktop]::Shown) $false
[JevHiddenDesktop]::Stop(); Start-Sleep -Milliseconds 500
Check 'desktop: stop ends what it started' ([JevHiddenDesktop]::IsAppRunning() -or [bool](Get-Process -Id $app -ErrorAction SilentlyContinue)) $false
if (Get-Process explorer -ErrorAction SilentlyContinue) {
    [JevSeen]::Open("JevSeen$PID"); [void][JevSeen]::Start($idle, $false)
    for ($i = 0; $i -lt 40 -and [JevSeen]::IsAppRunning(); $i++) { Start-Sleep -Milliseconds 50 }
    Check 'watch: visible window stops the app at once' ([JevSeen]::Shown -and -not [JevSeen]::IsAppRunning()) $true
}
'''


BOOTSTRAP = r'''
$stdin = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), [Text.UTF8Encoding]::new($false))
. ([scriptblock]::Create($stdin.ReadToEnd()))
'''


@unittest.skipUnless(shutil.which('powershell.exe') and shutil.which('wslpath'), 'needs powershell.exe from WSL')
class PowerShellLauncherTest(unittest.TestCase):
    def run_script(self, more=''):
        path = subprocess.run(['wslpath', '-w', str(PS1)], capture_output=True, text=True, check=True).stdout.strip()
        script = PS_SCRIPT.replace('__PS1__', path.replace("'", "''")).replace('__MORE__', more)
        # Longer than a Windows command line allows, so a short bootstrap reads it from stdin.
        encoded = base64.b64encode(BOOTSTRAP.encode('utf-16-le')).decode('ascii')
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                                input=script.encode(), capture_output=True, timeout=60)
        output = result.stdout.decode('utf-8', 'replace')
        self.assertEqual(result.returncode, 0, output + result.stderr.decode('utf-8', 'replace'))
        self.assertEqual(output.strip(), 'OK')

    def test_target_resolution_and_arguments(self):
        self.run_script()

    def test_hidden_start_consent_and_watch(self):
        self.run_script(HIDDEN)

    def test_hidden_desktop_helper(self):
        self.run_script(DESKTOP)


if __name__ == '__main__':
    unittest.main()
