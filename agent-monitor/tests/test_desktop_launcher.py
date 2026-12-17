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
        opens = [m.start() for m in re.finditer(r'Start-Process\s+"\$url/#control', text)]
        self.assertEqual(len(opens), 1)
        before = text[:opens[0]].rsplit('\n', 2)[-2:]
        self.assertTrue(any('if (-not $NoDashboard)' in line for line in before), before)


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

if ($script:failures.Count) { Write-Output ('FAILED: ' + ($script:failures -join '; ')); exit 1 }
Write-Output 'OK'
'''


@unittest.skipUnless(shutil.which('powershell.exe') and shutil.which('wslpath'), 'needs powershell.exe from WSL')
class PowerShellLauncherTest(unittest.TestCase):
    def test_target_resolution_and_arguments(self):
        path = subprocess.run(['wslpath', '-w', str(PS1)], capture_output=True, text=True, check=True).stdout.strip()
        script = PS_SCRIPT.replace('__PS1__', path.replace("'", "''"))
        encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                                capture_output=True, text=True, errors='replace', timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), 'OK')


if __name__ == '__main__':
    unittest.main()
