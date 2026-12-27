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
KINDS = {'Read': 'read', 'Glob': 'read', 'Grep': 'read', 'Edit': 'edit', 'Write': 'edit', 'NotebookEdit': 'edit', 'Bash': 'run',
         'Agent': 'delegate', 'Task': 'delegate', 'Workflow': 'delegate', 'WebSearch': 'web', 'WebFetch': 'web'}
CODEX_KINDS = {'shell': 'run', 'exec_command': 'run', 'local_shell_call': 'run', 'apply_patch': 'edit', 'web_search_call': 'web'}
# The JEV hook replaces the prompt with a workflow call; the user's own words are in this file.
JEV_WRAPPER = re.compile(r'\[JEV-WF\].{0,400}?"requestFile"\s*:\s*"((?:[^"\\\n]|\\.){1,1000})"', re.S)  # a JSON string, relative or absolute
REQUEST_PATH = re.compile(r'(?:/(?:.*/)?)?\.jev/requests/[A-Za-z0-9][\w.-]*\.md')

FILLER = re.compile(r'^(?:(?:안녕하세요|안녕|하이|헬로|혹시|음+|어+|아|저기|그리고|근데|자|네|응|그럼|그러면|이제|좀|hello|hi|hey|please|pls|thanks|thank you'
                    r'|ok|okay|so|well|can you|could you|would you)(?:\s+|$))+', re.I)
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
        return clip(Path(value).name, TARGET_LIMIT) if isinstance(value, str) else ''
    if name == 'WebFetch':
        try:
            return clip(urlsplit(args.get('url') or '').hostname, TARGET_LIMIT)
        except (TypeError, ValueError, AttributeError):
            return ''
    key = {'Bash': 'description', 'Agent': 'description', 'Task': 'description', 'Grep': 'pattern', 'Glob': 'pattern',
           'WebSearch': 'query', 'Skill': 'skill', 'Workflow': 'name'}.get(name)
    return clip(args.get(key), TARGET_LIMIT) if key else ''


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
        self.title, self.fixed_title = '', False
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
                    self.step(name.rsplit('__', 1)[-1], KINDS.get(name, 'other'), step_target(name, block.get('input')), record)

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

    def result(self, project):
        title = '' if 'JEV-WF' in self.title else self.title   # named after the wrapper, which says nothing about the work
        short, names = task_name(title), {}

        def own(request):
            if request not in names:
                names[request] = '' if self.child else task_name(self.words(project, request))
            return names[request]

        history = []
        for index, (start, end, request) in enumerate(sorted(self.stretches, key=lambda s: s[:2])):
            if request is None and not self.prompted:
                request = self.request   # only `last-prompt` is left of it
            latest = index == len(self.stretches) - 1
            task = (short or own(request or '')) if latest else (own(request or '') or short)
            if history and history[-1]['task'] == task and start - history[-1]['to'] < IDLE_SECONDS:
                history[-1]['to'] = max(history[-1]['to'], end)
            else:
                history.append({'from': start, 'to': end, 'task': task})
        return {'title': title, 'request': clip(self.words(project, self.request)), 'note': self.note, 'since': self.since,
                'steps': list(self.steps), 'task': short or own(self.request), 'history': history[-HISTORY_LIMIT:]}

    def words(self, project, request):
        """The user's own words for a prompt, looking through the JEV wrapper."""
        if not request.startswith('[JEV-WF]'):
            return request
        wrapped = JEV_WRAPPER.match(request)
        try:
            return self.read_request(project, json.loads(f'"{wrapped.group(1)}"')) if wrapped else ''
        except ValueError:
            return ''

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
