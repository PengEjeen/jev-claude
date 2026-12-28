"""What an agent session is working on, read from its local transcript: title, request, narration, recent steps and history.

Only descriptions leave this module. Shell command text, file contents, tool results and URL paths are never returned.
"""
import json
import math
import re
from collections import deque
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

TEXT_LIMIT = 240
TARGET_LIMIT = 80
STEP_LIMIT = 24
REQUEST_FILE_LIMIT = 16 * 1024
TASK_LIMIT = 16
HISTORY_SECONDS = 3 * 60 * 60
HISTORY_LIMIT = 24
IDLE_SECONDS = 10 * 60
TITLE_LIMIT = 80
FOLLOWUP_CHARS = 30   # heuristic: a request this short (after tags and paths are removed) is a follow-up that only makes sense with the one before it
KINDS = {'Read': 'read', 'Glob': 'read', 'Grep': 'read', 'Edit': 'edit', 'Write': 'edit', 'NotebookEdit': 'edit', 'Bash': 'run',
         'Agent': 'delegate', 'Task': 'delegate', 'Workflow': 'delegate', 'WebSearch': 'web', 'WebFetch': 'web'}
CODEX_KINDS = {'shell': 'run', 'exec_command': 'run', 'local_shell_call': 'run', 'apply_patch': 'edit', 'web_search_call': 'web'}
# The JEV hook replaces the prompt with a workflow call; the user's own words are in this file.
JEV_WRAPPER = re.compile(r'\[JEV-WF\].{0,400}?"requestFile"\s*:\s*"((?:[^"\\\n]|\\.){1,1000})"', re.S)  # a JSON string, relative or absolute
REQUEST_PATH = re.compile(r'(?:/(?:.*/)?)?\.jev/requests/[A-Za-z0-9][\w.-]*\.md')

FILLER = re.compile(r'^(?:(?:안녕하세요|안녕|하이|헬로|혹시|음+|어+|아|저기|그리고|근데|자|네|응|그럼|그러면|이제|좀|hello|hi|hey|please|pls|thanks|thank you'
                    r'|ok|okay|so|well|can you|could you|would you)(?:\s+|$))+', re.I)
HEADING = re.compile(r'\s*#{1,3}\s+\S')
PATH_TOKEN = re.compile(r'^[("\'@]*(?:(?:~|\.{1,2})?/|[A-Za-z]:[\\/])|/.*/|/.*\.[A-Za-z]\w{0,7}\b')


def task_name(text):
    """The first meaningful clause of a title or request, at most TASK_LIMIT characters. '' when there is none."""
    if not isinstance(text, str):
        return ''
    text = re.sub(r'```.*?(?:```|$)', '\n', text[:4000], flags=re.S)
    text = re.sub(r'\[(?:Image|Pasted text)[^\]\n]*\]', ' ', text)
    text = re.sub(r'\[([^\]\n]*)\]\([^)\n]*\)', r'\1', text)
    text = re.sub(r'(?:[a-z][a-z0-9+.-]*://|www\.)\S+|<[^<>\n]{0,200}>', ' ', text, flags=re.I)
    for line in text.splitlines():
        line = re.sub(r'^\s*(?:(?:#{1,6}|>|[-*+]|\d+[.)])\s+)+', '', line)
        line = re.sub(r'[*`]|~~|__', '', line)
        line = ' '.join(token for token in line.split() if not PATH_TOKEN.search(token))
        for clause in re.split(r'[.!?,;:。…]+(?=\s|$)', line):
            clause = FILLER.sub('', clause.strip(' -~^|ㅋㅎㅠ')).strip(' -~^|')
            if not re.search(r'[^\W_]', clause):
                continue
            if len(clause) <= TASK_LIMIT:
                return clause
            head = clause[:TASK_LIMIT - 1]
            if clause[TASK_LIMIT - 1] != ' ' and ' ' in head:
                head = head.rsplit(' ', 1)[0]
            return head.rstrip(' -(') + '…'
    return ''


def plain_text(text):
    """The user's words without code, image tags, links and paths, on one line. '' when nothing is left."""
    if not isinstance(text, str):
        return ''
    text = re.sub(r'```.*?(?:```|$)', ' ', text[:4000], flags=re.S)
    text = re.sub(r'\[(?:Image|Pasted text)[^\]\n]*\]', ' ', text)
    text = re.sub(r'\[([^\]\n]*)\]\([^)\n]*\)', r'\1', text)
    text = re.sub(r'(?:[a-z][a-z0-9+.-]*://|www\.)\S+|<[^<>\n]{0,200}>', ' ', text, flags=re.I)
    text = re.sub(r'[*`]|~~|__|^\s*(?:#{1,6}|>)\s+', '', text, flags=re.M)
    return ' '.join(token for token in text.split() if not PATH_TOKEN.search(token))


def is_followup(text):
    return len(plain_text(text)) <= FOLLOWUP_CHARS


def first_sentence(text):
    """One readable sentence of an assistant message: no tables, headings or markdown marks."""
    if not isinstance(text, str):
        return ''
    for line in text[:4000].splitlines():
        line = re.sub(r'^\s*(?:(?:#{1,6}|>|[-*+]|\d+[.)])\s+)+', '', line.strip())
        if not line or line.startswith('|') or set(line) <= set('-=_*` '):
            continue
        line = re.sub(r'[*`]|~~|__', '', line)
        line = re.sub(r'\[([^\]\n]*)\]\([^)\n]*\)', r'\1', line).strip()
        if line:
            return clip(re.split(r'(?<=[.!?。])\s+', line)[0])
    return ''


READ_VERBS = ('read', 'find', 'list', 'search', 'check', 'inspect', 'look', 'show', 'grep', 'cat', 'view', 'get', 'fetch', 'scan', 'count', 'compare', 'open', 'see', 'review', 'locate', 'print', 'dump')
EDIT_VERBS = ('rewrite', 'update', 'add', 'remove', 'replace', 'drop', 'fix', 'change', 'rename', 'create', 'write', 'insert', 'delete', 'patch', 'apply', 'move', 'implement', 'edit', 'refactor', 'clean', 'set', 'make', 'convert', 'migrate', 'extract', 'split', 'merge', 'restore', 'revert', 'commit', 'tidy', 'simplify')
RUN_VERBS = ('run', 'test', 'build', 'verify', 'recheck', 'start', 'lint', 'install', 'typecheck', 'execute', 'launch', 'rerun', 'restart', 'stop', 'deploy', 'format')


def bash_kind(description):
    """read / edit / run from the first verb of the description the agent gave the command; the command text itself is never looked at."""
    word = re.match(r'\s*([A-Za-z]+)', description or '')
    verb = word.group(1).lower() if word else ''
    return 'read' if verb in READ_VERBS else 'edit' if verb in EDIT_VERBS else 'run'


def recent(work, now):
    """Applied on every poll, not at parse time: parsed sessions are cached while the clock moves on."""
    # Whole minutes, so a stretch crossing the limit does not change the status ETag on every poll.
    since = math.ceil((now - HISTORY_SECONDS) / 60) * 60
    return {**work, 'history': [{**item, 'from': max(item['from'], since), 'to': min(item['to'], now)} for item in work['history']
                                if item['to'] >= since and item['from'] <= now]}


def clip(value, limit=TEXT_LIMIT):
    if not isinstance(value, str):
        return ''
    text = ' '.join(value[:limit * 8].split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def encode_dir(path):
    """Claude Code names a transcript folder after the launch directory with every other character replaced by '-'."""
    return re.sub(r'[^A-Za-z0-9]', '-', path)


def launch_dir(folder, cwd, homes):
    """The directory the session was started in, so `cd` into a subfolder does not look like another project.

    A session started in the home directory is not a project of its own: it counts for the directory it works in.
    """
    if not isinstance(cwd, str) or not cwd:
        return cwd
    for candidate in (Path(cwd), *Path(cwd).parents):
        if encode_dir(str(candidate)) == folder:
            return cwd if candidate in homes else str(candidate)
    return cwd


def step_target(name, args):
    if not isinstance(args, dict):
        return ''
    if name in ('Read', 'Edit', 'Write', 'NotebookEdit'):
        value = args.get('file_path') or args.get('notebook_path')
        if not isinstance(value, str):
            return ''
        if '/tool-results/' in value:  # saved tool output, not a project file
            return '이전 도구 결과'
        return clip(Path(value).name, TARGET_LIMIT)
    if name == 'WebFetch':
        try:
            return clip(urlsplit(args.get('url') or '').hostname, TARGET_LIMIT)
        except (TypeError, ValueError, AttributeError):
            return ''
    if name == 'TodoWrite':
        return todo_text(args)
    if name == 'Bash' and not clip(args.get('description')):
        return command_label(args.get('command'))
    if name == 'Skill' and isinstance(args.get('skill'), str):
        return clip(args['skill'].rsplit(':', 1)[-1], TARGET_LIMIT)
    key = {'Bash': 'description', 'Agent': 'description', 'Task': 'description', 'Grep': 'pattern', 'Glob': 'pattern',
           'WebSearch': 'query', 'Skill': 'skill', 'Workflow': 'name'}.get(name)
    return clip(args.get(key), TARGET_LIMIT) if key else ''


FILE_PROGS = ('cat', 'head', 'tail', 'less', 'nl', 'wc', 'sed', 'grep', 'rg', 'ls', 'stat', 'diff')
GIT_SUBS = ('status', 'diff', 'log', 'show', 'add', 'commit', 'stash', 'checkout', 'switch', 'branch', 'restore', 'merge', 'rebase', 'pull', 'push', 'fetch')


def file_names(prog, args):
    """Base names (at most two) of plain file-name words; every other word, flag, path and pattern is dropped."""
    for i, word in enumerate(args):
        if re.search(r'[|&;<>]', word):   # the next command is none of our business
            args = args[:i]
            break
    words = [w for w in args if not w.startswith('-')]
    if prog in ('sed', 'grep', 'rg'):   # shortcut: the first word is taken as the expression, so `grep -e x f.py` still hides it, `-f file` is not special-cased
        words = words[1:]
    names = [w.rsplit('/', 1)[-1] for w in words if re.fullmatch(r'[\w./+-]+', w) and not w.endswith('/')]
    return [n for n in names if re.fullmatch(r'[\w+-][\w.+-]*\.[A-Za-z0-9]{1,8}', n)][:2]


def command_label(command):
    """A plain label from the program name alone; arguments, paths and the command text never leave this function."""
    if not isinstance(command, str):
        return ''
    command = command[:2000]
    while True:   # leading `cd <dir> &&`, `cd <dir>;` and env assignments
        stripped = re.sub(r'^\s*(?:cd\s+\S+\s*(?:&&|;)|\w+=\S*)\s*', '', command)
        if stripped == command:
            break
        command = stripped
    words = command.split()
    if words and Path(words[0]).name in ('npx', 'pnpx', 'bunx'):
        words = words[1:]
    elif words and Path(words[0]).name in ('python', 'python3') and words[1:2] == ['-m']:
        words = words[2:]
    prog = Path(words[0]).name if words else ''
    sub = words[1] if len(words) > 1 else ''
    if prog in ('pytest', 'vitest', 'jest') or prog in ('npm', 'pnpm', 'yarn') and sub == 'test':
        return '테스트 실행'
    if prog in ('tsc', 'eslint', 'ruff', 'oxlint'):
        return '타입·린트 검사'
    if prog == 'vite' and sub == 'build' or prog in ('npm', 'pnpm', 'yarn') and sub == 'run' and words[2:3] == ['build']:
        return '빌드'
    if prog in ('npm', 'pnpm', 'yarn') and sub in ('ci', 'install', 'i') or prog in ('pip', 'pip3') and sub == 'install':
        return '의존성 설치'
    if prog in FILE_PROGS:
        label = '파일 읽기' if prog in ('cat', 'head', 'tail', 'ls', 'grep', 'rg') or prog == 'sed' and sub == '-n' else prog
        return ' · '.join([label, ', '.join(file_names(prog, words[1:]))] if file_names(prog, words[1:]) else [label])
    if prog == 'find':
        return '파일 읽기'
    if prog == 'git':
        return f'git {sub}' if sub in GIT_SUBS else 'git'
    if prog in ('export', 'set', 'unset'):   # environment changes carry only values
        return ''
    return prog if prog == 'git' or re.fullmatch(r'[\w.+-]{1,40}', prog) else ''


def todo_text(args):
    todos = [t for t in args.get('todos') or [] if isinstance(t, dict)] if isinstance(args.get('todos'), list) else []
    for status in ('in_progress', 'pending'):
        for todo in todos:
            if todo.get('status') == status:
                return clip(todo.get('activeForm') or todo.get('content'), TARGET_LIMIT)
    return ''


def prompt_text(content):
    """The text the user typed, or '' for tool results and injected blocks."""
    if isinstance(content, list):
        content = '\n'.join(b['text'] for b in content if isinstance(b, dict) and b.get('type') == 'text' and isinstance(b.get('text'), str))
    if not isinstance(content, str) or content.lstrip().startswith(('<', 'Caveat:', '[Request interrupted')):
        return ''
    return content


class Work:
    def __init__(self, title='', child=False):
        self.child = child   # a sub-agent's prompt comes from its lead, so it is not a user request
        self.prompted = False
        self.stretches = []  # [from, to, request or None]
        self.title, self.fixed_title, self.custom_title = '', False, False
        self.describe(title)
        self.request = self.note = ''
        self.since = None
        self.steps = deque(maxlen=STEP_LIMIT)

    def describe(self, title):
        """A sub-agent's description from its meta file, which may appear after its first records were read."""
        if clip(title):
            self.title, self.fixed_title = clip(title), True

    @staticmethod
    def at(record):
        try:
            return datetime.fromisoformat(record['timestamp'].replace('Z', '+00:00')).timestamp()
        except (ArithmeticError, KeyError, ValueError, AttributeError, TypeError):
            return None

    def start(self, text, record):
        self.request, self.note, self.since = text, '', self.at(record)
        self.steps.clear()
        self.prompted = True
        self.active(record, None if self.child else text)

    def active(self, record, request=None):
        """A new request or a long enough pause begins a new stretch of work."""
        at = self.at(record)
        if at is None:
            return
        last = self.stretches[-1] if self.stretches else None
        if request is None and last and at - last[1] < IDLE_SECONDS and last[0] - at < IDLE_SECONDS:
            last[0], last[1] = min(last[0], at), max(last[1], at)
        else:
            self.stretches.append([at, at, request if request is not None else last and last[2]])

    def step(self, name, kind, target, record):
        self.steps.append({'tool': clip(name, 60), 'kind': kind, 'target': target, 'at': self.at(record)})

    def claude(self, record):
        kind = record.get('type')
        if kind in ('ai-title', 'custom-title') and not self.fixed_title:
            self.title = clip(record.get('aiTitle') or record.get('customTitle')) or self.title
            self.custom_title = self.custom_title or kind == 'custom-title'   # a name the user chose stays
        if kind == 'last-prompt' and not self.request and isinstance(record.get('lastPrompt'), str):
            self.request = record['lastPrompt']   # a long turn can push the prompt itself out of the tail that is read
        message = record.get('message')
        content = message.get('content') if isinstance(message, dict) else None
        requested = kind == 'user' and not (record.get('isMeta') or record.get('isCompactSummary')
                                            or record.get('isSidechain') and not self.child
                                            or isinstance(content, list) and any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in content))
        text = prompt_text(content) if requested else ''
        if text.strip():
            self.start(text, record)
        elif kind in ('user', 'assistant'):
            self.active(record)
        if kind == 'assistant' and isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get('type') == 'text':
                    self.note = clip(block.get('text')) or self.note
                elif block.get('type') == 'tool_use' and isinstance(block.get('name'), str):
                    name = block['name']
                    target = step_target(name, block.get('input'))
                    kind = KINDS.get(name, 'other')
                    if name == 'Bash' and target:
                        described = isinstance(block.get('input'), dict) and clip(block['input'].get('description'))
                        kind = bash_kind(target) if described else 'read' if target.startswith('파일 읽기') else 'run'
                    self.step(name.rsplit('__', 1)[-1], kind, target, record)

    def codex(self, record):
        payload = record.get('payload')
        if not isinstance(payload, dict):
            return
        kind = payload.get('type')
        requested = record.get('type') == 'event_msg' and kind == 'user_message' and bool(prompt_text(payload.get('message')).strip())
        if requested:
            return self.start(prompt_text(payload['message']), record)
        if record.get('type') in ('event_msg', 'response_item'):
            self.active(record)
        if record.get('type') == 'event_msg' and kind == 'agent_message':
            self.note = clip(payload.get('message')) or self.note
        elif record.get('type') == 'response_item' and kind in ('function_call', 'custom_tool_call', 'local_shell_call', 'web_search_call'):
            name = payload.get('name') if isinstance(payload.get('name'), str) else kind
            self.step(name, CODEX_KINDS.get(name, 'other'), '', record)

    def result(self, project, live=False):
        title = '' if 'JEV-WF' in self.title else self.title   # named after the wrapper, which says nothing about the work
        if self.child and title == 'plan':
            title = '작업 분해 계획'
        names = {}

        def name_of(words):
            if words not in names:
                names[words] = '' if self.child else task_name(words)
            return names[words]

        def own(request):
            return name_of(self.words(project, request))

        # What the session is about: the last request that stands on its own. A short follow-up ("remove those too") only
        # makes sense with it, so it is shown as "topic -> follow-up" and the work keeps the topic's name.
        latest = self.words(project, self.request)
        topic, follow = latest, ''
        if latest and not self.child and is_followup(latest):
            later = None
            for begin, end, earlier in reversed(sorted(self.stretches, key=lambda s: s[:2])):
                if later is not None and later - end >= IDLE_SECONDS:
                    break   # the chain is broken: older work is not what this request follows
                later = begin
                words = self.words(project, earlier) if earlier and earlier != self.request else ''
                if words and not is_followup(words):
                    topic, follow = words, latest
                    break
        short = name_of(topic) or task_name(title)
        history = []
        ordered = sorted(self.stretches, key=lambda s: s[:2])
        for index, (start, end, request) in enumerate(ordered):
            if request is None and not self.prompted:
                request = self.request   # only `last-prompt` is left of it
            is_latest = index == len(ordered) - 1
            task = (short or own(request or '')) if is_latest else (own(request or '') or task_name(title))
            if history and history[-1]['task'] == task and start - history[-1]['to'] < IDLE_SECONDS:
                history[-1]['to'] = max(history[-1]['to'], end)
            else:
                history.append({'from': start, 'to': end, 'task': task})
        if follow:
            request_text = clip(f"{plain_text(topic) or topic} → {plain_text(follow) or '(첨부)'}")
        else:
            request_text = clip(plain_text(topic or latest) or topic or latest)   # without tags such as <pasted_content>
        # the automatic title is written once, early; the request says what is being done now (a title the user chose stays)
        if topic and not self.child and not self.custom_title and not self.fixed_title:
            title = clip(plain_text(topic), TITLE_LIMIT) or title
        if self.child and live and self.steps and self.steps[-1]['target']:
            title = clip(f"{title} · {self.steps[-1]['target']}", TITLE_LIMIT)
        return {'title': title, 'request': request_text, 'note': first_sentence(self.note) or self.note, 'since': self.since,
                'steps': list(self.steps), 'task': short, 'history': history[-HISTORY_LIMIT:]}

    def words(self, project, request):
        """The user's own words for a prompt, looking through the JEV wrapper."""
        if not request.startswith('[JEV-WF]'):
            return self.cleaned(request)
        wrapped = JEV_WRAPPER.match(request)
        try:
            return self.read_request(project, json.loads(f'"{wrapped.group(1)}"')) if wrapped else ''
        except ValueError:
            return ''

    def cleaned(self, request):
        """A lead's request from a pasted document is named by its heading; a worker's prompt loses its boilerplate."""
        if not self.child:
            first = next((line for line in request.splitlines() if line.strip()), '')
            return first.strip() if HEADING.match(first) else request
        while True:
            request = request.lstrip()
            if request.startswith('Skill:'):
                request = request.partition('\n')[2]
            elif request.startswith('[Workflow harness'):
                request = re.split(r'\n\s*\n', request, 1)[1] if re.search(r'\n\s*\n', request) else ''
            else:
                return request

    @staticmethod
    def read_request(project, reference):
        """`reference` is `.jev/requests/<name>.md`, or an absolute path to one inside the project directory."""
        try:
            if not project or not REQUEST_PATH.fullmatch(reference) or '..' in reference.split('/'):
                return ''
            root = Path(project).resolve()
            path = (root / reference).resolve()   # an absolute reference replaces root
            if reference.startswith('/'):
                inside = path.parent.name == 'requests' and path.parent.parent.name == '.jev' and root in path.parents
            else:
                inside = path.parent == root / '.jev' / 'requests'
            if not inside or not path.is_file():
                return ''
            with path.open('rb') as stream:
                return stream.read(REQUEST_FILE_LIMIT).decode('utf-8', 'ignore')
        except (OSError, RuntimeError, TypeError, ValueError):
            return ''
