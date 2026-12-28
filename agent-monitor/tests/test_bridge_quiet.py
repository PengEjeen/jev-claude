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
# Naming a new chat moves focus inside the hidden desktop: never part of sending or capturing, and refused elsewhere.
Check 'renaming is outside the send and reply paths' ([bool]$seen['Set-OpenChatName']) $false
Check 'renaming is refused on the user desktop' ($script:functions['Set-OpenChatName'].Body.EndBlock.Statements[0].Extent.Text -cmatch '^if \(-not \$Hidden\) \{ throw') $true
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


TURNS = r'''
. Load 'Test-TurnPrompt', 'Get-ReplyTurns', 'Test-OwnNewChat'
function Turn([string[]]$parts) { [PSCustomObject]@{ Parts = $parts } }
$prompt = 'Test. "Just this" please, thanks.'
$split = @('Sidebar', 'You said:', 'Test. ', '"', 'Just this', '"', ' please, thanks.')
Check 'turn: quotes split into elements' (Test-TurnPrompt (Turn $split) $prompt) $true
Check 'turn: one element' (Test-TurnPrompt (Turn @($prompt)) $prompt) $true
Check 'turn: line breaks' (Test-TurnPrompt (Turn @('You said:', 'a', 'b  c')) "a`n`nb c") $true
Check 'turn: only the end of the message' (Test-TurnPrompt (Turn $split) 'please, thanks.') $false
Check 'turn: only one element of it' (Test-TurnPrompt (Turn $split) 'Just this') $false
Check 'turn: message goes on after the prompt' (Test-TurnPrompt (Turn ($split + 'more')) $prompt) $false
Check 'turn: message shorter than the prompt' (Test-TurnPrompt (Turn $split[0..5]) $prompt) $false
Check 'turn: case differs' (Test-TurnPrompt (Turn @('test.')) 'Test.') $false
Check 'turn: empty prompt' (Test-TurnPrompt (Turn @('')) ' ') $false

# A chat is the new one only with exactly one message, and that message is the whole prompt.
function Get-ReplyControls { $script:controls }
function Text($t) { [PSCustomObject]@{ Kind = 'text'; Text = $t; Element = $null } }
$user = [PSCustomObject]@{ Kind = 'user'; Text = ''; Element = 'u' }; $reply = [PSCustomObject]@{ Kind = 'reply'; Text = ''; Element = 'r' }
$first = @($split | ForEach-Object { Text $_ }) + $user
$script:controls = $first
Check 'own chat: single matching message' (Test-OwnNewChat $null @{ prompt = $prompt }) $true
Check 'own chat: other message' (Test-OwnNewChat $null @{ prompt = 'Other' }) $false
$script:controls = $first + $reply + (Text 'You said:') + (Text 'Next') + $user
Check 'own chat: longer conversation' (Test-OwnNewChat $null @{ prompt = $prompt }) $false
$script:controls = @()
Check 'own chat: nothing read' (Test-OwnNewChat $null @{ prompt = $prompt }) $false
Done
'''

HIDDEN = r'''
. Load 'Send-PlanningJob', 'Submit-ChatDraft', 'Send-TextDraft', 'Stop-OwnDraft', 'Resolve-Composer', 'Close-AppDialog', 'Open-NewChat', 'Open-ListedChat', 'Get-InvokePattern', 'Open-NextPendingChat', 'Get-OpenableChats'
Add-Type -AssemblyName UIAutomationTypes, UIAutomationClient
function Start-Sleep { }
$script:window = [PSCustomObject]@{}; $script:window | Add-Member ScriptMethod TryGetCurrentPattern { return $false }
function Find-ChatWindow { $script:window }
function Test-ChatIsGenerating { $script:generating }
function Get-ActiveChat { $script:active }
function Select-ActiveChat { $script:active }
function Get-ChatCandidates { $script:listed }
function Test-NewChatPage { if ($script:pageLeaves -and $script:draft) { return $false }; return $script:page -eq 'new' }
function Find-NewChatButton { $script:newButton }
function Find-Composer { 'composer' }
function Get-ComposerBusy { }
function Get-ReplyControls { }
function Get-ReplyTurns { }
function Test-ForeignAttachment { $false }
function Wait-ComposerDraft { $true }
function Test-DraftBeforeSend { $true }
function Clear-InsertedDraft { $script:draft = ''; $true }
function Set-ComposerValue($c, $v) { $script:draft = $v }
function Read-Composer { $script:draft }
function Find-Send { New-Button { $script:sent += "$($script:page):$($script:active)"; if (-not $script:stuck) { $script:draft = '' } } }
function Invoke-SendControl($invoke) { $invoke.Invoke() }
function Send-AttachmentDraft { $script:sent += 'attachment' }
function New-Button([scriptblock]$action, $name = '', $offscreen = $false) {
    $pattern = [PSCustomObject]@{}; $pattern | Add-Member ScriptMethod Invoke $action
    $button = [PSCustomObject]@{ Current = [PSCustomObject]@{ Name = $name; IsOffscreen = $offscreen; IsEnabled = $true }; Pattern = $pattern }
    $button | Add-Member ScriptMethod TryGetCurrentPattern { param($kind, $out) $out.Value = $this.Pattern; return $true }
    return $button
}
function Listed($label) { $p = [PSCustomObject]@{ Target = $label }; $p | Add-Member ScriptMethod Invoke { if (-not $script:noOpen) { $script:active = $this.Target; $script:page = 'chat' } }; [PSCustomObject]@{ Label = $label; Evidence = ''; Action = $p; Priority = 1 } }
$newJob = [PSCustomObject]@{ id = 'j'; prompt = 'hello'; chat = 'JEV-a'; has_attachments = 0; new_chat = $true }
$oldJob = [PSCustomObject]@{ id = 'k'; prompt = 'hello'; chat = 'JEV-a'; has_attachments = 0 }
function Run($job) {
    $script:sent = @(); $script:draft = ''
    try { return (Send-PlanningJob $job).outcome } catch { return 'failed: ' + $_.Exception.Message }
}
function Reset { $script:active = 'JEV-b'; $script:page = 'chat'; $script:listed = @((Listed 'JEV-a'), (Listed 'JEV-b')); $script:generating = $false
    $script:noOpen = $script:pageLeaves = $script:stuck = $false; $script:pressed = 0
    $script:newButton = New-Button { $script:pressed++; $script:page = 'new'; $script:active = '' } }

$Hidden = $true
Reset; Check 'new chat: sends' (Run $newJob) 'sent'
Check 'new chat: one press, sent on the empty page' "$($script:pressed) $($script:sent -join ',')" '1 new:'
Reset; $script:newButton = New-Button { $script:pressed++ }
Check 'new chat: page did not open' (Run $newJob) 'waiting'; Check 'new chat: nothing sent elsewhere' $script:sent.Count 0
Reset; $script:newButton = $null
Check 'new chat: no button' (Run $newJob) 'waiting'; Check 'new chat: no button, nothing sent' $script:sent.Count 0
Reset; $script:generating = $true
Check 'new chat: waits for a running answer' "$(Run $newJob) $($script:pressed)" 'waiting 0'
Reset; $script:pageLeaves = $true
Check 'new chat: page changed before Send' ((Run $newJob) -like 'failed:*no longer empty*') $true
Check 'new chat: page changed, nothing sent, draft cleared' "$($script:sent.Count)$($script:draft)" '0'
Reset; $script:stuck = $true
Check 'new chat: unconfirmed is uncertain, pressed once' "$(Run $newJob) $($script:sent.Count)" 'uncertain 1'
$Hidden = $false; Reset
Check 'new chat: never on the user desktop' "$(Run $newJob) $($script:pressed) $($script:sent.Count)" 'waiting 0 0'
Check 'user desktop: another active chat waits' "$(Run $oldJob) $($script:sent.Count)" 'waiting 0'

$Hidden = $true
Reset; Check 'later message: opens and sends in its own chat' "$(Run $oldJob) $($script:sent -join ',')" 'sent chat:JEV-a'
Reset; $script:noOpen = $true; Check 'later message: chat did not open' "$(Run $oldJob) $($script:sent.Count)" 'waiting 0'
Reset; $script:active = ''; $script:noOpen = $true; Check 'later message: unknown chat is open' "$(Run $oldJob) $($script:sent.Count)" 'waiting 0'
Reset; $script:listed = @(Listed 'JEV-b'); Check 'later message: chat not listed' "$(Run $oldJob) $($script:sent.Count)" 'waiting 0'
Reset; $file = [PSCustomObject]@{ id = 'f'; prompt = 'x'; chat = 'JEV-b'; has_attachments = 1 }
Check 'attachment: refused while hidden' "$(Run $file) $($script:sent.Count)" 'failed 0'

# A promotion is only ever closed.
$script:clicked = @()
function Elements { $script:buttons }
$try = New-Button { $script:clicked += 'try' } 'Try for free'; $close = New-Button { $script:clicked += 'close' } 'Close dialog'
$script:buttons = @($try); Close-AppDialog $null; $script:buttons = @($try, $close, $close); Close-AppDialog $null
Check 'dialog: unclear, nothing pressed' $script:clicked.Count 0
$script:buttons = @($try, $close); Close-AppDialog $null
Check 'dialog: only its close button' ($script:clicked -join ',') 'close'

# Ready only once the page itself has loaded, not just the sidebar.
. Load 'Test-AppReady'
Reset; $script:buttons = @(); Check 'ready: page still loading' (Test-AppReady $null) $false
$script:buttons = @('field'); Check 'ready: loaded' (Test-AppReady $null) $true
$script:newButton = $null; Check 'ready: no new-chat button' (Test-AppReady $null) $false

# Chats that still owe an answer are visited in turn.
$script:Visited = @{}; $script:NextVisit = [DateTime]::MinValue; Reset
$pending = @([PSCustomObject]@{ chat = 'JEV-a' }, [PSCustomObject]@{ chat = 'JEV-b' })
$seen = foreach ($i in 1..4) { $script:NextVisit = [DateTime]::MinValue; Open-NextPendingChat $null $script:listed $script:active $pending; $script:active }
Check 'pending: visits alternate' ($seen -join ',') 'JEV-a,JEV-b,JEV-a,JEV-b'
Open-NextPendingChat $null $script:listed $script:active $pending
Check 'pending: not more often than every few seconds' $script:active 'JEV-b'
Done
'''

LOOP = r'''
. Load 'Connect-NewChat'
$bodies = @($ast.EndBlock.Statements | Where-Object { $_ -is [System.Management.Automation.Language.WhileStatementAst] })
Check 'one main loop' $bodies.Count 1
$step = [scriptblock]::Create($bodies[0].Body.Extent.Text.Trim().TrimStart('{').TrimEnd('}'))
function Start-Sleep { }
function Write-Host { }
function Write-Warning($m) { $script:warned += $m }
function Find-ChatWindow { 'window' }
function Close-AppDialog { }
function Remember-FocusedComposer { }
function Test-AppReady { $true }
function Get-ChatCandidates { if ($script:title -like 'JEV-*') { [PSCustomObject]@{ Label = $script:title } }; [PSCustomObject]@{ Label = 'JEV-other' } }
function Select-ActiveChat { if ($script:title -like 'JEV-*') { $script:title } else { '' } }
function Get-ActiveChat { Select-ActiveChat }
function Get-OpenableChats($c) { $c }
function Test-ChatIsGenerating { $script:generating }
function Test-OwnNewChat { $script:own }
function Get-ReplyControls { }
function Get-ReplyTurns { [PSCustomObject]@{ Reply = $script:answer } }
function Set-OpenChatName($w, $name) { $script:renames++; if ($script:canRename) { $script:title = $name }; return $script:canRename }
function Sync-PendingReplies { }
function Open-NextPendingChat { $script:visits++ }
function Send-PlanningJob($job) { $script:sends++; $script:title = 'Some title'; return @{ outcome = $script:result; detail = 'd' } }
function Control($data) {
    if ($data.action -eq 'next') { $script:next = $data; $job = $script:job; $script:job = $null; return [PSCustomObject]@{ job = $job; pendingReplies = $script:pending } }
    $script:deliveries += "$($data.job)=$($data.outcome)"
}
function Begin($result) {
    $script:result = $result; $script:job = [PSCustomObject]@{ id = 'j'; chat = 'JEV-new'; prompt = 'p'; new_chat = $true }
    $script:title = 'ChatGPT'; $script:CreatedChat = $null; $script:renames = $script:sends = $script:visits = 0; $script:deliveries = @(); $script:warned = @()
    $script:generating = $false; $script:own = $true; $script:answer = $null; $script:canRename = $true; $script:pending = @('x')
}
$Hidden = $true
Begin 'sent'; . $step
Check 'idle request offers chats and a new chat' "$($next.available) $($next.new_chat) $($next.hidden)" 'JEV-other ready yes'
Check 'job sent and reported' "$($script:sends) $($script:deliveries -join ',')" '1 j=sent'
$script:generating = $true; . $step
Check 'named while the answer is written' $script:title 'JEV-new'
Check 'nothing else claimed or opened until connected' "[$($next.available)][$($next.new_chat)] $($script:visits)" '[][] 0'
$script:title = 'Automatic title'; . $step
Check 'named again after the app retitled it' "$($script:title) $($script:renames)" 'JEV-new 2'
$script:generating = $false; $script:answer = 'copy'; . $step
Check 'connected: claims again' "[$($next.available)][$($next.new_chat)] $($next.chat)" '[JEV-new,JEV-other][ready] JEV-new'
Check 'sent once' $script:sends 1

Begin 'uncertain'; . $step; . $step
Check 'uncertain settled by finding the message, not by resending' "$($script:deliveries -join ',') $($script:sends) $($script:title)" 'j=uncertain,j=sent 1 JEV-new'
Begin 'uncertain'; $script:own = $false; foreach ($i in 1..40) { . $step }
Check 'wrong page: never renamed, never confirmed' "$($script:renames) $($script:deliveries -join ',') $($script:sends)" '0 j=uncertain 1'
Check 'wrong page: gives up with a warning' "$($script:warned.Count) $($next.new_chat)" '1 ready'
Begin 'sent'; $script:canRename = $false; foreach ($i in 1..40) { . $step }
Check 'rename impossible: gives up without a second chat' "$($script:sends) $($script:warned.Count)" '1 1'
Begin 'failed'; . $step
Check 'failed before Send: nothing to connect' ($null -eq $script:CreatedChat) $true
$Hidden = $false; Begin 'sent'; $script:job = $null; . $step
Check 'user desktop: no new chat, no switching' "[$($next.hidden)][$($next.new_chat)] $($script:visits)" '[][] 0'
Done
'''


def run_powershell(body):
    path = subprocess.run(['wslpath', '-w', str(BRIDGE)], capture_output=True, text=True, check=True).stdout.strip()
    script = PRELUDE.replace('__BRIDGE__', path.replace("'", "''")) + body
    # Longer than a Windows command line allows, so a short bootstrap reads it from stdin.
    bootstrap = ('$stdin = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), [Text.UTF8Encoding]::new($false))\n'
                 '. ([scriptblock]::Create($stdin.ReadToEnd()))')
    encoded = base64.b64encode(bootstrap.encode('utf-16-le')).decode('ascii')
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                            input=script.encode(), capture_output=True, timeout=90)
    result.stdout, result.stderr = (part.decode('utf-8', 'replace') for part in (result.stdout, result.stderr))
    return result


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

    def test_prompt_is_matched_whole_across_split_elements(self):
        self.check(TURNS)

    def test_hidden_mode_sends_only_to_the_verified_chat(self):
        self.check(HIDDEN)

    def test_new_chat_is_connected_once_and_never_resent(self):
        self.check(LOOP)

    def test_reply_is_rebuilt_from_automation_tree(self):
        self.check(REPLY)


if __name__ == '__main__':
    unittest.main()
