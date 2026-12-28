param(
    [string]$Url = 'http://127.0.0.1:8765',
    # Next to this script, so the default works for any user, WSL distribution or checkout location.
    [string]$Inbox = (Join-Path $PSScriptRoot 'inbox'),
    [string]$ComposerId = '',
    [string]$SendId = '',
    [Security.SecureString]$ControlKey,
    # Attachments still need focus and a paste, so they wait until no keyboard or mouse input for this long.
    [int]$AttachmentIdleSeconds = 120,
    # The launcher writes the control key to stdin, so it is in no command line, file or log.
    [switch]$KeyFromStdin,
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
    public static extern bool SetPhysicalCursorPos(int x, int y);

    [DllImport("user32.dll")]
    private static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extraInfo);

    public static void Click() {
        mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero);
        mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero);
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct LastInputInfo {
        public uint Size;
        public uint Time;
    }

    [DllImport("user32.dll")]
    private static extern bool GetLastInputInfo(ref LastInputInfo info);

    // Seconds since the last keyboard or mouse input in this session; 0 when unknown.
    public static double IdleSeconds() {
        LastInputInfo info = new LastInputInfo();
        info.Size = (uint)Marshal.SizeOf(typeof(LastInputInfo));
        if (!GetLastInputInfo(ref info)) return 0;
        return unchecked((uint)Environment.TickCount - info.Time) / 1000.0;
    }

    [DllImport("kernel32.dll")]
    private static extern uint GetCurrentThreadId();

    [DllImport("user32.dll")]
    private static extern IntPtr GetThreadDesktop(uint thread);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern bool GetUserObjectInformation(IntPtr handle, int index, System.Text.StringBuilder text, int size, out int needed);

    public static string DesktopName() {
        System.Text.StringBuilder name = new System.Text.StringBuilder(256);
        int needed;
        return GetUserObjectInformation(GetThreadDesktop(GetCurrentThreadId()), 2, name, 512, out needed) ? name.ToString() : "";
    }
}
'@
# On the launcher's hidden desktop the app is the bridge's own: it may switch chats, start new ones and move
# focus there. On the user's desktop (or when unknown) none of that is allowed.
$Hidden = [JevDesktopInput]::DesktopName() -notin @('', 'Default')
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
            # The process also owns input-indicator overlays and, while starting, unnamed windows.
            if ($_.Current.ClassName -notmatch '^Chrome_WidgetWin_' -or -not $_.Current.Name) { return $false }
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
    if ($element.Current.Name -match '(?i)search|find|rename|^chat title$|검색|찾기|이름 바꾸기|^채팅 제목$') { return $false }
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
            } elseif ([string]$element.Current.ClassName -match '(?:^|\s)ProseMirror(?:\s|$)' -or
                $name -match '^(?i:Message(?: ChatGPT)?|Ask anything|Type (?:a|your) message|Send a message|ChatGPT에게 메시지 보내기|메시지 보내기|메시지 입력|무엇이든 물어보세요)[.!…\s]*$') {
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

function Get-SendControls($window) {
    @((Elements $window ([System.Windows.Automation.ControlType]::Button)) | Where-Object {
        -not $_.Current.IsOffscreen -and $_.Current.IsEnabled -and (
            ($SendId -and $_.Current.AutomationId -eq $SendId) -or
            (-not $SendId -and ($_.Current.AutomationId -in @('send-button', 'composer-send-button') -or
                $_.Current.Name -in @('Send', 'Send message', '전송', '보내기', '메시지 보내기'))))
    })
}

function Find-Send($window) {
    $controls = @(Get-SendControls $window)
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

function ConvertTo-OwnedLines([string]$text) {
    # Ignores only how each break is encoded (CRLF, CR, paragraph separator) and non-breaking spaces.
    # Blank lines, line-end spacing and leading or trailing breaks all count.
    return (($text -replace '\r\n|[\r\u2029]', "`n") -replace '\u00A0', ' ')
}

function Test-InsertedDraft([string]$draft, [string]$message) {
    # True when the draft is our text apart from how its line breaks are represented, and the one break
    # the app ends its text with (an empty composer reads as a single break). Anything else, even one
    # space or break added or removed, may be the user's typing and must be left alone.
    $expected = ConvertTo-OwnedLines $message
    if (-not $expected.Length) { return $false }
    $actual = ConvertTo-OwnedLines $draft
    if ([string]::Equals($actual, $expected, [StringComparison]::Ordinal)) { return $true }
    return (-not $expected.EndsWith("`n", [StringComparison]::Ordinal) -and [string]::Equals($actual, $expected + "`n", [StringComparison]::Ordinal))
}

function Test-ComposerEmpty($composer) {
    # Empty only when every reading is nothing or the app's single empty paragraph. Spaces, tabs,
    # non-breaking spaces and extra breaks may be a draft the user started.
    $readings = @(Get-ComposerReadings $composer)
    if (-not $readings.Count) { return $false }
    foreach ($reading in $readings) {
        # Ordinal: a culture comparison treats ignorable characters, such as a soft hyphen, as nothing.
        $text = ConvertTo-OwnedLines $reading
        if ($text.Length -and -not [string]::Equals($text, "`n", [StringComparison]::Ordinal)) { return $false }
    }
    return $true
}

function Test-ComposerHolds($composer, [string]$message) {
    # Every reading must be exactly our text: one matching reading is not enough when another shows more.
    # A job with files only has no text, so its composer must still be empty.
    if (-not $message) { return (Test-ComposerEmpty $composer) }
    $readings = @(Get-ComposerReadings $composer)
    if (-not $readings.Count) { return $false }
    foreach ($draft in $readings) {
        if (-not (Test-InsertedDraft $draft $message)) { return $false }
    }
    return $true
}

function Wait-ComposerDraft($composer, [string]$message) {
    for ($attempt = 0; $attempt -lt 6; $attempt++) {
        if (Test-ComposerHolds $composer $message) { return $true }
        Start-Sleep -Milliseconds 250
    }
    return $false
}

function Test-DraftBeforeSend($composer, [string]$message) {
    return (Test-ComposerHolds $composer $message)
}

function Invoke-SendControl($invoke) {
    # Only through UI Automation: never a keystroke, so the user's foreground window is not touched.
    if ($null -eq $invoke) { throw 'The ChatGPT Send button does not support UI Automation Invoke.' }
    $invoke.Invoke()
}

function Get-InvokePattern($element) {
    $invoke = $null
    if ($null -ne $element -and $element.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$invoke)) { return $invoke }
    return $null
}

function Set-ComposerValue($composer, [string]$value) {
    # ValuePattern.SetValue replaces the draft without focusing the composer or using the clipboard.
    $pattern = $null
    if (-not $composer.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern) -or
        $pattern.Current.IsReadOnly) {
        throw 'The ChatGPT composer does not accept text through UI Automation.'
    }
    $pattern.SetValue($value)
}

# Only call after this job inserted $message into a composer that was empty.
function Clear-InsertedDraft($window, $composer, [string]$message) {
    try {
        # Read right before replacing, with the same rule as sending: if any reading shows anything but
        # exactly our text, the draft may be the user's and is left alone.
        if (-not $message -or -not (Test-ComposerHolds $composer $message)) { return $false }
        Set-ComposerValue $composer ''
        Start-Sleep -Milliseconds 300
        return (Test-ComposerEmpty $composer)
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
            # A chat scrolled out of the sidebar can still be opened, which is only done on the hidden desktop.
            if ($labels.Count -ne 1 -or ($element.Current.IsOffscreen -and -not $Hidden)) { continue }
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
             $button.Current.Name -in @('Stop', 'Stop generating', 'Stop streaming', '중지', '생성 중지', '응답 중지', '응답 생성 중지'))) { return $true }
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

function Get-AttachmentControls($window, $composer) {
    # Remove buttons of files attached to the composer, whatever their names.
    $field = $composer.Current.BoundingRectangle
    foreach ($element in (Elements $window ([System.Windows.Automation.ControlType]::Button))) {
        if ($element.Current.IsOffscreen) { continue }
        $bounds = $element.Current.BoundingRectangle
        if ($bounds.IsEmpty -or $bounds.Bottom -lt ($field.Top - 160) -or $bounds.Top -gt $field.Bottom -or
            $bounds.Right -lt $field.Left -or $bounds.Left -gt $field.Right) { continue }
        $label = ([string]$element.Current.Name).Trim()
        if ($label -match '^(?i:remove|delete)\b' -or $label -match '(?:제거|삭제)$') { $label }
    }
}

function Test-ForeignAttachment($window, $composer, $names) {
    # True when the composer shows an attachment that is not one of $names (none for a text-only job),
    # including one whose label does not name its file. One-to-one: each of the job's names accounts for
    # one control only, so a duplicate of one file cannot stand in for another that is missing.
    $remaining = New-Object System.Collections.Generic.List[string]
    foreach ($name in @($names)) { $remaining.Add([string]$name) }
    foreach ($label in @(Get-AttachmentControls $window $composer)) {
        $index = -1
        for ($i = 0; $i -lt $remaining.Count -and $index -lt 0; $i++) {
            $name = $remaining[$i]
            if ($label -ceq "Remove $name" -or $label -ceq "Delete $name" -or $label -ceq "$name 제거" -or $label -ceq "$name 삭제") { $index = $i }
        }
        if ($index -lt 0) { return $true }
        $remaining.RemoveAt($index)
    }
    return $false
}

function Get-ComposerBusy($window, $composer) {
    # Read-only: a draft or attachment the user left in the composer is never replaced, cleared or sent.
    # The controls are scanned first and the draft read last, so the caller writes right after the read.
    # Known limit: UI Automation has no atomic compare-and-set, so typing that lands between this last
    # read and the write (or the final read and the Send click) cannot be excluded, only kept short.
    $attached = @(Get-AttachmentControls $window $composer).Count -gt 0
    # With no text in the composer, the app offers Send only when something else, such as a file, is attached.
    $sendShown = @(Get-SendControls $window).Count -gt 0
    if (-not (Test-ComposerEmpty $composer)) {
        return @{ outcome = 'waiting'; detail = 'ChatGPT 입력창에 작성 중인 내용이 있습니다. 비워지면 전송합니다.' }
    }
    if ($attached -or $sendShown) {
        return @{ outcome = 'waiting'; detail = 'ChatGPT 입력창에 첨부 파일이 있습니다. 비워지면 전송합니다.' }
    }
    return $null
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
    # The app splits a message into several texts (at quotes, for example), so all whitespace is ignored. The
    # texts must be the whole prompt: from right after the hidden 'You said:' label to the end of the turn.
    $expected = $prompt -replace '\s', ''
    if (-not $expected) { return $false }
    $parts = @($turn.Parts)
    $tail = ''
    for ($index = $parts.Count - 1; $index -ge 0 -and $tail.Length -lt $expected.Length; $index--) {
        $tail = ($parts[$index] -replace '\s', '') + $tail
        if ($tail -ceq $expected -and ($index -eq 0 -or $parts[$index - 1] -match '[:：]\s*$')) { return $true }
    }
    return $false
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

# The reply is read from the accessibility tree, never through its copy button and the clipboard.
# In the desktop app a reply's blocks are siblings between the hidden 'ChatGPT 답변:' label and the
# reply's copy button: paragraphs and inline spans (Text, Hyperlink, List), headings (Text whose
# localized type is heading), tables (Table > row > cell) and code blocks (language label, wrap and
# 'Copy code' buttons, then the code text). Citation chips are buttons and are left out.
function Get-ReplyItems($button) {
    $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
    $items = New-Object 'System.Collections.Generic.List[object]'
    $element = $walker.GetPreviousSibling($button)
    for ($count = 0; $null -ne $element -and $count -lt 2000; $count++) {
        $current = $element.Current
        $name = [string]$current.Name
        $type = $current.ControlType
        if ($type -eq [System.Windows.Automation.ControlType]::Text -and $name.Trim() -cmatch '^(?:ChatGPT\s*(?:답변|said|의 답변)|ChatGPT 응답)\s*:?$') {
            $items.Reverse()
            return $items.ToArray()
        }
        if ($type -eq [System.Windows.Automation.ControlType]::Button -and
            $name -in @('Copy prompt', 'Copy message', '메시지 복사', 'Edit message', '메시지 편집')) { return }
        $kind = 'text'
        if ($type -eq [System.Windows.Automation.ControlType]::Table) { $kind = 'table' }
        elseif ($type -eq [System.Windows.Automation.ControlType]::Button) {
            $kind = if ($name -in @('Copy code', '코드 복사')) { 'codecopy' } else { 'chrome' }
        } elseif ($type -eq [System.Windows.Automation.ControlType]::Image) { $kind = 'chrome' }
        elseif ($type -eq [System.Windows.Automation.ControlType]::Text -and
            ($current.LocalizedControlType -in @('heading', '제목') -or [string]$current.ClassName -match '(?:^|\s)Title-')) { $kind = 'heading' }
        $items.Add([PSCustomObject]@{ Kind = $kind; Name = $name; Element = $element })
        $element = $walker.GetPreviousSibling($element)
    }
}

function ConvertTo-ReplyBlocks($items) {
    $items = @($items | ForEach-Object { [PSCustomObject]@{ Kind = $_.Kind; Name = $_.Name; Element = $_.Element; Lang = '' } })
    for ($index = 0; $index -lt $items.Count; $index++) {
        if ($items[$index].Kind -ne 'codecopy') { continue }
        if ($index + 1 -lt $items.Count -and $items[$index + 1].Kind -eq 'text') {
            $items[$index + 1].Kind = 'code'
            $label = $index - 1
            while ($label -ge 0 -and $items[$label].Kind -eq 'chrome') { $label-- }
            if ($label -ge 0 -and $items[$label].Kind -eq 'text' -and $items[$label].Name.Trim().Length -le 30 -and
                $items[$label].Name -notmatch '[\r\n]') {
                $items[$label].Kind = 'codelang'
                $items[$index + 1].Lang = $items[$label].Name.Trim()
            }
        }
    }
    $run = $null
    foreach ($item in $items) {
        if ($item.Kind -in @('text', 'chrome')) {
            # A citation chip inside a paragraph stays in the run so the paragraph is not split around it.
            if ($null -eq $run) {
                if ($item.Kind -eq 'chrome') { continue }
                $run = New-Object 'System.Collections.Generic.List[object]'
            }
            $run.Add($item)
            continue
        }
        if ($null -ne $run) { [PSCustomObject]@{ Kind = 'text'; Items = $run.ToArray(); Lang = '' }; $run = $null }
        if ($item.Kind -eq 'heading') { [PSCustomObject]@{ Kind = 'heading'; Items = @($item); Lang = '' } }
        elseif ($item.Kind -eq 'table') { [PSCustomObject]@{ Kind = 'table'; Items = @($item); Lang = '' } }
        elseif ($item.Kind -eq 'code') { [PSCustomObject]@{ Kind = 'code'; Items = @($item); Lang = $item.Lang } }
    }
    if ($null -ne $run) { [PSCustomObject]@{ Kind = 'text'; Items = $run.ToArray(); Lang = '' } }
}

function ConvertTo-MarkdownTable($rows) {
    $rows = @($rows | Where-Object { $null -ne $_ })
    if (-not $rows.Count) { return '' }
    $width = ($rows | ForEach-Object { @($_).Count } | Measure-Object -Maximum).Maximum
    $lines = for ($index = 0; $index -lt $rows.Count; $index++) {
        $cells = @($rows[$index])
        $line = for ($column = 0; $column -lt $width; $column++) {
            $cell = if ($column -lt $cells.Count) { [string]$cells[$column] } else { '' }
            (($cell -replace '\s*[\r\n]+\s*', ' ').Trim() -replace '\|', '\|')
        }
        '| ' + ($line -join ' | ') + ' |'
        if ($index -eq 0) { '| ' + ((@(1..$width) | ForEach-Object { '---' }) -join ' | ') + ' |' }
    }
    return ($lines -join "`n")
}

function Format-ReplyText([string]$text) {
    $icon = [string][char]0xFFFC
    # A link's icon ends its line in the text range; punctuation right after the link stays on that line.
    $text = ($text -replace '\r\n|\r', "`n") -replace ('\n?' + $icon + '[ \t]*\n(?=[,.;:!?)\]])'), ''
    $lines = foreach ($line in $text -split "`n") {
        $clean = ($line -replace [string][char]0xFFFC, '').TrimEnd()
        if (-not $clean.Trim() -and $line.Contains([string][char]0xFFFC)) { continue }   # a line that held only an icon
        $clean -replace '^(\s*)[•◦▪]\s+', '$1- '
    }
    return (((@($lines) -join "`n") -replace "\n{3,}", "`n`n").Trim())
}

function Format-ReplyMarkdown($pattern, $blocks) {
    $parts = foreach ($block in $blocks) {
        switch ($block.Kind) {
            'heading' { '## ' + (Format-ReplyText $block.Items[0].Name) }
            'table' { ConvertTo-MarkdownTable (Get-TableRows $block.Items[0].Element) }
            'code' {
                $code = ((Get-RunText $pattern $block.Items) -replace '\r\n|\r', "`n") -replace [string][char]0xFFFC, ''
                $longest = (@([regex]::Matches($code, '`+') | ForEach-Object { $_.Length }) + 2 | Measure-Object -Maximum).Maximum
                $fence = '`' * ($longest + 1)
                $info = if ($block.Lang -match '^[A-Za-z0-9_+#.-]+$') { $block.Lang } else { '' }
                $fence + $info + "`n" + $code.TrimEnd("`n") + "`n" + $fence
            }
            default { Format-ReplyText (Get-RunText $pattern $block.Items) }
        }
    }
    return ((@($parts | Where-Object { $_ }) -join "`n`n").Trim())
}

function Get-TableRows($table) {
    $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
    $row = $walker.GetFirstChild($table)
    while ($null -ne $row) {
        $cells = New-Object 'System.Collections.Generic.List[string]'
        $cell = $walker.GetFirstChild($row)
        while ($null -ne $cell) { $cells.Add([string]$cell.Current.Name); $cell = $walker.GetNextSibling($cell) }
        if ($cells.Count) { , $cells.ToArray() }
        $row = $walker.GetNextSibling($row)
    }
}

function Get-RunText($pattern, $items) {
    # One text range over the run keeps the app's own paragraph and list breaks; chips and other
    # buttons inside it are cut out.
    $texts = @($items | Where-Object { $_.Kind -in @('text', 'code') })
    if (-not $texts.Count) { return '' }
    $start = [System.Windows.Automation.Text.TextPatternRangeEndpoint]::Start
    $end = [System.Windows.Automation.Text.TextPatternRangeEndpoint]::End
    $run = $pattern.RangeFromChild($texts[0].Element)
    $run.MoveEndpointByRange($end, $pattern.RangeFromChild($texts[-1].Element), $end)
    $buttons = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)
    $excluded = foreach ($item in $items) {
        if ($item.Kind -eq 'chrome') { $item.Element }
        else { $item.Element.FindAll([System.Windows.Automation.TreeScope]::Descendants, $buttons) }
    }
    $cursor = $run.Clone()
    $text = New-Object System.Text.StringBuilder
    foreach ($element in $excluded) {
        try { $skip = $pattern.RangeFromChild($element) } catch { continue }
        if ($skip.CompareEndpoints($start, $cursor, $start) -lt 0 -or $skip.CompareEndpoints($start, $run, $end) -ge 0) { continue }
        $piece = $cursor.Clone()
        $piece.MoveEndpointByRange($end, $skip, $start)
        [void]$text.Append($piece.GetText(-1))
        $cursor.MoveEndpointByRange($start, $skip, $end)
    }
    [void]$text.Append($cursor.GetText(-1))
    return $text.ToString()
}

function Get-DocumentTextPattern($element) {
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    for ($level = 0; $null -ne $element -and $level -lt 40; $level++) {
        if ($element.Current.ControlType -eq [System.Windows.Automation.ControlType]::Document) {
            $pattern = $null
            if ($element.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$pattern)) { return $pattern }
        }
        $element = $walker.GetParent($element)
    }
}

function Read-ChatReply($window, $button) {
    $items = @(Get-ReplyItems $button)
    if (-not $items.Count) { return }
    $pattern = Get-DocumentTextPattern $button
    if ($null -eq $pattern) { return }
    return (Format-ReplyMarkdown $pattern @(ConvertTo-ReplyBlocks $items))
}

function Sync-PendingReplies($window, [string]$chat, $pendingReplies) {
    $turns = @(Get-ReplyTurns @(Get-ReplyControls $window))
    foreach ($pending in $pendingReplies) {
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

function Get-AttachmentDeferral([double]$idleSeconds, [int]$threshold) {
    # Attachments are pasted, which needs the foreground window and keyboard focus: only when the user is away.
    if ($idleSeconds -ge $threshold) { return $null }
    return @{ outcome = 'waiting'; detail = ('첨부 파일은 붙여넣기가 필요해 키보드·마우스 입력이 {0}초 동안 없을 때 전송합니다. 그전에는 창이나 초점을 가져오지 않습니다.' -f $threshold) }
}

function Close-AppDialog($window) {
    # A promotion can cover the whole page. Only its close button is ever pressed.
    $buttons = @(Elements $window ([System.Windows.Automation.ControlType]::Button) | Where-Object {
        -not $_.Current.IsOffscreen -and $_.Current.Name -in @('Close dialog', '대화 상자 닫기') })
    if ($buttons.Count -ne 1) { return }
    $invoke = Get-InvokePattern $buttons[0]
    if ($null -ne $invoke) { $invoke.Invoke(); Start-Sleep -Milliseconds 700 }
}

function Find-NewChatButton($window) {
    # The sidebar shows it on hover only, so it is offscreen for UI Automation but still works.
    $buttons = @(Elements $window ([System.Windows.Automation.ControlType]::Button) | Where-Object {
        $_.Current.IsEnabled -and
        $_.Current.Name -in @('Start a new chat outside of any project', 'New chat outside a project', '프로젝트에 속하지 않은 새 채팅 시작') })
    if ($buttons.Count -eq 1) { return $buttons[0] }
}

function Test-AppReady($window) {
    # After a start the sidebar's buttons come seconds before the page and the list of chats.
    return ($null -ne (Find-NewChatButton $window) -and @(Elements $window ([System.Windows.Automation.ControlType]::Edit)).Count -gt 0)
}

function Get-OpenChatTitle($window) {
    $documents = @(Elements $window ([System.Windows.Automation.ControlType]::Document) | Where-Object { -not $_.Current.IsOffscreen })
    if ($documents.Count -eq 1) { return ([string]$documents[0].Current.Name).Trim() }
    return ''
}

function Test-NewChatPage($window) {
    # An empty new chat: the app's own title and not one message. Anything else may be an existing chat.
    return ((Get-OpenChatTitle $window) -ceq 'ChatGPT' -and
        @(Get-ReplyControls $window | Where-Object Kind -ne 'text').Count -eq 0)
}

function Open-NewChat($window) {
    # Opens the empty page only: the app creates the chat when its first message is sent.
    if (Test-ChatIsGenerating $window) { return $false }
    $invoke = Get-InvokePattern (Find-NewChatButton $window)
    if ($null -eq $invoke) { return $false }
    $invoke.Invoke()
    for ($attempt = 0; $attempt -lt 8; $attempt++) {
        Start-Sleep -Milliseconds 500
        if (Test-NewChatPage $window) { return $true }
    }
    return $false
}

function Open-ListedChat($window, $item) {
    # Hidden desktop only: true once the app itself names the chat as the open one.
    if ($null -eq $item -or $item.Action -is [string]) { return $false }
    if ($item.Priority -eq 2) { $item.Action.Select() } else { $item.Action.Invoke() }
    for ($attempt = 0; $attempt -lt 10; $attempt++) {
        Start-Sleep -Milliseconds 400
        if ((Get-ActiveChat $window) -ceq $item.Label) { return $true }
    }
    return $false
}

function Test-OwnNewChat($window, $link) {
    # The open chat is the one just created only if its single message is the whole prompt that was sent.
    $turns = @(Get-ReplyTurns @(Get-ReplyControls $window))
    return ($turns.Count -eq 1 -and (Test-TurnPrompt $turns[0] $link.prompt))
}

function Set-OpenChatName($window, [string]$name) {
    # The app saves the title when its field loses focus, so focus moves to the composer: hidden desktop only.
    if (-not $Hidden) { throw 'Chats are renamed only on the hidden desktop.' }
    $title = Get-OpenChatTitle $window
    if (-not $title -or $title -ceq 'ChatGPT') { return $false }
    $findField = { @(Elements $window ([System.Windows.Automation.ControlType]::Edit) | Where-Object { $_.Current.Name -in @('Chat title', '채팅 제목') }) }
    $field = @(& $findField)
    if (-not $field.Count) {
        $menu = @(foreach ($button in (Elements $window ([System.Windows.Automation.ControlType]::Button))) {
            $pattern = $null
            if (([string]$button.Current.Name).Trim() -ceq $title -and
                $button.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$pattern)) { $pattern }
        })
        if ($menu.Count -ne 1) { return $false }
        $menu[0].Expand()
        Start-Sleep -Milliseconds 700
        $rename = @(Elements $window ([System.Windows.Automation.ControlType]::MenuItem) | Where-Object {
            $_.Current.IsEnabled -and $_.Current.Name -in @('Rename', 'Rename chat', '이름 변경', '이름 바꾸기') })
        $invoke = if ($rename.Count -eq 1) { Get-InvokePattern $rename[0] }
        if ($null -eq $invoke) { $menu[0].Collapse(); return $false }
        $invoke.Invoke()
        for ($attempt = 0; $attempt -lt 6 -and -not $field.Count; $attempt++) { Start-Sleep -Milliseconds 300; $field = @(& $findField) }
    }
    if ($field.Count -ne 1) { return $false }
    Set-ComposerValue $field[0] $name
    Start-Sleep -Milliseconds 300
    (Find-Composer $window).SetFocus()
    for ($attempt = 0; $attempt -lt 8; $attempt++) {
        Start-Sleep -Milliseconds 400
        if ((Get-OpenChatTitle $window) -ceq $name) { return $true }
    }
    return $false
}

function Connect-NewChat($window) {
    # Names the chat created for $script:CreatedChat after its JEV label. The bridge opens no other chat until this
    # is settled, so the open page can only be that chat, and the page is checked again on every try.
    $link = $script:CreatedChat
    $own = Test-OwnNewChat $window $link
    if ($own -and $link.outcome -eq 'uncertain') {
        $link.outcome = 'sent'
        try { Control @{action = 'delivery'; job = $link.id; outcome = 'sent'; detail = '새 ChatGPT 대화에서 보낸 메시지를 확인했습니다.'} | Out-Null }
        catch { Write-Warning $_.Exception.Message }
    }
    $generating = Test-ChatIsGenerating $window
    if (-not $generating) { $link.tries++ }
    if ((Get-ActiveChat $window) -ceq $link.chat) {
        # The app titles a new chat by itself while it answers, which can replace the label, so this is settled
        # after the answer, or after a while when no answer comes.
        $answered = $own -and @(Get-ReplyTurns @(Get-ReplyControls $window))[0].Reply
        if (-not $generating -and ($answered -or $link.tries -gt 10)) { $script:CreatedChat = $null }
        return
    }
    if ($link.tries -gt 30) {
        $script:CreatedChat = $null
        Write-Warning ('The new chat could not be named ' + $link.chat + '. Rename it in ChatGPT to connect it.')
        return
    }
    if ($own) { [void](Set-OpenChatName $window $link.chat) }
}

function Open-NextPendingChat($window, $candidates, [string]$chat, $pendingReplies) {
    # One chat is open at a time, so visit the others that still owe an answer, least recently visited first.
    if ([DateTime]::UtcNow -lt $script:NextVisit) { return }
    $waiting = @($pendingReplies | ForEach-Object { $_.chat })
    $next = @(Get-OpenableChats $candidates | Where-Object { $_.Label -cne $chat -and $waiting -ccontains $_.Label } |
        Sort-Object { [long]$script:Visited[$_.Label] })
    if (-not $next.Count) { return }
    $script:NextVisit = [DateTime]::UtcNow.AddSeconds(6)
    $script:Visited[$next[0].Label] = [DateTime]::UtcNow.Ticks
    [void](Open-ListedChat $window $next[0])
}

function Send-PlanningJob($job) {
    # Text-only messages never take the foreground, move focus, send keystrokes or touch the clipboard.
    $window = Find-ChatWindow
    $windowPattern = $null
    if ($window.TryGetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern, [ref]$windowPattern) -and
        $windowPattern.Current.WindowVisualState -eq [System.Windows.Automation.WindowVisualState]::Minimized) {
        return @{outcome = 'waiting'; detail = 'ChatGPT 창이 최소화되어 있습니다. 창을 복원하지 않고 다시 표시될 때 전송합니다.'}
    }
    if ($job.has_attachments -and $Hidden) {
        # Pasting needs the clipboard, which every desktop shares with the user.
        return @{outcome = 'failed'; detail = 'ChatGPT를 숨겨서 실행하는 동안에는 파일을 첨부할 수 없습니다. 파일 없이 다시 보내세요.'}
    }
    if ($job.has_attachments) {
        $deferral = Get-AttachmentDeferral ([JevDesktopInput]::IdleSeconds()) $AttachmentIdleSeconds
        if ($null -ne $deferral) { return $deferral }
    }
    $candidates = @(Get-ChatCandidates $window)
    $active = Select-ActiveChat $candidates
    $opened = $false
    $confirmedByUser = [bool]$job.use_current_chat -and -not $active -and (@($candidates | Where-Object Label -CEQ $job.chat).Count -gt 0)
    if ($job.new_chat) {
        if (-not $Hidden -or -not (Open-NewChat $window)) { return @{outcome = 'waiting'; detail = '빈 새 채팅을 열 수 있을 때 전송합니다.'} }
        $opened = $true
    } elseif ($Hidden -and $active -cne $job.chat) {
        if (Test-ChatIsGenerating $window) { return @{outcome = 'waiting'; detail = 'ChatGPT가 다른 대화의 답변을 작성 중입니다.'} }
        $targetChat = @(Get-OpenableChats $candidates | Where-Object Label -CEQ $job.chat)
        if ($targetChat.Count -ne 1 -or -not (Open-ListedChat $window $targetChat[0])) {
            return @{outcome = 'waiting'; detail = '연결한 대화를 안전하게 열 수 있을 때 전송합니다.'}
        }
    } elseif ($active -cne $job.chat -and -not $confirmedByUser) {
        $targetChat = @(Get-OpenableChats $candidates | Where-Object Label -CEQ $job.chat)
        if ($active -or $targetChat.Count -ne 1) { return @{outcome = 'waiting'; detail = '연결한 대화를 안전하게 열 수 있을 때 전송합니다.'} }
        $item = $targetChat[0]
        if ($item.Action -is [string]) {
            # This item can only be opened with the keyboard, which would take focus from the user.
            return @{outcome = 'waiting'; detail = 'ChatGPT에서 연결한 대화를 열어 두면 전송합니다. 키보드 입력으로 대화를 열지 않습니다.'}
        }
        if ($item.Priority -eq 2) { $item.Action.Select() } else { $item.Action.Invoke() }
        Start-Sleep -Milliseconds 900
        $opened = $true
    }
    $active = Get-ActiveChat $window
    if (($active -and $active -cne $job.chat) -or (-not $active -and -not ($opened -or $confirmedByUser))) {
        return @{outcome = 'waiting'; detail = '전송할 대화가 바뀌었습니다.'}
    }
    if (Test-ChatIsGenerating $window) { return @{outcome = 'waiting'; detail = 'ChatGPT가 이전 답변을 작성 중입니다.'} }
    $composer = Find-Composer $window $job.chat $confirmedByUser
    $busy = Get-ComposerBusy $window $composer
    if ($null -ne $busy) { return $busy }
    $message = [string]$job.prompt
    $previousTurns = @()
    try { $previousTurns = @(Get-ReplyControls $window | Where-Object Kind -eq 'user' | ForEach-Object { $_.Element.GetRuntimeId() -join '.' }) }
    catch { $previousTurns = $null }
    if ($job.has_attachments) {
        return Send-AttachmentDraft $job $window $composer $message $opened $confirmedByUser $previousTurns
    }
    return Send-TextDraft $job $window $composer $message $opened $confirmedByUser $previousTurns
}

function Resolve-Composer($window, $chat, $confirmedByUser, $fallback) {
    # Right after its content changes the composer can be missing from the tree for a moment.
    for ($attempt = 0; $attempt -lt 5; $attempt++) {
        try { return (Find-Composer $window $chat $confirmedByUser) } catch { Start-Sleep -Milliseconds 200 }
    }
    return $fallback
}

function Send-TextDraft($job, $window, $composer, $message, $opened, $confirmedByUser, $previousTurns) {
    if (-not $message) { throw 'The queued message has no text to send.' }
    # Read right before writing: never replace a draft the user started or send a file they attached.
    $busy = Get-ComposerBusy $window $composer
    if ($null -ne $busy) { return $busy }
    try { Set-ComposerValue $composer $message }
    catch {
        $reason = $_.Exception.Message
        if (Clear-InsertedDraft $window $composer $message) { throw "The text could not be set in the ChatGPT composer ($reason). The inserted text was cleared." }
        throw "The text could not be set in the ChatGPT composer ($reason). Check the ChatGPT window."
    }
    $composer = Resolve-Composer $window $job.chat $confirmedByUser $composer
    return Submit-ChatDraft $job $window $composer $message $opened $confirmedByUser @() $previousTurns $false
}

# Attachments only, and only after Get-AttachmentDeferral: the app accepts files through a paste.
function Send-AttachmentDraft($job, $window, $composer, $message, $opened, $confirmedByUser, $previousTurns) {
    $deferral = Get-AttachmentDeferral ([JevDesktopInput]::IdleSeconds()) $AttachmentIdleSeconds
    if ($null -ne $deferral) { return $deferral }
    $shell = New-Object -ComObject WScript.Shell
    if (-not $shell.AppActivate($window.Current.ProcessId)) { throw 'Could not bring ChatGPT to the foreground.' }
    Set-ComposerFocus $window $composer
    $busy = Get-ComposerBusy $window $composer
    if ($null -ne $busy) { return $busy }
    $clipboard = [System.Windows.Forms.Clipboard]::GetDataObject()
    $files = @((Control @{action = 'attachments'; job = $job.id}).files | Where-Object { $null -ne $_ })
    if (-not $files.Count) { throw 'The queued attachments could not be retrieved.' }
    $staging = Join-Path ([IO.Path]::GetTempPath()) ('jev-' + [Guid]::NewGuid().ToString())
    try {
        Add-ChatAttachments $window $composer $files $staging $clipboard
        Set-ComposerFocus $window $composer
        if ($message) {
            try {
                [System.Windows.Forms.Clipboard]::SetText($message)
                if (-not (Test-ComposerFocus $window $composer)) { throw 'The ChatGPT composer lost focus before paste.' }
                # Checked again here: attaching files takes seconds, and a failed paste may only clear our own text.
                if (-not (Test-ComposerEmpty $composer)) { throw 'The ChatGPT composer already contains a draft.' }
                [System.Windows.Forms.SendKeys]::SendWait('^v')
                Start-Sleep -Milliseconds 300
            } finally {
                if ([System.Windows.Forms.Clipboard]::ContainsText() -and [System.Windows.Forms.Clipboard]::GetText() -ceq $message) {
                    if ($null -eq $clipboard) { [System.Windows.Forms.Clipboard]::Clear() }
                    else { [System.Windows.Forms.Clipboard]::SetDataObject($clipboard, $true) }
                }
            }
        }
        return Submit-ChatDraft $job $window $composer $message $opened $confirmedByUser $files $previousTurns $true
    } finally {
        if (Test-Path -LiteralPath $staging -PathType Container) {
            Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

# Clears our own text (never anything else) and fails the delivery with $reason.
function Stop-OwnDraft($window, $composer, [string]$message, [string]$reason) {
    if (Clear-InsertedDraft $window $composer $message) { throw "$reason The inserted text was cleared." }
    throw "$reason Check the ChatGPT window."
}

function Submit-ChatDraft($job, $window, $composer, $message, $opened, $confirmedByUser, $files, $previousTurns, [bool]$requireFocus = $true) {
    $fileCount = @($files).Count
    $names = @($files | ForEach-Object { $_.name })
    if (-not (Wait-ComposerDraft $composer $message)) {
        Stop-OwnDraft $window $composer $message 'The draft did not match the queued text, so it was not sent.'
    }
    $active = Get-ActiveChat $window
    if (($active -and $active -cne $job.chat) -or (-not $active -and -not ($opened -or $confirmedByUser))) {
        Stop-OwnDraft $window $composer $message 'The ChatGPT conversation changed before delivery.'
    }
    if ($job.new_chat -and -not (Test-NewChatPage $window)) {
        Stop-OwnDraft $window $composer $message 'The new chat was no longer empty before delivery.'
    }
    if ($requireFocus -and -not (Test-ComposerFocus $window $composer)) {
        Stop-OwnDraft $window $composer $message 'Keyboard focus left the ChatGPT composer before delivery.'
    }
    $button = $null
    # The Send button appears only once the app has taken the new text in, and may need a moment.
    $attempts = if ($fileCount) { 24 } else { 8 }
    for ($attempt = 0; $attempt -lt $attempts; $attempt++) {
        try { $button = Find-Send $window; break } catch { Start-Sleep -Milliseconds 250 }
    }
    if ($null -eq $button) {
        $reason = if ($fileCount) { 'ChatGPT did not enable Send after attaching files.' } else { 'An enabled send button could not be identified.' }
        Stop-OwnDraft $window $composer $message $reason
    }
    $invoke = Get-InvokePattern $button
    if ($null -eq $invoke) { Stop-OwnDraft $window $composer $message 'The ChatGPT Send button does not support UI Automation Invoke.' }
    if ($requireFocus -and -not (Test-ComposerFocus $window $composer)) {
        Stop-OwnDraft $window $composer $message 'The ChatGPT composer lost focus before sending.'
    }
    # Only this job's own files may be attached: never submit one the user added.
    if (Test-ForeignAttachment $window $composer $names) {
        Stop-OwnDraft $window $composer $message 'Another attachment is in the ChatGPT composer, so nothing was sent.'
    }
    # The user may have typed while Send was found and attachments scanned: read the draft again last,
    # with nothing slow between this read and the click.
    if (-not (Test-DraftBeforeSend $composer $message)) {
        Stop-OwnDraft $window $composer $message 'The draft changed before sending, so it was not sent.'
    }
    try { Invoke-SendControl $invoke } catch {
        return @{ outcome = 'uncertain'; detail = '전송 버튼 호출 결과를 확인하지 못했습니다. 앱에서 메시지를 확인하세요.' }
    }
    $attempts = if ($job.new_chat) { 24 } else { 8 }   # the app also has to create the chat
    for ($attempt = 0; $attempt -lt $attempts; $attempt++) {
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

if ($Hidden) { [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false) }   # the launcher reads this through a pipe
if ($KeyFromStdin) {
    $ControlKey = ConvertTo-SecureString -String ([Console]::In.ReadLine()) -AsPlainText -Force
}

if ($Inspect) {
    if ($Hidden) {
        for ($attempt = 0; $attempt -lt 30; $attempt++) {
            Start-Sleep -Seconds 1
            try { $window = Find-ChatWindow; Close-AppDialog $window; if (Test-AppReady $window) { Start-Sleep -Seconds 2; break } } catch { }
        }
    } else {
        Write-Host 'Click the ChatGPT message field within 5 seconds.'
        Start-Sleep -Seconds 5
    }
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
    @(foreach ($type in @([System.Windows.Automation.ControlType]::Edit, [System.Windows.Automation.ControlType]::Button)) {
        Elements $window $type | Where-Object { -not $_.Current.IsOffscreen } | ForEach-Object {
            [PSCustomObject]@{ Type = $type.ProgrammaticName; AutomationId = $_.Current.AutomationId;
                Label = if ($type -eq [System.Windows.Automation.ControlType]::Button) { $_.Current.Name } else { '(input)' } }
        }
    }) | Format-Table -AutoSize
    exit
}

$key = if ($ControlKey) { $ControlKey } else { Read-Host 'Local control key' -AsSecureString }
$headers = @{ 'X-JEV-Control' = [PSCredential]::new('local', $key).GetNetworkCredential().Password }
function Control($data) {
    $body = [Text.Encoding]::UTF8.GetBytes(($data | ConvertTo-Json -Compress))
    return Invoke-RestMethod -Uri ($Url.TrimEnd('/') + '/api/control') -Method Post -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $body -TimeoutSec 8
}

$script:CreatedChat = $null
$script:Visited = @{}
$script:NextVisit = [DateTime]::MinValue
Write-Host 'ChatGPT desktop bridge running. Ctrl+C to stop.'
while ($true) {
    try {
        $chat = ''
        $available = ''
        $visible = ''
        $canCreate = ''
        $issue = 'chat-unidentified'
        try { $window = Find-ChatWindow } catch { $issue = 'no-window' }
        if ($issue -ne 'no-window') {
            try {
                if ($Hidden) {
                    Close-AppDialog $window
                    if ($script:CreatedChat) { Connect-NewChat $window }
                    if (-not $script:CreatedChat -and (Test-AppReady $window)) { $canCreate = 'ready' }
                }
                $candidates = @(Get-ChatCandidates $window)
                $chat = Select-ActiveChat $candidates
                $visible = @($candidates | Select-Object -ExpandProperty Label -Unique) -join ','
                try { Remember-FocusedComposer $window $chat ($visible -split ',') } catch { }
                # Until a new chat is connected nothing else is claimed: opening another chat would lose it.
                if (-not $script:CreatedChat) { $available = @(Get-OpenableChats $candidates | Select-Object -ExpandProperty Label) -join ',' }
                if (-not $chat -and $candidates.Count) { $issue = 'visible-unconfirmed' }
            } catch { $issue = 'scan-error'; $canCreate = '' }
        }
        $response = Control @{action = 'next'; chat = [string]$chat; available = $available; visible = $visible; issue = $issue
            hidden = $(if ($Hidden) { 'yes' } else { '' }); new_chat = $canCreate}
        if ($issue -notin @('no-window', 'scan-error') -and $response.pendingReplies -and -not (Test-ChatIsGenerating $window)) {
            Sync-PendingReplies $window $chat $response.pendingReplies
        }
        if ($null -ne $response.job) {
            try { $result = Send-PlanningJob $response.job }
            catch { $result = @{outcome = 'failed'; detail = $_.Exception.Message} }
            if ($response.job.new_chat -and $result.outcome -in @('sent', 'uncertain')) {
                # Kept before reporting: a lost report must not lose the chat.
                $script:CreatedChat = @{ id = $response.job.id; chat = $response.job.chat; prompt = $response.job.prompt; outcome = $result.outcome; tries = 0 }
            }
            Control @{action = 'delivery'; job = $response.job.id; outcome = $result.outcome; detail = $result.detail} | Out-Null
            Write-Host ($response.job.id + ' ' + $result.outcome)
        } elseif ($Hidden -and -not $script:CreatedChat -and $response.pendingReplies -and -not (Test-ChatIsGenerating $window)) {
            Open-NextPendingChat $window $candidates $chat $response.pendingReplies
        }
    } catch {
        if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 403) { throw 'Local control key or loopback connection was rejected.' }
        Write-Warning $_.Exception.Message
    }
    Start-Sleep -Seconds 2
}
