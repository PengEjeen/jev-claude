param(
    [string]$Url = 'http://127.0.0.1:8765',
    [string]$Inbox = '\\wsl.localhost\Ubuntu-22.04\home\pengejeen\jev-claude\agent-monitor\inbox',
    [string]$ComposerId = '',
    [string]$SendId = '',
    [Security.SecureString]$ControlKey,
    [switch]$Inspect
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public static class JevDesktopInput {
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    public static extern uint GetClipboardSequenceNumber();

    [DllImport("user32.dll")]
    private static extern IntPtr GetClipboardOwner();

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);

    public static uint ClipboardOwnerProcessId() {
        IntPtr owner = GetClipboardOwner();
        uint processId = 0;
        if (owner != IntPtr.Zero) GetWindowThreadProcessId(owner, out processId);
        return processId;
    }

    [DllImport("user32.dll")]
    public static extern bool SetPhysicalCursorPos(int x, int y);

    [DllImport("user32.dll")]
    private static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extraInfo);

    public static void Click() {
        mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero);
        mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero);
    }
}
'@
if ([Threading.Thread]::CurrentThread.GetApartmentState() -ne 'STA') {
    throw 'Run with powershell.exe -STA.'
}
$origin = [uri]$Url
if ($origin.Scheme -ne 'http' -or $origin.Host -notin @('127.0.0.1', 'localhost') -or $origin.PathAndQuery -ne '/') {
    throw 'Use the local Agent Monitor address, such as http://127.0.0.1:8765.'
}

function Find-ChatWindow {
    $windows = @([System.Windows.Automation.AutomationElement]::RootElement.FindAll(
        [System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition
    ) | Where-Object {
        try {
            if ($_.Current.IsOffscreen) { return $false }
            $process = Get-Process -Id $_.Current.ProcessId -ErrorAction Stop
            return $process.ProcessName -match '^ChatGPT$'
        } catch { return $false }
    })
    if ($windows.Count -ne 1) { throw 'Open exactly one visible ChatGPT desktop window.' }
    return $windows[0]
}

function Elements($window, $type) {
    $condition = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty, $type
    )
    return $window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $condition)
}

$script:FocusedComposer = $null
$script:ReplyUserControls = @{}

function Test-EditableInput($element) {
    if ($null -eq $element -or $element.Current.IsOffscreen -or -not $element.Current.IsEnabled -or -not $element.Current.IsKeyboardFocusable) { return $false }
    if ($element.Current.IsPassword) { return $false }
    if ($element.Current.Name -match '(?i)search|find|rename|검색|찾기|이름 바꾸기') { return $false }
    $value = $null
    if ($element.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$value)) {
        return (-not $value.Current.IsReadOnly)
    }
    $text = $null
    if (-not $element.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$text)) { return $false }
    $readOnly = $text.DocumentRange.GetAttributeValue([System.Windows.Automation.TextPattern]::IsReadOnlyAttribute)
    return ($readOnly -isnot [bool] -or -not $readOnly)
}

function Get-ComposerCandidates($window) {
    foreach ($kind in @([System.Windows.Automation.ControlType]::Edit, [System.Windows.Automation.ControlType]::Document,
        [System.Windows.Automation.ControlType]::Custom, [System.Windows.Automation.ControlType]::Pane,
        [System.Windows.Automation.ControlType]::Group)) {
        foreach ($element in (Elements $window $kind)) {
            if (-not (Test-EditableInput $element)) { continue }
            $id = [string]$element.Current.AutomationId
            $name = [string]$element.Current.Name
            if ($ComposerId) {
                if ($id -ceq $ComposerId) { [PSCustomObject]@{ Element = $element; Rank = 5 } }
                continue
            }
            if ($id -match '^(?i:prompt[-_]?textarea|chat[-_]?input|composer(?:[-_](?:input|textarea|editor))?)$') {
                [PSCustomObject]@{ Element = $element; Rank = 4 }
            } elseif ($name -match '^(?i:Message(?: ChatGPT)?|Ask anything|Type (?:a|your) message|Send a message|ChatGPT에게 메시지 보내기|메시지 보내기|메시지 입력|무엇이든 물어보세요)[.!…\s]*$') {
                [PSCustomObject]@{ Element = $element; Rank = 3 }
            } elseif ([string](Read-UiProperty $element 30101) -eq 'textbox' -and
                [string](Read-UiProperty $element 30102) -match '(?:^|;)\s*(?:aria-)?multiline=true\s*(?:;|$)') {
                [PSCustomObject]@{ Element = $element; Rank = 2 }
            } elseif ($kind -eq [System.Windows.Automation.ControlType]::Edit) {
                [PSCustomObject]@{ Element = $element; Rank = 1 }
            }
        }
    }
}

function Remember-FocusedComposer($window, $activeChat, $visibleChats) {
    $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
    if ($null -eq $focused -or $focused.Current.ProcessId -ne $window.Current.ProcessId) { return }
    if (-not (Test-EditableInput $focused)) { return }
    if ($focused.Current.ControlType -ne [System.Windows.Automation.ControlType]::Edit -and
        [string](Read-UiProperty $focused 30101) -ne 'textbox' -and
        $focused.Current.ControlType -ne [System.Windows.Automation.ControlType]::Document) { return }
    $script:FocusedComposer = [PSCustomObject]@{ Element = $focused; Handle = $window.Current.NativeWindowHandle;
        Chat = $activeChat; Visible = @($visibleChats); Captured = [DateTime]::UtcNow }
}

function Find-Composer($window, $chat = '', [bool]$confirmedByUser = $false) {
    $controls = @(Get-ComposerCandidates $window | Sort-Object Rank -Descending)
    $unique = $controls.Count -ge 1 -and ($controls.Count -eq 1 -or $controls[0].Rank -gt $controls[1].Rank)
    if ($unique -and $controls[0].Rank -ge 2) {
        return $controls[0].Element
    }
    if (-not $ComposerId -and $script:FocusedComposer) {
        $saved = $script:FocusedComposer
        if ($saved.Handle -eq $window.Current.NativeWindowHandle -and $saved.Captured -gt [DateTime]::UtcNow.AddMinutes(-2) -and
            ($saved.Chat -ceq $chat -or ($confirmedByUser -and -not $saved.Chat -and $saved.Visible -ccontains $chat))) {
            try { if (Test-EditableInput $saved.Element) { return $saved.Element } } catch { }
        }
    }
    if ($unique) { return $controls[0].Element }
    throw 'Composer could not be identified. Click the ChatGPT message field once, then retry this message.'
}

function Find-Send($window) {
    $controls = @((Elements $window ([System.Windows.Automation.ControlType]::Button)) | Where-Object {
        -not $_.Current.IsOffscreen -and $_.Current.IsEnabled -and (
            ($SendId -and $_.Current.AutomationId -eq $SendId) -or
            (-not $SendId -and ($_.Current.AutomationId -in @('send-button', 'composer-send-button') -or
                $_.Current.Name -in @('Send', 'Send message', '전송', '보내기', '메시지 보내기'))))
    })
    if ($controls.Count -ne 1) { throw 'An enabled send button could not be identified.' }
    return $controls[0]
}

function Read-Composer($composer) {
    $pattern = $null
    if ($composer.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) {
        return [string]$pattern.Current.Value
    }
    if ($composer.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$pattern)) {
        return [string]$pattern.DocumentRange.GetText(-1)
    }
    throw 'The composer does not expose its draft through Windows accessibility.'
}

function Get-ComposerReadings($composer) {
    # A rich-text composer can report paragraph breaks differently through its two patterns.
    $pattern = $null
    if ($composer.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) {
        [string]$pattern.Current.Value
    }
    $pattern = $null
    if ($composer.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$pattern)) {
        [string]$pattern.DocumentRange.GetText(-1)
    }
}

function ConvertTo-DraftLines([string]$text) {
    # Ignores how breaks and spacing are represented (CRLF, paragraph separators, blank lines between
    # paragraphs, non-breaking spaces), but keeps every line's words and where the lines are divided.
    $lines = $text -split '\r\n|[\r\n\v\u0085  ]' |
        ForEach-Object { ($_ -replace '[ \t ]+', ' ').Trim() } |
        Where-Object { $_.Length }
    return (@($lines) -join "`n")
}

function Test-DraftMatches([string]$draft, [string]$message) {
    # Ordinal, because -ceq ignores some invisible characters.
    return [string]::Equals((ConvertTo-DraftLines $draft), (ConvertTo-DraftLines $message), [StringComparison]::Ordinal)
}

function Test-InsertedDraft([string]$draft, [string]$message) {
    # True when the draft is our paste apart from spacing and line breaks. Anything else, even one
    # punctuation mark, may be the user's typing and must be left alone.
    $pattern = '\s'
    $expected = $message -replace $pattern, ''
    return ($expected.Length -gt 0 -and [string]::Equals(($draft -replace $pattern, ''), $expected, [StringComparison]::Ordinal))
}

function Wait-ComposerDraft($composer, [string]$message) {
    for ($attempt = 0; $attempt -lt 6; $attempt++) {
        foreach ($draft in @(Get-ComposerReadings $composer)) {
            if (Test-DraftMatches $draft $message) { return $true }
        }
        Start-Sleep -Milliseconds 250
    }
    return $false
}

function Send-ComposerKeys([string]$keys) {
    [System.Windows.Forms.SendKeys]::SendWait($keys)
}

# Only call after this job pasted $message into a composer that was empty.
function Clear-InsertedDraft($window, $composer, [string]$message) {
    try {
        if (-not (Test-ComposerFocus $window $composer) -or
            -not (Test-InsertedDraft (Read-Composer $composer) $message)) { return $false }
        Send-ComposerKeys '^a'
        if (-not (Test-ComposerFocus $window $composer)) { return $false }
        Send-ComposerKeys '{BACKSPACE}'
        Start-Sleep -Milliseconds 300
        return (-not (Read-Composer $composer).Trim())
    } catch { return $false }
}

function Test-ComposerContains($composer, $element) {
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    for ($level = 0; $null -ne $element -and $level -lt 8; $level++) {
        if ([System.Windows.Automation.Automation]::Compare($composer, $element)) { return $true }
        $element = $walker.GetParent($element)
    }
    return $false
}

function Test-ComposerFocus($window, $composer) {
    return ([JevDesktopInput]::GetForegroundWindow() -eq [IntPtr]$window.Current.NativeWindowHandle -and
        (Test-ComposerContains $composer ([System.Windows.Automation.AutomationElement]::FocusedElement)))
}

function Set-ComposerFocus($window, $composer) {
    if (Test-ComposerFocus $window $composer) { return }
    try { $composer.SetFocus() } catch [System.InvalidOperationException] { }
    for ($attempt = 0; $attempt -lt 5; $attempt++) {
        Start-Sleep -Milliseconds 100
        if (Test-ComposerFocus $window $composer) { return }
    }

    $bounds = $composer.Current.BoundingRectangle
    if ($bounds.IsEmpty -or [JevDesktopInput]::GetForegroundWindow() -ne [IntPtr]$window.Current.NativeWindowHandle) {
        throw 'ChatGPT composer could not be focused in the foreground window.'
    }
    $x = [int]($bounds.Left + $bounds.Width / 2)
    $y = [int]($bounds.Top + $bounds.Height / 2)
    $point = [System.Windows.Point]::new($x, $y)
    $hit = [System.Windows.Automation.AutomationElement]::FromPoint($point)
    if (-not (Test-ComposerContains $composer $hit) -or -not [JevDesktopInput]::SetPhysicalCursorPos($x, $y)) {
        throw 'ChatGPT composer could not be reached by a verified mouse click.'
    }
    if ([JevDesktopInput]::GetForegroundWindow() -ne [IntPtr]$window.Current.NativeWindowHandle) {
        throw 'The ChatGPT window lost focus before clicking its composer.'
    }
    [JevDesktopInput]::Click()
    for ($attempt = 0; $attempt -lt 5; $attempt++) {
        Start-Sleep -Milliseconds 100
        if (Test-ComposerFocus $window $composer) { return }
    }
    throw 'ChatGPT composer did not receive keyboard focus after a verified click.'
}

function Read-UiProperty($element, [int]$id) {
    try {
        $property = [System.Windows.Automation.AutomationProperty]::LookupById($id)
        if ($null -ne $property) { return $element.GetCurrentPropertyValue($property) }
    } catch { return $null }
    return $null
}

function Get-ChatCandidates($window) {
    if ($window.Current.Name -cmatch '^(?:ChatGPT\s+[-–|]\s+)?(JEV-[a-f0-9]{12})(?:\s+[-–|]\s+ChatGPT)?$') {
        [PSCustomObject]@{ Label = $Matches[1]; Evidence = 'window title'; Element = $null; Action = $null; Priority = 0 }
    }
    # The app keeps its window title at 'ChatGPT' and puts the open conversation's name on the web document.
    # Only a window with a single visible document counts: a second one could carry another chat's name
    # while the composer belongs to the first.
    $documents = @(Elements $window ([System.Windows.Automation.ControlType]::Document) | Where-Object { -not $_.Current.IsOffscreen })
    if ($documents.Count -eq 1 -and
        ([string]$documents[0].Current.Name).Trim() -cmatch '^(?:ChatGPT\s+[-–|]\s+)?(JEV-[a-f0-9]{12})(?:\s+[-–|]\s+ChatGPT)?$') {
        [PSCustomObject]@{ Label = $Matches[1]; Evidence = 'document title'; Element = $null; Action = $null; Priority = 0 }
    }
    foreach ($kind in @([System.Windows.Automation.ControlType]::ListItem, [System.Windows.Automation.ControlType]::TabItem,
        [System.Windows.Automation.ControlType]::TreeItem, [System.Windows.Automation.ControlType]::Button,
        [System.Windows.Automation.ControlType]::Hyperlink)) {
        foreach ($element in (Elements $window $kind)) {
            $labels = [regex]::Matches([string]$element.Current.Name, '(?<![A-Za-z0-9])JEV-[a-f0-9]{12}(?![A-Za-z0-9])')
            if ($labels.Count -ne 1 -or $element.Current.IsOffscreen) { continue }
            $selected = $null
            $evidence = ''
            if ($element.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$selected) -and
                $selected.Current.IsSelected) {
                $evidence = 'UIA selection'
            } elseif ([string](Read-UiProperty $element 30102) -match '(?:^|;)\s*(?:(?:aria-)?selected=true|(?:aria-)?current=(?:page|location|true))\s*(?:;|$)') {
                $evidence = 'ARIA current or selected'
            } else {
                $legacy = Read-UiProperty $element 30096
                if ($legacy -is [int] -and ($legacy -band 2)) { $evidence = 'MSAA selected' }
            }
            $action = $null
            $priority = 0
            if ($element.Current.IsEnabled -and ([string]$element.Current.Name).Trim() -ceq $labels[0].Value) {
                $invoke = $null
                if ($kind -eq [System.Windows.Automation.ControlType]::Hyperlink -and
                    $element.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$invoke)) {
                    $action = $invoke
                    $priority = 3
                } elseif ($null -ne $selected) {
                    $action = $selected
                    $priority = 2
                } elseif ($kind -in @([System.Windows.Automation.ControlType]::Button,
                    [System.Windows.Automation.ControlType]::ListItem, [System.Windows.Automation.ControlType]::TreeItem,
                    [System.Windows.Automation.ControlType]::TabItem) -and
                    $element.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$invoke)) {
                    $action = $invoke
                    $priority = 1
                } elseif ($kind -in @([System.Windows.Automation.ControlType]::Hyperlink,
                    [System.Windows.Automation.ControlType]::Button) -and $element.Current.IsKeyboardFocusable) {
                    $action = 'keyboard'
                }
            }
            [PSCustomObject]@{ Label = $labels[0].Value; Evidence = $evidence; Element = $element; Action = $action; Priority = $priority }
        }
    }
}

function Select-ActiveChat($candidates) {
    $labels = @($candidates | Where-Object Evidence | Select-Object -ExpandProperty Label | Sort-Object -Unique)
    if (@($labels).Count -eq 1) { return (@($labels)[0]) }
    return ''
}

function Get-ActiveChat($window) {
    return (Select-ActiveChat @(Get-ChatCandidates $window))
}

function Get-OpenableChats($candidates) {
    foreach ($group in ($candidates | Where-Object Action | Group-Object Label)) {
        $ranked = @($group.Group | Sort-Object Priority -Descending)
        if ($ranked.Count -eq 1 -or $ranked[0].Priority -gt $ranked[1].Priority) { $ranked[0] }
    }
}

function Test-ChatIsGenerating($window) {
    foreach ($button in (Elements $window ([System.Windows.Automation.ControlType]::Button))) {
        if (-not $button.Current.IsOffscreen -and $button.Current.IsEnabled -and
            ($button.Current.AutomationId -in @('stop-button', 'composer-stop-button') -or
             $button.Current.Name -in @('Stop generating', 'Stop streaming', '생성 중지', '응답 중지', '응답 생성 중지'))) { return $true }
    }
    return $false
}

function Get-AttachedFileNames($window, $composer, $names) {
    $field = $composer.Current.BoundingRectangle
    foreach ($kind in @([System.Windows.Automation.ControlType]::Button, [System.Windows.Automation.ControlType]::Text)) {
        foreach ($element in (Elements $window $kind)) {
            if ($element.Current.IsOffscreen) { continue }
            $bounds = $element.Current.BoundingRectangle
            if ($bounds.IsEmpty -or $bounds.Bottom -lt ($field.Top - 160) -or $bounds.Top -gt $field.Bottom -or
                $bounds.Right -lt $field.Left -or $bounds.Left -gt $field.Right) { continue }
            $label = ([string]$element.Current.Name).Trim()
            foreach ($name in $names) {
                if ($label -ceq $name -or $label -ceq "Remove $name" -or $label -ceq "$name 제거" -or $label -ceq "$name 삭제") {
                    $name
                }
            }
        }
    }
}

function Add-ChatAttachments($window, $composer, $files, $staging, $originalClipboard) {
    $names = @($files | ForEach-Object { $_.name })
    if (@(Get-AttachedFileNames $window $composer $names).Count) {
        throw 'The ChatGPT composer already shows an attachment with the same name.'
    }
    [void][IO.Directory]::CreateDirectory($staging)
    $paths = New-Object System.Collections.Specialized.StringCollection
    foreach ($file in $files) {
        $path = Join-Path $staging $file.name
        [IO.File]::WriteAllBytes($path, [Convert]::FromBase64String($file.content))
        [void]$paths.Add($path)
    }
    try {
        [System.Windows.Forms.Clipboard]::SetFileDropList($paths)
        if (-not (Test-ComposerFocus $window $composer)) { throw 'The ChatGPT composer lost focus before attaching files.' }
        [System.Windows.Forms.SendKeys]::SendWait('^v')
        for ($attempt = 0; $attempt -lt 20; $attempt++) {
            Start-Sleep -Milliseconds 300
            $attached = @(Get-AttachedFileNames $window $composer $names | Sort-Object -Unique)
            if ($attached.Count -eq $names.Count) { return }
        }
        throw 'The app did not confirm all attachments. Check the ChatGPT composer before retrying.'
    } finally {
        if ([System.Windows.Forms.Clipboard]::ContainsFileDropList() -and
            ([System.Windows.Forms.Clipboard]::GetFileDropList() -join "`n") -ceq ($paths -join "`n")) {
            if ($null -eq $originalClipboard) { [System.Windows.Forms.Clipboard]::Clear() }
            else { [System.Windows.Forms.Clipboard]::SetDataObject($originalClipboard, $true) }
        }
    }
}

function Get-ReplyControls($window) {
    $elements = $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($element in $elements) {
        $current = $element.Current
        $name = [string]$current.Name
        if ($current.ControlType -eq [System.Windows.Automation.ControlType]::Text -and $name) {
            [PSCustomObject]@{ Kind = 'text'; Text = ($name -replace '\s+', ' ').Trim(); Element = $null }
        } elseif ($current.ControlType -eq [System.Windows.Automation.ControlType]::Button) {
            if ($name -in @('Copy prompt', 'Copy message', '메시지 복사')) {
                [PSCustomObject]@{ Kind = 'user'; Text = ''; Element = $element }
            } elseif ($current.IsEnabled -and $name -in @('Copy', 'Copy response', '복사', '답변 복사')) {
                [PSCustomObject]@{ Kind = 'reply'; Text = ''; Element = $element }
            }
        }
    }
}

function Get-ReplyTurns($controls) {
    $parts = New-Object 'System.Collections.Generic.List[string]'
    $turn = $null
    foreach ($control in $controls) {
        if ($control.Kind -eq 'text') {
            $parts.Add($control.Text)
        } elseif ($control.Kind -eq 'user') {
            if ($turn) { $turn }
            $turn = [PSCustomObject]@{ Parts = $parts.ToArray(); User = $control.Element; Reply = $null }
            $parts.Clear()
        } elseif ($control.Kind -eq 'reply') {
            if ($turn) {
                $turn.Reply = $control.Element
                $turn
                $turn = $null
            }
            $parts.Clear()
        }
    }
    if ($turn) { $turn }
}

function Test-TurnPrompt($turn, [string]$prompt) {
    $expected = ($prompt -replace '\s+', ' ').Trim()
    return ($expected -and ($turn.Parts -ccontains $expected -or ($turn.Parts -join ' ') -ceq $expected))
}

function Find-ReplyCopy($turns, $pending, $activeChat) {
    $marker = $pending.id + '.reply.md'
    $legacy = @($turns | Where-Object { ($_.Parts -join ' ').Contains($marker) })
    if ($legacy.Count -eq 1) { return $legacy[0].Reply }
    if ($legacy.Count -gt 1) { return }

    $remembered = $script:ReplyUserControls[$pending.id]
    if ($remembered) {
        $matched = @($turns | Where-Object { ($_.User.GetRuntimeId() -join '.') -ceq $remembered })
    } elseif ($activeChat -ceq $pending.chat -and $pending.prompt) {
        $matched = @($turns | Where-Object { Test-TurnPrompt $_ $pending.prompt })
    } else { return }
    if ($matched.Count -eq 1) { return $matched[0].Reply }
}

function Test-ChatClipboardOwner([uint32]$owner, [uint32]$appProcess) {
    for ($level = 0; $owner -and $level -lt 5; $level++) {
        if ($owner -eq $appProcess) { return $true }
        $process = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $owner" -ErrorAction SilentlyContinue
        if ($null -eq $process) { return $false }
        $owner = $process.ParentProcessId
    }
    return $false
}

function Read-ChatReply($window, $button) {
    $invoke = $null
    if (-not $button.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$invoke)) { return }
    $original = [System.Windows.Forms.Clipboard]::GetDataObject()
    $before = [JevDesktopInput]::GetClipboardSequenceNumber()
    $appProcess = [uint32]$window.Current.ProcessId
    $copied = $null
    $clipboardProcess = 0
    try {
        $invoke.Invoke()
        for ($attempt = 0; $attempt -lt 10; $attempt++) {
            Start-Sleep -Milliseconds 125
            $sequence = [JevDesktopInput]::GetClipboardSequenceNumber()
            if ($sequence -eq $before) { continue }
            $clipboardProcess = [JevDesktopInput]::ClipboardOwnerProcessId()
            if (-not (Test-ChatClipboardOwner $clipboardProcess $appProcess) -or
                [JevDesktopInput]::GetClipboardSequenceNumber() -ne $sequence) { return }
            $value = [System.Windows.Forms.Clipboard]::GetText()
            $copied = [JevDesktopInput]::GetClipboardSequenceNumber()
            if ($copied -eq $sequence -and [JevDesktopInput]::ClipboardOwnerProcessId() -eq $clipboardProcess) { return $value }
        }
    } finally {
        if ($null -ne $copied -and [JevDesktopInput]::GetClipboardSequenceNumber() -eq $copied -and
            [JevDesktopInput]::ClipboardOwnerProcessId() -eq $clipboardProcess) {
            if ($null -eq $original) { [System.Windows.Forms.Clipboard]::Clear() }
            else { [System.Windows.Forms.Clipboard]::SetDataObject($original, $true) }
        }
    }
}

function Send-PlanningJob($job) {
    $window = Find-ChatWindow
    $windowPattern = $null
    if ($window.TryGetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern, [ref]$windowPattern)) {
        if ($windowPattern.Current.WindowVisualState -eq [System.Windows.Automation.WindowVisualState]::Minimized) {
            $windowPattern.SetWindowVisualState([System.Windows.Automation.WindowVisualState]::Normal)
        }
    }
    $shell = New-Object -ComObject WScript.Shell
    if (-not $shell.AppActivate($window.Current.ProcessId)) { throw 'Could not bring ChatGPT to the foreground.' }
    $candidates = @(Get-ChatCandidates $window)
    $active = Select-ActiveChat $candidates
    $opened = $false
    $confirmedByUser = [bool]$job.use_current_chat -and -not $active -and (@($candidates | Where-Object Label -CEQ $job.chat).Count -gt 0)
    if ($active -cne $job.chat -and -not $confirmedByUser) {
        $targetChat = @(Get-OpenableChats $candidates | Where-Object Label -CEQ $job.chat)
        if ($active -or $targetChat.Count -ne 1) { return @{outcome = 'waiting'; detail = '연결한 대화를 안전하게 열 수 있을 때 전송합니다.'} }
        $item = $targetChat[0]
        if ($item.Action -is [string]) {
            $item.Element.SetFocus()
            $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
            if ($null -eq $focused -or -not [System.Windows.Automation.Automation]::Compare($item.Element, $focused)) {
                throw 'Keyboard focus did not move to the named ChatGPT conversation.'
            }
            [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
        } elseif ($item.Priority -eq 2) { $item.Action.Select() }
        else { $item.Action.Invoke() }
        Start-Sleep -Milliseconds 900
        $opened = $true
    }
    $active = Get-ActiveChat $window
    if (($active -and $active -cne $job.chat) -or (-not $active -and -not ($opened -or $confirmedByUser))) {
        return @{outcome = 'waiting'; detail = '전송할 대화가 바뀌었습니다.'}
    }
    if (Test-ChatIsGenerating $window) { return @{outcome = 'waiting'; detail = 'ChatGPT가 이전 답변을 작성 중입니다.'} }
    $composer = Find-Composer $window $job.chat $confirmedByUser
    Set-ComposerFocus $window $composer
    if ((Read-Composer $composer).Trim()) { throw 'The ChatGPT composer already contains a draft.' }
    $message = [string]$job.prompt
    $previousTurns = @()
    try { $previousTurns = @(Get-ReplyControls $window | Where-Object Kind -eq 'user' | ForEach-Object { $_.Element.GetRuntimeId() -join '.' }) }
    catch { $previousTurns = $null }
    $clipboard = [System.Windows.Forms.Clipboard]::GetDataObject()
    $files = @()
    if ($job.has_attachments) {
        $files = @((Control @{action = 'attachments'; job = $job.id}).files | Where-Object { $null -ne $_ })
        if (-not $files.Count) { throw 'The queued attachments could not be retrieved.' }
    }
    $staging = Join-Path ([IO.Path]::GetTempPath()) ('jev-' + [Guid]::NewGuid().ToString())
    try {
        if ($files.Count) {
            Add-ChatAttachments $window $composer $files $staging $clipboard
            Set-ComposerFocus $window $composer
        }
        if ($message) {
            try {
                [System.Windows.Forms.Clipboard]::SetText($message)
                if (-not (Test-ComposerFocus $window $composer)) { throw 'The ChatGPT composer lost focus before paste.' }
                # Checked again here: attaching files takes seconds, and a failed paste may only clear our own text.
                if ((Read-Composer $composer).Trim()) { throw 'The ChatGPT composer already contains a draft.' }
                [System.Windows.Forms.SendKeys]::SendWait('^v')
                Start-Sleep -Milliseconds 300
            } finally {
                if ([System.Windows.Forms.Clipboard]::ContainsText() -and [System.Windows.Forms.Clipboard]::GetText() -ceq $message) {
                    if ($null -eq $clipboard) { [System.Windows.Forms.Clipboard]::Clear() }
                    else { [System.Windows.Forms.Clipboard]::SetDataObject($clipboard, $true) }
                }
            }
        }
        return Submit-ChatDraft $job $window $composer $message $opened $confirmedByUser $files $previousTurns
    } finally {
        if (Test-Path -LiteralPath $staging -PathType Container) {
            Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

function Submit-ChatDraft($job, $window, $composer, $message, $opened, $confirmedByUser, $files, $previousTurns) {
    $fileCount = @($files).Count
    $names = @($files | ForEach-Object { $_.name })
    if (-not (Wait-ComposerDraft $composer $message)) {
        if (Clear-InsertedDraft $window $composer $message) { throw 'The draft did not match the queued text, so the inserted draft was cleared.' }
        throw 'The draft did not match the queued text. Check the ChatGPT window.'
    }
    $active = Get-ActiveChat $window
    if (($active -and $active -cne $job.chat) -or (-not $active -and -not ($opened -or $confirmedByUser)) -or
        -not (Test-ComposerFocus $window $composer)) {
        throw 'The ChatGPT conversation or keyboard focus changed before delivery.'
    }
    $invoke = $null
    $button = $null
    $attempts = if ($fileCount) { 24 } else { 1 }
    for ($attempt = 0; $attempt -lt $attempts; $attempt++) {
        try {
            $button = Find-Send $window
            [void]$button.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$invoke)
            break
        } catch { if ($fileCount) { Start-Sleep -Milliseconds 300 } }
    }
    if ($fileCount -and $null -eq $button) { throw 'ChatGPT did not enable Send after attaching files.' }
    if (-not (Test-ComposerFocus $window $composer)) { throw 'The ChatGPT composer lost focus before sending.' }
    try {
        if ($null -ne $invoke) { $invoke.Invoke() }
        else { [System.Windows.Forms.SendKeys]::SendWait('{ENTER}') }
    } catch {
        return @{ outcome = 'uncertain'; detail = '전송 버튼 호출 결과를 확인하지 못했습니다. 앱에서 메시지를 확인하세요.' }
    }
    for ($attempt = 0; $attempt -lt 8; $attempt++) {
        Start-Sleep -Milliseconds 250
        try {
            $currentComposer = Find-Composer $window $job.chat $confirmedByUser
            if ((Read-Composer $currentComposer).Trim()) { continue }
            if ($fileCount -and @(Get-AttachedFileNames $window $currentComposer $names).Count) { continue }
            try {
                if ($null -ne $previousTurns) {
                    $latest = Get-ReplyTurns @(Get-ReplyControls $window) | Select-Object -Last 1
                    if ($latest) {
                        $runtimeId = $latest.User.GetRuntimeId() -join '.'
                        $matches = if ($message) { Test-TurnPrompt $latest $message }
                                   else { @($names | Where-Object { $latest.Parts -cnotcontains $_ }).Count -eq 0 }
                        if ($matches -and $runtimeId -and $previousTurns -cnotcontains $runtimeId) {
                            $script:ReplyUserControls[$job.id] = $runtimeId
                        }
                    }
                }
            } catch { }
            if ($message -or $script:ReplyUserControls[$job.id]) {
                return @{ outcome = 'sent'; detail = '전송 후 ChatGPT 입력창이 비워진 것을 확인했습니다.' }
            }
        } catch { continue }
    }
    return @{ outcome = 'uncertain'; detail = '전송 뒤 입력창이 비워졌는지 확인하지 못했습니다. 앱에서 메시지를 확인하세요.' }
}

if ($Inspect) {
    Write-Host 'Click the ChatGPT message field within 5 seconds.'
    Start-Sleep -Seconds 5
    $window = Find-ChatWindow
    Write-Host ('Paired chat visible to bridge: ' + (Get-ActiveChat $window))
    Get-ChatCandidates $window | Select-Object Label, Evidence, Priority | Format-Table -AutoSize
    $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
    if ($null -ne $focused -and $focused.Current.ProcessId -eq $window.Current.ProcessId) {
        Write-Host ('Focused control: {0} id={1} role={2} editable={3}' -f $focused.Current.ControlType.ProgrammaticName,
            $focused.Current.AutomationId, (Read-UiProperty $focused 30101), (Test-EditableInput $focused))
    }
    Get-ComposerCandidates $window | ForEach-Object {
        [PSCustomObject]@{ Type = $_.Element.Current.ControlType.ProgrammaticName;
            AutomationId = $_.Element.Current.AutomationId; Rank = $_.Rank }
    } | Format-Table -AutoSize
    $replyKinds = @(Get-ReplyControls $window | Select-Object -Last 20 -ExpandProperty Kind)
    Write-Host ('Reply controls: ' + ($replyKinds -join ' -> '))
    foreach ($type in @([System.Windows.Automation.ControlType]::Edit, [System.Windows.Automation.ControlType]::Button)) {
        Elements $window $type | Where-Object { -not $_.Current.IsOffscreen } | ForEach-Object {
            [PSCustomObject]@{ Type = $type.ProgrammaticName; AutomationId = $_.Current.AutomationId;
                Label = if ($type -eq [System.Windows.Automation.ControlType]::Button) { $_.Current.Name } else { '(input)' } }
        }
    }
    exit
}

$key = if ($ControlKey) { $ControlKey } else { Read-Host 'Local control key' -AsSecureString }
$headers = @{ 'X-JEV-Control' = [PSCredential]::new('local', $key).GetNetworkCredential().Password }
function Control($data) {
    $body = [Text.Encoding]::UTF8.GetBytes(($data | ConvertTo-Json -Compress))
    return Invoke-RestMethod -Uri ($Url.TrimEnd('/') + '/api/control') -Method Post -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $body -TimeoutSec 8
}

Write-Host 'ChatGPT desktop bridge running. Ctrl+C to stop.'
while ($true) {
    try {
        $chat = ''
        $available = ''
        $visible = ''
        $issue = 'chat-unidentified'
        try { $window = Find-ChatWindow } catch { $issue = 'no-window' }
        if ($issue -ne 'no-window') {
            try {
                $candidates = @(Get-ChatCandidates $window)
                $chat = Select-ActiveChat $candidates
                $visible = @($candidates | Select-Object -ExpandProperty Label -Unique) -join ','
                try { Remember-FocusedComposer $window $chat ($visible -split ',') } catch { }
                $available = @(Get-OpenableChats $candidates | Select-Object -ExpandProperty Label) -join ','
                if (-not $chat -and $candidates.Count) { $issue = 'visible-unconfirmed' }
            } catch { $issue = 'scan-error' }
        }
        $response = Control @{action = 'next'; chat = [string]$chat; available = $available; visible = $visible; issue = $issue}
        if ($issue -notin @('no-window', 'scan-error') -and $response.pendingReplies -and -not (Test-ChatIsGenerating $window)) {
            $turns = @(Get-ReplyTurns @(Get-ReplyControls $window))
            foreach ($pending in $response.pendingReplies) {
                try {
                    if ($chat -and $chat -cne $pending.chat) { continue }
                    $copy = Find-ReplyCopy $turns $pending $chat
                    if ($null -eq $copy) { continue }
                    $reply = Read-ChatReply $window $copy
                    if ($reply -and $reply.Length -le 40000) {
                        Control @{action = 'capture_reply'; job = $pending.id; reply = $reply} | Out-Null
                        $script:ReplyUserControls.Remove($pending.id)
                        break
                    }
                } catch { Write-Warning ('ChatGPT reply capture: ' + $_.Exception.Message) }
            }
        }
        if ($null -ne $response.job) {
            try { $result = Send-PlanningJob $response.job }
            catch { $result = @{outcome = 'failed'; detail = $_.Exception.Message} }
            Control @{action = 'delivery'; job = $response.job.id; outcome = $result.outcome; detail = $result.detail} | Out-Null
            Write-Host ($response.job.id + ' ' + $result.outcome)
        }
    } catch {
        if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 403) { throw 'Local control key or loopback connection was rejected.' }
        Write-Warning $_.Exception.Message
    }
    Start-Sleep -Seconds 2
}
