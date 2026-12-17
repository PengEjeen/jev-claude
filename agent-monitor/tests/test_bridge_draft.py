"""Draft comparison and cleanup in windows-bridge.ps1.

Only the functions under test are loaded from the script, and the composer, focus and
Send button are stubbed, so nothing touches the desktop. Skipped without powershell.exe.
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
Add-Type -AssemblyName WindowsBase, UIAutomationTypes
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('__BRIDGE__', [ref]$null, [ref]$errors)
if ($errors.Count) { throw ('Parse error: ' + $errors[0].Message) }
$wanted = 'ConvertTo-OwnedLines', 'Test-InsertedDraft', 'Test-ComposerEmpty', 'Test-ComposerHolds', 'Clear-InsertedDraft',
    'Test-DraftBeforeSend', 'Wait-ComposerDraft', 'Submit-ChatDraft', 'Stop-OwnDraft', 'Get-AttachmentControls', 'Test-ForeignAttachment'
foreach ($function in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
    if ($wanted -contains $function.Name) { Invoke-Expression $function.Extent.Text }
}

$script:failures = @()
function Check($name, $actual, $expected) {
    if ($actual -ne $expected) { $script:failures += $name }
}

$message = "First line`nSecond line`n`n- item one`n    indented"

# Empty means the app's empty paragraph only. Spaces, tabs, NBSP or extra breaks may be the user's draft.
function Get-ComposerReadings { foreach ($reading in $script:readings) { $reading } }
function Run-Empty($readings) { $script:readings = @($readings); return (Test-ComposerEmpty $null) }
Check 'empty: nothing' (Run-Empty @('')) $true
Check 'empty: app paragraph' (Run-Empty @("`n")) $true
Check 'empty: app paragraph crlf' (Run-Empty @("`r`n", "`n")) $true
Check 'empty: app paragraph separator' (Run-Empty @([string][char]0x2029)) $true
Check 'not empty: space' (Run-Empty @(' ')) $false
Check 'not empty: spaces and break' (Run-Empty @("  `n")) $false
Check 'not empty: tab' (Run-Empty @("`t")) $false
Check 'not empty: nbsp' (Run-Empty @([string][char]0x00A0)) $false
Check 'not empty: blank lines' (Run-Empty @("`n`n")) $false
Check 'not empty: one reading has text' (Run-Empty @("`n", 'x')) $false
Check 'not empty: no reading' (Run-Empty @()) $false
# Ordinal: culture comparison treats ignorable characters such as a soft hyphen as nothing.
Check 'not empty: soft hyphen' (Run-Empty @([string][char]0x00AD)) $false
Check 'not empty: soft hyphen and break' (Run-Empty @([string][char]0x00AD + "`n")) $false
Check 'not empty: zero-width space' (Run-Empty @([string][char]0x200B)) $false
Check 'not empty: zero-width joiner' (Run-Empty @([string][char]0x200D)) $false
Check 'own: soft hyphen added is not ours' (Test-InsertedDraft ('ab' + [char]0x00AD) 'ab') $false

Check 'own: identical' (Test-InsertedDraft $message $message) $true
Check 'own: crlf' (Test-InsertedDraft ($message -replace "`n", "`r`n") $message) $true
Check 'own: cr only' (Test-InsertedDraft ($message -replace "`n", "`r") $message) $true
Check 'own: paragraph separator' (Test-InsertedDraft ($message -replace "`n", [string][char]0x2029) $message) $true
Check 'own: crlf paragraphs' (Test-InsertedDraft ($message -replace "`n", "`r`n") $message) $true
Check 'own: non-breaking spaces' (Test-InsertedDraft ($message -replace ' ', [string][char]0x00A0) $message) $true
Check 'own: punctuation only' (Test-InsertedDraft "?`r`n?" "?`n?") $true
Check 'indentation added' (Test-InsertedDraft ($message -replace 'Second', '  Second') $message) $false
Check 'leading space added' (Test-InsertedDraft " $message" $message) $false
# Only how a break is encoded is ours to ignore: added or removed blank lines and spaces may be the user's.
Check 'blank lines added' (Test-InsertedDraft ($message -replace "`n", "`n`n") $message) $false
Check 'blank line removed' (Test-InsertedDraft ($message -replace "`n`n", "`n") $message) $false
# The app ends its text with the same break it reports for an empty composer (probed: both readings of an
# empty composer are a single break). A user adding exactly one trailing break cannot be told apart from it.
Check 'own: app terminator' (Test-InsertedDraft "$message`r`n" $message) $true
Check 'own: app terminator lf' (Test-InsertedDraft "$message`n" $message) $true
Check 'trailing blank line added' (Test-InsertedDraft "$message`n`n" $message) $false
Check 'trailing space added' (Test-InsertedDraft "$message " $message) $false
Check 'trailing space on a line' (Test-InsertedDraft ($message -replace 'First line', 'First line ') $message) $false
Check 'trailing tab added' (Test-InsertedDraft "$message`t" $message) $false
Check 'leading blank line added' (Test-InsertedDraft "`n$message" $message) $false
Check 'line separator is not ours' (Test-InsertedDraft ($message -replace "`n", [string][char]0x2028) $message) $false
# A lost break cannot be told apart from the user deleting it, so such a draft is left alone.
Check 'breaks lost' (Test-InsertedDraft 'First lineSecond line- item oneindented' $message) $false
Check 'break added' (Test-InsertedDraft "?`n?" "??") $false
Check 'break became space' (Test-InsertedDraft 'a b' "a`nb") $false
Check 'user removed space' (Test-InsertedDraft 'Reviewthis' 'Review this') $false
Check 'user added space' (Test-InsertedDraft 'Re view this' 'Review this') $false
Check 'user doubled space' (Test-InsertedDraft 'Review  this' 'Review this') $false
Check 'indentation lost' (Test-InsertedDraft "First line`nSecond line`n`n- item one`nindented" $message) $false
Check 'own: list markers eaten' (Test-InsertedDraft "First line`nSecond line`nitem one`nindented" $message) $false
Check 'user added punctuation' (Test-InsertedDraft 'Review this?' 'Review this') $false
Check 'user typed more' (Test-InsertedDraft "$message and mine" $message) $false
Check 'user draft' (Test-InsertedDraft 'my own note' $message) $false
Check 'partial' (Test-InsertedDraft 'First line' $message) $false
Check 'empty' (Test-InsertedDraft '' $message) $false
Check 'no message' (Test-InsertedDraft 'my own note' '') $false

function Start-Sleep { }
function Test-ComposerFocus { return $script:focused }
function Read-Composer { return $script:draft }
# Clearing replaces our own text with an empty value through UI Automation: no keystrokes, no focus.
function Set-ComposerValue($composer, $value) { $script:sets += ,$value; $script:draft = $value; $script:readings = @($value) }
function Run-Clear($readings, $focused) {
    $script:readings = @($readings); $script:draft = $script:readings[0]; $script:focused = $focused; $script:sets = @()
    return (Clear-InsertedDraft $null $null $message)
}

Check 'clears own draft' (Run-Clear @(($message -replace "`n", "`r`n"), "$message`n") $true) $true
Check 'clear sets empty value' ($script:sets -join ',') ''
Check 'clear sets once' $script:sets.Count 1
Check 'keeps edited draft' (Run-Clear @(($message -replace 'Second line', 'Secondline')) $true) $false
Check 'no value set for edited draft' $script:sets.Count 0
Check 'keeps draft without breaks' (Run-Clear @(($message -replace "`n", '')) $true) $false
Check 'keeps user draft' (Run-Clear @('my own note') $true) $false
Check 'no value set for user draft' $script:sets.Count 0
Check 'clears without focus' (Run-Clear @($message) $false) $true
# The value reading can still show our text while the text reading already shows the user's edit.
Check 'keeps draft when text reading differs' (Run-Clear @($message, "$message edited") $true) $false
Check 'no value set when text reading differs' $script:sets.Count 0
Check 'keeps draft when value reading differs' (Run-Clear @("$message edited", $message) $true) $false
Check 'keeps draft with no reading' (Run-Clear @() $true) $false

# Submit: every reading must be exactly our text right before Send; anything else aborts without clicking
# and without touching the draft.
$script:readings = @()
function Get-ActiveChat { return 'chat-1' }
function Find-Composer { return $null }
$script:sendButton = [PSCustomObject]@{}
$script:sendButton | Add-Member ScriptMethod TryGetCurrentPattern { return $false }
function Find-Send { return $script:sendButton }
function Get-InvokePattern($element) { return 'invoke' }
function Get-AttachedFileNames { }
function Get-AttachmentControls { if ($null -ne $script:onScan) { & $script:onScan }; foreach ($c in $script:controls) { $c } }
function Invoke-SendControl($invoke) { $script:clicks++; $script:draft = ''; $script:readings = @('') }
function Run-Submit($readings, $controls = @(), $files = @(), $onScan = $null, $text = $message) {
    $script:readings = @($readings); $script:draft = $script:readings[0]; $script:focused = $true; $script:clicks = 0
    $script:sets = @(); $script:controls = @($controls); $script:onScan = $onScan
    $job = @{ id = 'job-1'; chat = 'chat-1' }
    try { $outcome = (Submit-ChatDraft $job $null $null $text $false $false $files $null $false).outcome }
    catch { $outcome = 'aborted: ' + $_.Exception.Message }
    $script:onScan = $null
    return $outcome
}
function Aborts($name, $readings, $controls = @(), $files = @(), $onScan = $null) {
    $outcome = Run-Submit $readings $controls $files $onScan
    Check "submit: $name aborts" ($outcome -like 'aborted:*') $true
    Check "submit: no click for $name" $script:clicks 0
    # Only exactly our own text may be cleared; a draft that is not ours (including one typed during the
    # scan) is never written to.
    $ownText = $null -eq $onScan -and @($readings).Count -and @($readings | Where-Object { -not (Test-InsertedDraft $_ $message) }).Count -eq 0
    $expected = if ($ownText) { '' } else { '<none>' }
    $actual = if ($script:sets.Count) { $script:sets -join '|' } else { '<none>' }
    Check "submit: draft for $name cleared only if ours" $actual $expected
}
Check 'submit: matching draft sends' (Run-Submit @($message)) 'sent'
Check 'submit: one click' $script:clicks 1
Check 'submit: crlf readings send' (Run-Submit @(($message -replace "`n", "`r`n"), "$message`n")) 'sent'
Aborts 'edited draft' @("$message and mine")
Aborts 'doubled space' @(($message -replace 'Second line', 'Second  line'))
Aborts 'emptied draft' @('')
Aborts 'doubled paragraph breaks' @(($message -replace "`n", "`n`n"))
Aborts 'added indentation' @(($message -replace 'Second', '    Second'))
Aborts 'added blank line' @(($message -replace 'Second', "`nSecond"))
Aborts 'one reading differs' @('garbled', $message)
Aborts 'other reading differs' @($message, "$message!")
Aborts 'user attachment' @($message) @('Remove file')
# The text is read after the attachment scan: typing during the scan is caught before Send.
Aborts 'typing during attachment scan' @($message) @() @() { $script:readings = @("$message typed"); $script:draft = "$message typed" }
Aborts 'reading split during attachment scan' @($message) @() @() { $script:readings = @($message, "$message typed") }

# Jobs that stage files: only the job's own files may be attached when Send is pressed.
$own = @(@{ name = 'a.txt'; content = '' })
Check 'files: own file sends' (Run-Submit @($message) @('Remove a.txt') $own) 'sent'
Check 'files: own file korean label sends' (Run-Submit @($message) @('a.txt 제거') $own) 'sent'
Aborts 'extra user file' @($message) @('Remove a.txt', 'Remove b.txt') $own
Aborts 'unattributed attachment' @($message) @('Remove a.txt', 'Remove file') $own
Aborts 'own file twice' @($message) @('Remove a.txt', 'Remove a.txt') $own
Aborts 'similar file name' @($message) @('Remove a.txt.bak') $own
# A file-only job has no text: the composer must still be empty, not hold a user draft.
# Confirmed later from the reply turn, so the outcome is uncertain here; what matters is that Send was pressed.
Check 'files: no text not aborted' ((Run-Submit @("`n") @('Remove a.txt') $own $null '') -like 'aborted:*') $false
Check 'files: no text one click' $script:clicks 1
$outcome = Run-Submit @('user typed') @('Remove a.txt') $own $null ''
Check 'files: no text with user draft aborts' ($outcome -like 'aborted:*') $true
Check 'files: no text with user draft no click' $script:clicks 0
Check 'files: no text with user draft kept' $script:sets.Count 0

# Foreign attachments: any control not naming one of the job's own files, or more controls than files.
function Run-Foreign($controls, $names) { $script:controls = @($controls); return (Test-ForeignAttachment $null $null $names) }
Check 'foreign: none' (Run-Foreign @() @()) $false
Check 'foreign: user file on text job' (Run-Foreign @('Remove file') @()) $true
Check 'foreign: own file' (Run-Foreign @('Remove a.txt') @('a.txt')) $false
Check 'foreign: own delete label' (Run-Foreign @('a.txt 삭제') @('a.txt')) $false
Check 'foreign: generic label on file job' (Run-Foreign @('Remove file') @('a.txt')) $true
Check 'foreign: extra file' (Run-Foreign @('Remove a.txt', 'Remove b.txt') @('a.txt')) $true
Check 'foreign: two own files' (Run-Foreign @('Remove a.txt', 'Remove b.txt') @('a.txt', 'b.txt')) $false
Check 'foreign: case differs' (Run-Foreign @('Remove A.txt') @('a.txt')) $true
# One-to-one: each own file name accounts for one control only, so a duplicate cannot stand in for a missing file.
Check 'foreign: duplicate stands in for missing file' (Run-Foreign @('Remove a.txt', 'Remove a.txt') @('a.txt', 'b.txt')) $true
Check 'foreign: duplicate with mixed labels' (Run-Foreign @('Remove a.txt', 'a.txt 제거') @('a.txt', 'b.txt')) $true
Check 'foreign: job has the name twice' (Run-Foreign @('Remove a.txt', 'Remove a.txt') @('a.txt', 'a.txt')) $false
Check 'foreign: fewer controls than files' (Run-Foreign @('Remove b.txt') @('a.txt', 'b.txt')) $false

function Rect($left, $top, $width, $height) { [System.Windows.Rect]::new($left, $top, $width, $height) }
function Fake($name, $rect, $offscreen = $false) {
    [PSCustomObject]@{ Current = [PSCustomObject]@{ Name = $name; BoundingRectangle = $rect; IsOffscreen = $offscreen } }
}
$field = Fake '' (Rect 100 500 500 36)
function Elements($window, $type) { $script:elements }
. ([scriptblock]::Create($ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Get-AttachmentControls' }, $true)[0].Extent.Text))
function Run-Controls($elements) { $script:elements = @($elements); return @(Get-AttachmentControls $null $field).Count }
Check 'controls: remove file above composer' (Run-Controls @((Fake 'Remove file' (Rect 120 420 40 40)))) 1
Check 'controls: korean remove' (Run-Controls @((Fake 'report.pdf 제거' (Rect 120 420 40 40)))) 1
Check 'controls: korean delete file' (Run-Controls @((Fake '파일 삭제' (Rect 120 420 40 40)))) 1
Check 'controls: toolbar buttons' (Run-Controls @((Fake 'Add files' (Rect 120 505 30 30)), (Fake 'Voice' (Rect 550 505 30 30)))) 0
Check 'controls: remove far above' (Run-Controls @((Fake 'Remove file' (Rect 120 100 40 40)))) 0
Check 'controls: remove beside' (Run-Controls @((Fake 'Remove file' (Rect 700 505 40 40)))) 0
Check 'controls: offscreen' (Run-Controls @((Fake 'Remove file' (Rect 120 420 40 40) $true))) 0

if ($script:failures.Count) { Write-Output ('FAILED: ' + ($script:failures -join '; ')); exit 1 }
Write-Output 'OK'
'''


BOOTSTRAP = r'''
$stdin = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), [Text.UTF8Encoding]::new($false))
. ([scriptblock]::Create($stdin.ReadToEnd()))
'''


@unittest.skipUnless(shutil.which('powershell.exe') and shutil.which('wslpath'), 'needs powershell.exe from WSL')
class BridgeDraftTest(unittest.TestCase):
    def test_draft_comparison_and_cleanup(self):
        path = subprocess.run(['wslpath', '-w', str(BRIDGE)], capture_output=True, text=True, check=True).stdout.strip()
        script = SCRIPT.replace('__BRIDGE__', path.replace("'", "''"))
        # The script is longer than a Windows command line allows, so a short bootstrap reads it from stdin.
        encoded = base64.b64encode(BOOTSTRAP.encode('utf-16-le')).decode('ascii')
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                                input=script.encode('utf-8'), capture_output=True, timeout=60)
        result.stdout = result.stdout.decode('utf-8', 'replace')
        result.stderr = result.stderr.decode('utf-8', 'replace')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), 'OK')


if __name__ == '__main__':
    unittest.main()
