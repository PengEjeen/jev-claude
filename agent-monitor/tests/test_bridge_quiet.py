"""windows-bridge.ps1 must not disturb the user on text-only sends and reply capture.

The script is parsed, never run as a whole: the static check walks the call graph of the text-only send
and reply paths, and the behaviour checks load single functions with the composer, Send button and
document stubbed, so nothing touches the desktop or the ChatGPT app. Skipped without powershell.exe.
"""
import base64
import shutil
import subprocess
import unittest
from pathlib import Path

BRIDGE = Path(__file__).resolve().parent.parent / 'windows-bridge.ps1'

PRELUDE = r'''
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('__BRIDGE__', [ref]$null, [ref]$errors)
if ($errors.Count) { throw ('Parse error: ' + $errors[0].Message) }
$script:functions = @{}
foreach ($function in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
    $script:functions[$function.Name] = $function
}
function Load([string[]]$names) {
    foreach ($name in $names) {
        if (-not $script:functions.ContainsKey($name)) { throw "missing function $name" }
        Invoke-Expression $script:functions[$name].Extent.Text
    }
}
$script:failures = @()
function Check($name, $actual, $expected) {
    if ($actual -cne $expected) { $script:failures += ('{0} (got [{1}])' -f $name, $actual) }
}
function Done {
    if ($script:failures.Count) { Write-Output ('FAILED: ' + ($script:failures -join '; ')); exit 1 }
    Write-Output 'OK'
}
'''

STATIC = r'''
# Case-sensitive: API names, not prose in comments.
# Everything reachable from the text-only send and the reply capture, except the attachment branch,
# which has to paste and is gated on the user being idle.
$roots = 'Send-PlanningJob', 'Sync-PendingReplies'
$attachmentOnly = 'Send-AttachmentDraft'
$forbidden = 'AppActivate|SetFocus|SendKeys|SendWait|Clipboard|mouse_event|SetPhysicalCursorPos|SetWindowVisualState|\[JevDesktopInput\]::Click'
$seen = @{}
$queue = New-Object System.Collections.Queue
foreach ($root in $roots) { if (-not $script:functions.ContainsKey($root)) { $script:failures += "missing $root" } else { $queue.Enqueue($root) } }
while ($queue.Count) {
    $name = $queue.Dequeue()
    if ($seen[$name]) { continue }
    $seen[$name] = $true
    $body = $script:functions[$name]
    if ($body.Extent.Text -cmatch $forbidden) { $script:failures += "$name uses $($Matches[0])" }
    foreach ($command in $body.FindAll({ param($n) $n -is [System.Management.Automation.Language.CommandAst] }, $true)) {
        $called = $command.GetCommandName()
        if ($called -and $script:functions.ContainsKey($called) -and $called -ne $attachmentOnly -and -not $seen[$called]) {
            $queue.Enqueue($called)
        }
    }
}
Check 'attachment branch exists' $script:functions.ContainsKey($attachmentOnly) $true
Check 'send path reaches Submit-ChatDraft' ([bool]$seen['Submit-ChatDraft']) $true
Check 'reply path reaches Read-ChatReply' ([bool]$seen['Read-ChatReply']) $true
Check 'reply capture no longer reads the clipboard' ([bool]$seen['Test-ChatClipboardOwner']) $false
Check 'send path checks for attachments' ([bool]$seen['Test-ForeignAttachment']) $true
$submit = $script:functions['Submit-ChatDraft'].Extent.Text
$scan = $submit.IndexOf('Test-ForeignAttachment'); $verify = $submit.LastIndexOf('Test-DraftBeforeSend'); $click = $submit.IndexOf('Invoke-SendControl')
Check 'submit: attachment scan before the last text check' ($scan -ge 0 -and $scan -lt $verify) $true
Check 'submit: last text check right before Send' ($verify -ge 0 -and $verify -lt $click -and
    -not ($submit.Substring($verify, $click - $verify) -cmatch 'Find-|Get-|Elements|Start-Sleep|Test-Composer')) $true
Check 'send path checks for an empty composer' ([bool]$seen['Get-ComposerBusy']) $true
$planning = $script:functions['Send-PlanningJob'].Extent.Text
Check 'planning job waits on a busy composer' ($planning -cmatch 'Get-ComposerBusy') $true
Check 'no trimmed emptiness checks before writing' ($planning -cmatch 'Read-Composer \$composer\)\.Trim') $false
Done
'''

SEND = r'''
. Load 'ConvertTo-OwnedLines', 'Test-InsertedDraft', 'Test-ComposerEmpty', 'Test-ComposerHolds', 'Wait-ComposerDraft',
    'Test-DraftBeforeSend', 'Clear-InsertedDraft', 'Invoke-SendControl', 'Submit-ChatDraft', 'Send-TextDraft',
    'Get-AttachmentDeferral', 'Resolve-Composer', 'Stop-OwnDraft', 'Get-ComposerBusy', 'Test-ForeignAttachment'

function Start-Sleep { }
function Get-ActiveChat { return $script:activeChat }
function Find-Composer { return 'composer' }
function Find-Send { if ($script:noSend) { throw 'An enabled send button could not be identified.' }; return 'send' }
$script:invoker = [PSCustomObject]@{}
$script:invoker | Add-Member ScriptMethod Invoke { $script:clicks++; $script:draft = '' }
function Get-InvokePattern($element) { if ($script:noInvoke) { return $null }; return $script:invoker }
function Read-Composer { return $script:draft }
function Get-ComposerReadings { $script:draft }
function Test-ComposerFocus { $script:focusChecks++; return $false }
function Set-ComposerValue($composer, [string]$value) {
    $script:sets += ,$value
    if ($null -ne $script:onSet) { & $script:onSet $value } else { $script:draft = $value }
}
function Get-ReplyControls { }
function Get-AttachmentControls { if ($null -ne $script:onScan) { & $script:onScan }; if ($script:attached) { 'Remove file' } }
function Get-SendControls { if ($script:sendShown) { 'send' } }
$script:attached = $false; $script:sendShown = $false; $script:onScan = $null

$message = "First line`nSecond line`n`n- item one"
function Run-Send([scriptblock]$onSet) {
    $script:draft = "`n"; $script:sets = @(); $script:clicks = 0; $script:focusChecks = 0; $script:onSet = $onSet
    $script:activeChat = 'chat-1'
    $job = @{ id = 'job-1'; chat = 'chat-1' }
    try { return (Send-TextDraft $job $null 'composer' $message $false $false $null).outcome }
    catch { return 'failed: ' + $_.Exception.Message }
}

$script:noSend = $false; $script:noInvoke = $false
Check 'text: sends' (Run-Send $null) 'sent'
Check 'text: value set once' ($script:sets -join '|') $message
Check 'text: one invoke' $script:clicks 1
Check 'text: no focus requirement' $script:focusChecks 0

# The app mangled the draft (or another writer raced us) but it is still exactly ours: clear it.
$outcome = Run-Send { param($value) if ($value) { $script:draft = "$value`n`nextra" } else { $script:draft = "`n" } }
Check 'text: mismatch fails' ($outcome -like 'failed:*') $true
Check 'text: mismatch not ours is left alone' ($script:sets.Count) 1
Check 'text: no click on mismatch' $script:clicks 0

# The read-back never matches, the draft is ours apart from break encoding: cleared with SetValue('').
function Wait-ComposerDraft { return $false }
$outcome = Run-Send { param($value) $script:draft = ($value -replace "`n", "`r`n") }
Check 'text: unconfirmed draft fails' ($outcome -like 'failed:*cleared*') $true
Check 'text: own draft cleared with empty value' ($script:sets -join '|') ($message + '|')
Check 'text: no click when unconfirmed' $script:clicks 0
. Load 'Wait-ComposerDraft'

$script:noInvoke = $true
$outcome = Run-Send $null
Check 'text: no invoke pattern fails' ($outcome -like 'failed:*') $true
Check 'text: no invoke pattern clears own text' ($script:sets -join '|') ($message + '|')
Check 'text: no keystroke fallback' $script:clicks 0
$script:noInvoke = $false

$script:noSend = $true
$outcome = Run-Send $null
Check 'text: no send button fails' ($outcome -like 'failed:*') $true
Check 'text: no send button clears own text' ($script:sets -join '|') ($message + '|')
$script:noSend = $false

# Another linked conversation became active between setting the text and sending.
$outcome = Run-Send { param($value) $script:draft = $value; if ($value) { $script:activeChat = 'chat-2' } }
Check 'text: chat change fails' ($outcome -like 'failed:*') $true
Check 'text: chat change clears own text' ($script:sets -join '|') ($message + '|')
Check 'text: no click after chat change' $script:clicks 0

# The composer held anything but the app's empty paragraph, or an attachment, by the time we would set
# ours: wait and leave it alone, whitespace included.
function Run-Busy($draft, $attached = $false) {
    $script:draft = $draft; $script:sets = @(); $script:clicks = 0; $script:attached = $attached; $script:onSet = $null; $script:activeChat = 'chat-1'
    try { $result = (Send-TextDraft @{ id = 'job-1'; chat = 'chat-1' } $null 'composer' $message $false $false $null).outcome }
    catch { $result = 'failed' }
    $script:attached = $false
    return $result
}
foreach ($case in @(@('text', 'my note'), @('spaces', '   '), @('tab', "`t"), @('nbsp', [string][char]0x00A0),
        @('blank lines', "`n`n"), @('space and break', " `n"))) {
    Check "text: existing $($case[0]) waits" (Run-Busy $case[1]) 'waiting'
    Check "text: existing $($case[0]) untouched" $script:sets.Count 0
    Check "text: existing $($case[0]) not sent" $script:clicks 0
}
Check 'text: user attachment waits' (Run-Busy "`n" $true) 'waiting'
Check 'text: user attachment untouched' $script:sets.Count 0
Check 'text: user attachment not sent' $script:clicks 0
Check 'text: crlf empty paragraph sends' (Run-Busy "`r`n") 'sent'
Check 'text: soft hyphen waits' (Run-Busy ([string][char]0x00AD)) 'waiting'
Check 'text: soft hyphen untouched' $script:sets.Count 0

# Emptiness is read after the attachment scan, right before the write: typing during the scan is kept.
$script:onScan = { if (-not $script:sets.Count) { $script:draft = 'typed meanwhile' } }
Check 'text: typing during scan waits' (Run-Busy "`n") 'waiting'
Check 'text: typing during scan untouched' $script:sets.Count 0
Check 'text: typing during scan not sent' $script:clicks 0
$script:onScan = $null

# Get-ComposerBusy is also the first check in Send-PlanningJob, for text and attachment jobs alike.
$script:draft = "`n"; $script:attached = $false
Check 'busy: empty composer' ($null -eq (Get-ComposerBusy $null 'composer')) $true
$script:draft = ' '
Check 'busy: whitespace draft' ((Get-ComposerBusy $null 'composer').outcome) 'waiting'
$script:draft = "`n"; $script:attached = $true
Check 'busy: attachment' ((Get-ComposerBusy $null 'composer').outcome) 'waiting'
$script:attached = $false
# With no text, the app offers Send only when something such as a file is attached.
$script:sendShown = $true
Check 'busy: send offered while empty' ((Get-ComposerBusy $null 'composer').outcome) 'waiting'
$script:sendShown = $false

# Clearing never touches a draft the user changed.
$script:sets = @(); $script:onSet = $null
$script:draft = "$message and mine"
Check 'clear: user draft kept' (Clear-InsertedDraft $null 'composer' $message) $false
Check 'clear: no value set for user draft' $script:sets.Count 0
$script:draft = $message
Check 'clear: own draft cleared' (Clear-InsertedDraft $null 'composer' $message) $true
Check 'clear: empty value' ($script:sets -join '|') ''

# Attachments must paste, so they wait while the user is active.
Check 'attach: active user defers' ((Get-AttachmentDeferral 5 120).outcome) 'waiting'
Check 'attach: deferral explains' ([bool](Get-AttachmentDeferral 5 120).detail) $true
Check 'attach: idle user proceeds' ($null -eq (Get-AttachmentDeferral 300 120)) $true
Done
'''

REPLY = r'''
. Load 'ConvertTo-ReplyBlocks', 'ConvertTo-MarkdownTable', 'Format-ReplyText', 'Format-ReplyMarkdown'

function Item($kind, $name) { [PSCustomObject]@{ Kind = $kind; Name = $name; Element = $name } }
function Get-RunText($pattern, $items) { return (@($items | Where-Object { $_.Kind -in @('text', 'code') } | ForEach-Object Name) -join '') }
function Get-TableRows($element) { return $script:tables[$element] }

$script:tables = @{ 'T1' = @(, @('Name', 'Value')) + @(, @('a|b', "multi`nline")) + @(, @('short')) }
$rows = $script:tables['T1']
Check 'table: markdown' (ConvertTo-MarkdownTable $rows) "| Name | Value |`n| --- | --- |`n| a\|b | multi line |`n| short |  |"
Check 'table: empty' (ConvertTo-MarkdownTable @()) ''

$items = @(
    (Item 'heading' 'Title one'),
    (Item 'text' 'Lead '), (Item 'text' 'bold'), (Item 'chrome' 'Source +2'), (Item 'text' ' tail.'),
    (Item 'table' 'T1'),
    (Item 'text' 'markdown'), (Item 'chrome' 'Wrap'), (Item 'codecopy' 'Copy code'), (Item 'text' "# Spec`nbody"),
    (Item 'text' 'After code.')
)
$blocks = @(ConvertTo-ReplyBlocks $items)
Check 'blocks: kinds' (($blocks | ForEach-Object Kind) -join ',') 'heading,text,table,code,text'
Check 'blocks: chip stays inside its paragraph' (@($blocks[1].Items).Count) 4
Check 'blocks: code language' $blocks[3].Lang 'markdown'

$reply = Format-ReplyMarkdown $null $blocks
$expected = "## Title one`n`nLead bold tail.`n`n| Name | Value |`n| --- | --- |`n| a\|b | multi line |`n| short |  |`n`n" +
    "``````markdown`n# Spec`nbody`n```````n`nAfter code."
Check 'reply: markdown' $reply $expected

# A language label that is not an info string is dropped from the fence, not left as a stray line.
$blocks = @(ConvertTo-ReplyBlocks @((Item 'text' 'Plain text'), (Item 'codecopy' 'Copy code'), (Item 'text' 'x = 1')))
Check 'code: unlabelled fence' (Format-ReplyMarkdown $null $blocks) "```````nx = 1`n``````"
# Code that itself contains a fence gets a longer one.
$blocks = @(ConvertTo-ReplyBlocks @((Item 'codecopy' 'Copy code'), (Item 'text' "``````nin`n``````")))
Check 'code: longer fence' ((Format-ReplyMarkdown $null $blocks) -split "`n")[0] '````'

$raw = "Line one  `r`n" + [char]0xFFFC + "`r`n• item`r`n`r`n`r`n`r`nEnd" + [char]0xFFFC + ' '
Check 'text: cleanup' (Format-ReplyText $raw) "Line one`n- item`n`nEnd"
# A link's icon ends its line in the text range; punctuation after the link belongs on the same line.
Check 'text: link icon before comma' (Format-ReplyText ("Docs" + [char]0xFFFC + "`n, more" + [char]0xFFFC + "`nnext")) "Docs, more`nnext"
Check 'text: link icon on its own line' (Format-ReplyText ("Docs`n" + [char]0xFFFC + "`n, more`n" + [char]0xFFFC + "`nnext")) "Docs, more`nnext"
Done
'''


def run_powershell(body):
    path = subprocess.run(['wslpath', '-w', str(BRIDGE)], capture_output=True, text=True, check=True).stdout.strip()
    script = PRELUDE.replace('__BRIDGE__', path.replace("'", "''")) + body
    encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
    return subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                          capture_output=True, text=True, errors='replace', timeout=90)


class BridgePortableTest(unittest.TestCase):
    def test_no_machine_specific_paths(self):
        bridge = BRIDGE.read_text(encoding='utf-8-sig')
        inbox = next(line for line in bridge.splitlines() if '$Inbox =' in line)
        self.assertIn('$PSScriptRoot', inbox)
        for text in (bridge, (BRIDGE.parent / 'DESKTOP-CONTROL.md').read_text(encoding='utf-8')):
            for marker in ('/home/pengejeen', '\\home\\pengejeen', 'Ubuntu-22.04', 'myport'):
                self.assertNotIn(marker, text)


@unittest.skipUnless(shutil.which('powershell.exe') and shutil.which('wslpath'), 'needs powershell.exe from WSL')
class BridgeQuietTest(unittest.TestCase):
    def check(self, body):
        result = run_powershell(body)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), 'OK')

    def test_text_send_and_reply_paths_never_take_focus_or_clipboard(self):
        self.check(STATIC)

    def test_text_send_uses_set_value_and_clears_only_own_text(self):
        self.check(SEND)

    def test_reply_is_rebuilt_from_automation_tree(self):
        self.check(REPLY)


if __name__ == '__main__':
    unittest.main()
