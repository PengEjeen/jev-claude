"""Draft comparison and cleanup in windows-bridge.ps1.

Only the functions under test are loaded from the script, and the composer, focus and
keystrokes are stubbed, so nothing touches the desktop. Skipped without powershell.exe.
"""
import base64
import shutil
import subprocess
import unittest
from pathlib import Path

BRIDGE = Path(__file__).resolve().parent.parent / 'windows-bridge.ps1'

SCRIPT = r'''
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('__BRIDGE__', [ref]$null, [ref]$errors)
if ($errors.Count) { throw ('Parse error: ' + $errors[0].Message) }
$wanted = 'ConvertTo-DraftLines', 'Test-DraftMatches', 'Test-InsertedDraft', 'Clear-InsertedDraft'
foreach ($function in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
    if ($wanted -contains $function.Name) { Invoke-Expression $function.Extent.Text }
}

$script:failures = @()
function Check($name, $actual, $expected) {
    if ($actual -ne $expected) { $script:failures += $name }
}

$message = "First line`nSecond line`n`n- item one`n    indented"
Check 'identical' (Test-DraftMatches $message $message) $true
Check 'crlf' (Test-DraftMatches ($message -replace "`n", "`r`n") $message) $true
Check 'cr only' (Test-DraftMatches ($message -replace "`n", "`r") $message) $true
Check 'paragraph separator' (Test-DraftMatches ($message -replace "`n", [string][char]0x2029) $message) $true
Check 'doubled breaks' (Test-DraftMatches ($message -replace "`n", "`n`n") $message) $true
Check 'collapsed blank line' (Test-DraftMatches ($message -replace "`n`n", "`n") $message) $true
Check 'trailing newline' (Test-DraftMatches "$message`n" $message) $true
Check 'non-breaking spaces' (Test-DraftMatches ($message -replace ' ', [string][char]0x00A0) $message) $true
Check 'single paragraph' (Test-DraftMatches "hello world`r`n" 'hello world') $true
Check 'both empty' (Test-DraftMatches '' '') $true

Check 'changed word' (Test-DraftMatches ($message -replace 'Second', 'Third') $message) $false
Check 'changed case' (Test-DraftMatches $message.ToUpper() $message) $false
Check 'missing line' (Test-DraftMatches "First line`nSecond line" $message) $false
Check 'extra text' (Test-DraftMatches "$message!" $message) $false
Check 'reordered lines' (Test-DraftMatches "b`na" "a`nb") $false
Check 'lines joined' (Test-DraftMatches 'ab' "a`nb") $false
Check 'break became space' (Test-DraftMatches 'a b' "a`nb") $false
Check 'space removed' (Test-DraftMatches 'ab' 'a b') $false
Check 'zero-width character' (Test-DraftMatches ('a' + [char]0x200B + 'b') 'ab') $false
Check 'empty draft' (Test-DraftMatches '' $message) $false

Check 'own: breaks lost' (Test-InsertedDraft 'First lineSecond line- item oneindented' $message) $true
Check 'own: list markers eaten' (Test-InsertedDraft "First line`nSecond line`nitem one`nindented" $message) $false
Check 'user added punctuation' (Test-InsertedDraft 'Review this?' 'Review this') $false
Check 'own: punctuation only' (Test-InsertedDraft "?`n?" "??") $true
Check 'user typed more' (Test-InsertedDraft "$message and mine" $message) $false
Check 'user draft' (Test-InsertedDraft 'my own note' $message) $false
Check 'partial' (Test-InsertedDraft 'First line' $message) $false
Check 'empty' (Test-InsertedDraft '' $message) $false
Check 'no message' (Test-InsertedDraft 'my own note' '') $false

function Start-Sleep { }
function Test-ComposerFocus { return $script:focused }
function Read-Composer { return $script:draft }
function Send-ComposerKeys($keys) {
    $script:keys += $keys
    if ($keys -eq '{BACKSPACE}') { $script:draft = '' }
}
function Run-Clear($draft, $focused) {
    $script:draft = $draft; $script:focused = $focused; $script:keys = @()
    return (Clear-InsertedDraft $null $null $message)
}

Check 'clears own draft' (Run-Clear ($message -replace "`n", '') $true) $true
Check 'clear keys' ($script:keys -join ',') '^a,{BACKSPACE}'
Check 'keeps user draft' (Run-Clear 'my own note' $true) $false
Check 'no keys for user draft' $script:keys.Count 0
Check 'keeps without focus' (Run-Clear $message $false) $false
Check 'no keys without focus' $script:keys.Count 0

if ($script:failures.Count) { Write-Output ('FAILED: ' + ($script:failures -join '; ')); exit 1 }
Write-Output 'OK'
'''


@unittest.skipUnless(shutil.which('powershell.exe') and shutil.which('wslpath'), 'needs powershell.exe from WSL')
class BridgeDraftTest(unittest.TestCase):
    def test_draft_comparison_and_cleanup(self):
        path = subprocess.run(['wslpath', '-w', str(BRIDGE)], capture_output=True, text=True, check=True).stdout.strip()
        script = SCRIPT.replace('__BRIDGE__', path.replace("'", "''"))
        encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                                capture_output=True, text=True, errors='replace', timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), 'OK')


if __name__ == '__main__':
    unittest.main()
