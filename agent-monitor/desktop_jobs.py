import base64
import binascii
import os
import re
import time
import uuid
from pathlib import Path

from planning_queue import RUNNER_LABELS, database, save_plan

ROOT = Path(__file__).resolve().parent
ATTACHMENT_LIMIT = 8 * 1024 * 1024


def project_map(values):
    projects = {'jev-claude': str(ROOT.parent)}
    for value in values:
        alias, separator, raw = value.partition('=')
        path = Path(raw).expanduser().resolve() if raw else None
        if not separator or not re.fullmatch(r'[a-zA-Z0-9_-]+', alias) or not path or not path.is_dir():
            raise ValueError('--project requires ALIAS=/existing/project/directory')
        if any(name != alias and directory == str(path) for name, directory in projects.items()):
            raise ValueError('Each directory can be registered as one project.')
        projects[alias] = str(path)
    return projects


def table(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS desktop_jobs (
        id TEXT PRIMARY KEY, project TEXT NOT NULL, title TEXT NOT NULL, prompt TEXT NOT NULL,
        status TEXT NOT NULL, updated REAL NOT NULL, detail TEXT, plan_id TEXT
    )''')
    connection.execute('''CREATE TABLE IF NOT EXISTS desktop_sessions (
        id TEXT PRIMARY KEY, project TEXT NOT NULL, title TEXT NOT NULL, chat TEXT NOT NULL UNIQUE,
        created REAL NOT NULL
    )''')
    connection.execute('''CREATE TABLE IF NOT EXISTS desktop_project_sessions (
        project TEXT PRIMARY KEY, session_id TEXT NOT NULL UNIQUE REFERENCES desktop_sessions(id)
    )''')
    connection.execute('''CREATE TABLE IF NOT EXISTS desktop_turns (
        job_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, reply TEXT
    )''')
    connection.execute('''CREATE TABLE IF NOT EXISTS desktop_manual_delivery (
        slot INTEGER PRIMARY KEY CHECK (slot = 1), job_id TEXT NOT NULL, expires REAL NOT NULL
    )''')
    # Marks automatic messages: kind 'revise' = Opus feedback job for plan_id (its reply becomes a revision),
    # kind 'capped' = revision limit note already written. One row per (plan, kind) keeps everything idempotent.
    connection.execute('''CREATE TABLE IF NOT EXISTS desktop_feedback (
        plan_id TEXT NOT NULL, kind TEXT NOT NULL, job_id TEXT, created REAL NOT NULL,
        PRIMARY KEY (plan_id, kind)
    )''')
    connection.execute('''CREATE TABLE IF NOT EXISTS desktop_attachments (
        job_id TEXT NOT NULL, name TEXT NOT NULL, content BLOB NOT NULL,
        PRIMARY KEY (job_id, name)
    )''')


def decode_attachments(files):
    if not isinstance(files, list) or len(files) > 5:
        raise ValueError('파일은 최대 5개까지 첨부할 수 있습니다.')
    total = 0
    names = set()
    attachments = []
    for item in files:
        if not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in ('name', 'content')):
            raise ValueError('첨부 파일 형식이 올바르지 않습니다.')
        name = item['name']
        if (not 1 <= len(name) <= 180 or name.strip(' .') != name
                or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
                or re.fullmatch(r'CON|PRN|AUX|NUL|(?:COM|LPT)[1-9¹²³]|CONIN\$|CONOUT\$', name.split('.')[0].strip(), re.I)
                or name.casefold() in names):
            raise ValueError('Windows에서 사용할 수 있는 서로 다른 파일 이름을 선택하세요.')
        try:
            content = base64.b64decode(item['content'], validate=True)
        except (ValueError, binascii.Error) as error:
            raise ValueError('첨부 파일을 읽을 수 없습니다.') from error
        total += len(content)
        if not len(content) or total > ATTACHMENT_LIMIT:
            raise ValueError('빈 파일을 제외하고, 첨부 파일 합계를 8MB 이하로 맞추세요.')
        names.add(name.casefold())
        attachments.append((name, content))
    return attachments


def insert_session(connection, project, title):
    session = str(uuid.uuid4())
    chat = f"JEV-{session.replace('-', '')[:12]}"
    connection.execute('INSERT INTO desktop_sessions VALUES (?, ?, ?, ?, ?)',
                       (session, project, title, chat, time.time()))
    return session


def ensure_project_session(connection, project, title):
    row = connection.execute('SELECT session_id FROM desktop_project_sessions WHERE project = ?', (project,)).fetchone()
    if row:
        return row['session_id']
    existing = connection.execute('''SELECT s.id FROM desktop_sessions s
        LEFT JOIN desktop_turns t ON t.session_id = s.id
        LEFT JOIN desktop_jobs j ON j.id = t.job_id
        WHERE s.project = ? GROUP BY s.id
        ORDER BY MAX(CASE WHEN j.status IN ('sent', 'registered') THEN j.updated END) DESC,
                 MAX(j.updated) DESC, s.created DESC, s.id LIMIT 1''', (project,)).fetchone()
    session = existing['id'] if existing else insert_session(connection, project, title)
    connection.execute('INSERT INTO desktop_project_sessions VALUES (?, ?)', (project, session))
    return session


def session_title(title):
    title = title.strip()
    if not 1 <= len(title) <= 140:
        raise ValueError('대화 제목은 1~140자로 입력하세요.')
    return title


def new_chat(project, title):
    """Give the project a new primary conversation; the current one stays readable as an archived one."""
    title = session_title(title)
    with database() as connection:
        table(connection)
        connection.execute('BEGIN IMMEDIATE')
        current = ensure_project_session(connection, project, title)
        states = {row['status'] for row in connection.execute('''SELECT j.status FROM desktop_jobs j
            JOIN desktop_turns t ON t.job_id = j.id WHERE t.session_id = ?''', (current,))}
        if not states:
            return current
        if 'sending' in states:
            raise ValueError('메시지를 보내는 중입니다. 전송이 끝난 뒤 새 채팅을 만드세요.')
        connection.execute('''UPDATE desktop_jobs SET status = 'failed', updated = ?, detail = ?
            WHERE status = 'waiting' AND id IN (SELECT job_id FROM desktop_turns WHERE session_id = ?)''',
            (time.time(), '새 채팅을 만들어 보내지 않았습니다.', current))
        session = insert_session(connection, project, title)
        connection.execute('UPDATE desktop_project_sessions SET session_id = ? WHERE project = ?', (session, project))
        return session


def create_session(project, title):
    title = session_title(title)
    with database() as connection:
        table(connection)
        connection.execute('BEGIN IMMEDIATE')
        return ensure_project_session(connection, project, title)


def project_sessions(projects):
    with database() as connection:
        table(connection)
        bindings = {row['project'] for row in connection.execute('SELECT project FROM desktop_project_sessions')}
        if not set(projects).issubset(bindings):
            connection.execute('BEGIN IMMEDIATE')
            for project in projects:
                ensure_project_session(connection, project, project)
        return [dict(row) for row in connection.execute('''SELECT s.*,
            (b.session_id = s.id) AS is_primary FROM desktop_sessions s
            JOIN desktop_project_sessions b ON b.project = s.project
            ORDER BY s.created DESC''') if row['project'] in projects]


def note_bridge(chat, issue, updated):
    with database() as connection:
        connection.execute('''CREATE TABLE IF NOT EXISTS desktop_bridge_status (
            id INTEGER PRIMARY KEY CHECK (id = 1), chat TEXT NOT NULL, issue TEXT NOT NULL, updated REAL NOT NULL
        )''')
        connection.execute('''INSERT INTO desktop_bridge_status VALUES (1, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET chat = excluded.chat, issue = excluded.issue, updated = excluded.updated''',
            (chat, issue, updated))


def create_job(session, prompt, projects, files=None):
    prompt = prompt.strip()
    attachments = decode_attachments([] if files is None else files)
    if len(prompt) > 12000 or not (prompt or attachments):
        raise ValueError('메시지나 파일을 추가하세요. 메시지는 12000자까지 입력할 수 있습니다.')
    job = str(uuid.uuid4())
    with database() as connection:
        table(connection)
        row = connection.execute('''SELECT s.project, s.title FROM desktop_sessions s
            JOIN desktop_project_sessions b ON b.session_id = s.id WHERE s.id = ?''', (session,)).fetchone()
        if not row or row['project'] not in projects:
            raise ValueError('사용 중인 프로젝트의 대화를 선택하세요.')
        connection.execute('INSERT INTO desktop_jobs VALUES (?, ?, ?, ?, ?, ?, NULL, NULL)',
                           (job, row['project'], row['title'], prompt, 'waiting', time.time()))
        connection.execute('INSERT INTO desktop_turns (job_id, session_id) VALUES (?, ?)', (job, session))
        connection.executemany('INSERT INTO desktop_attachments VALUES (?, ?, ?)',
                               ((job, name, content) for name, content in attachments))
    return job


def jobs():
    with database() as connection:
        table(connection)
        connection.execute('''UPDATE desktop_jobs SET status = 'uncertain', updated = ?, detail = ?
            WHERE status = 'sending' AND updated < ?''',
            (time.time(), '브리지 응답이 끊겼습니다. 앱에서 전송 여부를 확인하세요.', time.time() - 60))
        files = {}
        for file in connection.execute('SELECT job_id, name FROM desktop_attachments ORDER BY rowid'):
            files.setdefault(file['job_id'], []).append(file['name'])
        return [dict(row, attachments=files.get(row['id'], [])) for row in connection.execute('''SELECT j.id, j.project, j.status, j.updated,
            j.detail, j.plan_id, j.prompt, t.session_id, t.reply,
            r.runner AS result_runner, r.status AS result_status, r.plan_id AS source_plan, r.message AS result_message
            FROM desktop_jobs j JOIN desktop_turns t ON t.job_id = j.id
            LEFT JOIN plan_run_results r ON r.id = j.id ORDER BY j.rowid''')]


def share_plan_results(projects):
    with database() as connection:
        table(connection)
        connection.execute('BEGIN IMMEDIATE')
        unshared = connection.execute('''SELECT DISTINCT r.*, p.project, p.title, p.cwd, binding.session_id
            FROM plan_run_results r JOIN plans p ON p.id = r.plan_id
            JOIN desktop_jobs origin ON origin.plan_id = p.id AND origin.project = p.project
            JOIN desktop_turns turn ON turn.job_id = origin.id
            JOIN desktop_project_sessions binding ON binding.session_id = turn.session_id AND binding.project = p.project
            LEFT JOIN desktop_jobs forwarded ON forwarded.id = r.id
            WHERE forwarded.id IS NULL ORDER BY r.updated, r.id''').fetchall()
        for result in unshared:
            if projects.get(result['project']) != result['cwd']:
                continue
            label = RUNNER_LABELS[result['runner']]
            status = {
                'session_ended': '작업 완료', 'verification_ended': '검증 완료',
                'failed': '실행 실패', 'stopped': '실행 중단',
                'verification_failed': '검증 실패', 'verification_no_verdict': '검증 판정 없음',
            }[result['status']]
            body = result['message'] or '실행기에서 공유할 최종 답변이 반환되지 않았습니다.'
            prompt = f"[{label} 결과 · {status}]\n{result['title']}\n\n{body}"
            connection.execute('''INSERT INTO desktop_jobs VALUES (?, ?, ?, ?, 'waiting', ?, NULL, NULL)''',
                               (result['id'], result['project'], result['title'], prompt, result['updated']))
            connection.execute('INSERT INTO desktop_turns (job_id, session_id) VALUES (?, ?)',
                               (result['id'], result['session_id']))


def delivery_files(job):
    with database() as connection:
        table(connection)
        return [dict(row) for row in connection.execute('''SELECT a.name, a.content AS bytes FROM desktop_attachments a
            JOIN desktop_jobs j ON j.id = a.job_id WHERE a.job_id = ? AND j.status = 'sending' ORDER BY a.rowid''', (job,))]


def claim_job(chats, unseen=()):
    """The oldest message for one of chats, or the first message of an unseen chat: one that nothing was ever sent
    to and that the app does not show, which the bridge has to create (new_chat)."""
    targets = tuple(dict.fromkeys(chat for chat in chats if re.fullmatch(r'JEV-[a-f0-9]{12}', chat)))
    unseen = tuple(chat for chat in unseen if chat not in targets)
    if not targets and not unseen:
        return None
    with database() as connection:
        table(connection)
        connection.execute('BEGIN IMMEDIATE')
        slots, new_slots = (','.join('?' for _ in group) for group in (targets, unseen))
        row = connection.execute(f'''SELECT j.id, j.prompt, s.chat, s.id AS session_id,
            EXISTS (SELECT 1 FROM desktop_attachments a WHERE a.job_id = j.id) AS has_attachments
            FROM desktop_jobs j JOIN desktop_turns t ON t.job_id = j.id
            JOIN desktop_sessions s ON s.id = t.session_id
            JOIN desktop_project_sessions b ON b.session_id = s.id
            WHERE j.status = 'waiting' AND (s.chat IN ({slots}) OR (s.chat IN ({new_slots})
              AND NOT EXISTS (SELECT 1 FROM desktop_turns other JOIN desktop_jobs prior ON prior.id = other.job_id
                              WHERE other.session_id = s.id AND prior.status IN ('sent', 'registered'))))
              AND NOT EXISTS (SELECT 1 FROM desktop_turns other JOIN desktop_jobs prior ON prior.id = other.job_id
                              WHERE other.session_id = s.id AND prior.status IN ('sending', 'uncertain'))
            ORDER BY j.rowid LIMIT 1''', targets + unseen).fetchone()
        if not row:
            return None
        connection.execute("UPDATE desktop_jobs SET status = 'sending', updated = ? WHERE id = ?", (time.time(), row['id']))
        return dict(row) if row['chat'] in targets else {**dict(row), 'new_chat': True}


def authorize_manual_delivery(job, visible_chats):
    with database() as connection:
        table(connection)
        connection.execute('BEGIN IMMEDIATE')
        row = connection.execute('''SELECT s.chat FROM desktop_jobs j JOIN desktop_turns t ON t.job_id = j.id
            JOIN desktop_sessions s ON s.id = t.session_id JOIN desktop_project_sessions b ON b.session_id = s.id
            WHERE j.id = ? AND j.status IN ('waiting', 'failed')''',
            (job,)).fetchone()
        if not row or row['chat'] not in visible_chats:
            raise ValueError('ChatGPT에서 이름이 보이는 대화의 대기 또는 실패 메시지만 전송할 수 있습니다.')
        connection.execute("""UPDATE desktop_jobs SET status = 'waiting', updated = ?, detail = NULL
            WHERE id = ? AND status = 'failed'""", (time.time(), job))
        connection.execute('''INSERT INTO desktop_manual_delivery VALUES (1, ?, ?)
            ON CONFLICT(slot) DO UPDATE SET job_id = excluded.job_id, expires = excluded.expires''',
            (job, time.time() + 35))


def claim_manual_delivery(visible_chats):
    if not visible_chats:
        return None
    with database() as connection:
        table(connection)
        connection.execute('BEGIN IMMEDIATE')
        row = connection.execute('''SELECT j.id, j.prompt, s.chat, s.id AS session_id,
            EXISTS (SELECT 1 FROM desktop_attachments a WHERE a.job_id = j.id) AS has_attachments
            FROM desktop_manual_delivery permission JOIN desktop_jobs j ON j.id = permission.job_id
            JOIN desktop_turns t ON t.job_id = j.id JOIN desktop_sessions s ON s.id = t.session_id
            JOIN desktop_project_sessions b ON b.session_id = s.id
            WHERE permission.slot = 1 AND permission.expires > ? AND j.status = 'waiting'
            AND NOT EXISTS (SELECT 1 FROM desktop_turns other JOIN desktop_jobs prior ON prior.id = other.job_id
                WHERE other.session_id = s.id AND prior.status IN ('sending', 'uncertain'))''', (time.time(),)).fetchone()
        if not row or row['chat'] not in visible_chats:
            return None
        connection.execute('DELETE FROM desktop_manual_delivery WHERE slot = 1')
        connection.execute("UPDATE desktop_jobs SET status = 'sending', updated = ? WHERE id = ?", (time.time(), row['id']))
        return {**dict(row), 'use_current_chat': True}


def finish_delivery(job, outcome, detail):
    if outcome not in ('sent', 'failed', 'uncertain', 'waiting'):
        raise ValueError('Invalid delivery outcome.')
    with database() as connection:
        table(connection)
        # The bridge may later find the message it was unsure about in the chat: only 'sent' settles 'uncertain'.
        result = connection.execute('''UPDATE desktop_jobs SET status = ?, detail = ?, updated = ?
            WHERE id = ? AND (status = 'sending' OR (status = 'uncertain' AND ? = 'sent'))''',
            (outcome, detail[:180], time.time(), job, outcome))
        if result.rowcount != 1:
            raise ValueError('처리 중인 전송이 없습니다.')


def retry_delivery(job, projects):
    with database() as connection:
        table(connection)
        connection.execute('BEGIN IMMEDIATE')
        row = connection.execute('''SELECT j.project FROM desktop_jobs j
            JOIN desktop_turns t ON t.job_id = j.id
            JOIN desktop_project_sessions b ON b.session_id = t.session_id
            WHERE j.id = ? AND j.status = 'failed' ''', (job,)).fetchone()
        if not row or row['project'] not in projects:
            raise ValueError('실패한 메시지만 다시 전송할 수 있습니다.')
        connection.execute("UPDATE desktop_jobs SET status = 'waiting', updated = ?, detail = NULL WHERE id = ?",
                           (time.time(), job))


def confirm_delivery(job):
    with database() as connection:
        table(connection)
        result = connection.execute('''UPDATE desktop_jobs SET status = 'sent', updated = ?, detail = ?
            WHERE id = ? AND status = 'uncertain' ''', (time.time(), '사용자가 앱에서 실제 전송을 확인했습니다.', job))
        if result.rowcount != 1:
            raise ValueError('확인이 필요한 전송이 없습니다.')


def mark_copied(job, projects):
    """The user copied the message to paste it into ChatGPT themselves; the bridge must not send it again."""
    with database() as connection:
        table(connection)
        connection.execute('BEGIN IMMEDIATE')
        row = connection.execute('''SELECT j.project FROM desktop_jobs j
            JOIN desktop_turns t ON t.job_id = j.id
            JOIN desktop_project_sessions b ON b.session_id = t.session_id
            WHERE j.id = ? AND j.status IN ('waiting', 'failed')''', (job,)).fetchone()
        if not row or row['project'] not in projects:
            raise ValueError('아직 보내지 않은 메시지만 복사해 보낼 수 있습니다.')
        connection.execute("UPDATE desktop_jobs SET status = 'sent', updated = ?, detail = ? WHERE id = ?",
                           (time.time(), '사용자가 메시지를 복사해 ChatGPT에 직접 보냅니다.', job))


def save_reply(job, reply, idempotent=False):
    reply = reply.strip()
    if not 1 <= len(reply) <= 40000:
        raise ValueError('답변은 1~40000자로 입력하세요.')
    with database() as connection:
        table(connection)
        connection.execute('BEGIN IMMEDIATE')
        result = connection.execute('''UPDATE desktop_turns SET reply = ? WHERE job_id = ?
            AND reply IS NULL AND EXISTS(SELECT 1 FROM desktop_jobs WHERE id = ? AND status IN ('sent', 'registered'))''',
            (reply, job, job))
        if result.rowcount != 1 and not (idempotent and connection.execute(
            'SELECT 1 FROM desktop_turns WHERE job_id = ? AND reply IS NOT NULL', (job,)
        ).fetchone()):
            raise ValueError('답변을 등록할 수 없는 메시지입니다.')
        register_revision(connection, job, reply)


MAX_REVISION_ROUNDS = 3
FEEDBACK_REVIEW_LIMIT = 8000


def autorevise_enabled():
    return os.environ.get('JEV_AUTOREVISE', '1') != '0'


def revision_depth(connection, plan_id):
    """Number of earlier plans this plan revises (0 for an original plan)."""
    depth = 0
    while depth <= 50:
        row = connection.execute('SELECT revises FROM plans WHERE id = ?', (plan_id,)).fetchone()
        if not row or not row['revises']:
            break
        plan_id = row['revises']
        depth += 1
    return depth


def feedback_prompt(plan, depth):
    review = (plan['review'] or '').strip()
    if len(review) > FEEDBACK_REVIEW_LIMIT:
        review = review[:FEEDBACK_REVIEW_LIMIT].rstrip() + '\n[검토문이 길어 일부만 전달합니다.]'
    return (f"[Opus 검토 결과 · 수정 필요 ({depth + 1}/{MAX_REVISION_ROUNDS}회차)]\n{plan['title']}\n\n"
            f"{review}\n\n"
            '위 검토를 반영해 명세를 수정해 주세요. 설명이나 인사말 없이 수정된 명세 전체만 답변하세요. '
            '(이 답변은 자동으로 다시 검토 대기열에 등록됩니다.)')


def queue_revision_feedback(projects):
    """For desktop-path plans that Opus sent back (needs-revision), queue ONE feedback message into the plan's own
    project chat. Idempotent across restarts. Stops after MAX_REVISION_ROUNDS and leaves a note for the human.
    Returns the list of (plan_id, job_id or None) acted on."""
    if not autorevise_enabled():
        return []
    acted = []
    with database() as connection:
        table(connection)
        connection.execute('BEGIN IMMEDIATE')
        candidates = connection.execute('''SELECT p.*, turn.session_id FROM plans p
            JOIN desktop_jobs origin ON origin.plan_id = p.id AND origin.project = p.project
            JOIN desktop_turns turn ON turn.job_id = origin.id
            JOIN desktop_project_sessions binding ON binding.session_id = turn.session_id AND binding.project = p.project
            WHERE p.status = 'needs-revision' AND p.verdict = 'REVISE'
              AND NOT EXISTS (SELECT 1 FROM desktop_feedback f WHERE f.plan_id = p.id)
              AND NOT EXISTS (SELECT 1 FROM plans child WHERE child.revises = p.id)
            GROUP BY p.id ORDER BY p.created''').fetchall()
        for plan in candidates:
            if projects.get(plan['project']) != plan['cwd']:
                continue
            depth = revision_depth(connection, plan['id'])
            now = time.time()
            if depth >= MAX_REVISION_ROUNDS:
                note = (f"\n\n[자동 수정 한도 도달] 자동 수정 {MAX_REVISION_ROUNDS}회를 모두 사용했습니다. "
                        '사람이 검토 내용을 확인해 명세를 직접 고쳐 다시 등록하세요.')
                connection.execute('INSERT INTO desktop_feedback VALUES (?, ?, NULL, ?)', (plan['id'], 'capped', now))
                connection.execute('UPDATE plans SET review = ?, updated = ? WHERE id = ?',
                                   ((plan['review'] or '') + note, now, plan['id']))
                acted.append((plan['id'], None))
                continue
            job = str(uuid.uuid4())
            connection.execute('INSERT INTO desktop_feedback VALUES (?, ?, ?, ?)', (plan['id'], 'revise', job, now))
            connection.execute('INSERT INTO desktop_jobs VALUES (?, ?, ?, ?, ?, ?, NULL, NULL)',
                               (job, plan['project'], plan['title'], feedback_prompt(plan, depth), 'waiting', now))
            connection.execute('INSERT INTO desktop_turns (job_id, session_id) VALUES (?, ?)', (job, plan['session_id']))
            acted.append((plan['id'], job))
    return acted


FENCE = re.compile(r'^\s{0,3}(`{3,}|~{3,})([^`\n]*)$')
SPEC_MARKER = re.compile(r'^\s{0,3}(?:#{1,6}\s*)?(?:\*\*|__)?\s*(?:revised|updated|final|new|corrected|수정된|최종|개정)?\s*'
                         r'(?:spec(?:ification)?|plan|명세(?:서)?|기획(?:서)?)(?:\s+(?:below|follows))?\s*[:：]?\s*(?:\*\*|__)?\s*[:：]?\s*$', re.I)
PREAMBLE_LIMIT = 600


def top_level_blocks(lines):
    """Number of CommonMark fenced blocks at top level (a closing fence needs the same character, >= length, no info)."""
    count, opener = 0, None
    for line in lines:
        match = FENCE.match(line)
        if not match:
            continue
        mark, info = match.groups()
        if opener is None:
            opener, count = mark, count + 1
        elif mark[0] == opener[0] and len(mark) >= len(opener) and not info.strip():
            opener = None
    return count


def unwrap_fence(text):
    """If the text is essentially one fenced block (a short preamble/postscript is allowed), return the inside; else unchanged."""
    lines = text.split('\n')
    fences = [index for index, line in enumerate(lines) if FENCE.match(line)]
    if len(fences) < 2:
        return text
    first, last = fences[0], fences[-1]
    opener, closer = FENCE.match(lines[first]).group(1), FENCE.match(lines[last])
    before, after = '\n'.join(lines[:first]).strip(), '\n'.join(lines[last + 1:]).strip()
    inner = '\n'.join(lines[first + 1:last]).strip()
    if not inner or closer.group(2).strip() or closer.group(1)[0] != opener[0] or len(closer.group(1)) < len(opener):
        return text
    if len(before) > PREAMBLE_LIMIT or len(after) > PREAMBLE_LIMIT or 2 * len(inner) < len(before) + len(after):
        return text   # the fence is only part of a longer document (e.g. a code sample inside a spec)
    if top_level_blocks(lines) != 1 and (len(before) > 200 or len(after) > 200):
        return text
    return inner


def extract_spec(reply):
    """ChatGPT's reply -> specification: the inside of a wrapping code fence (short preamble allowed), or the part after a
    clear 'spec' label line ('Revised specification:', '**수정된 명세**'); otherwise the reply verbatim. Never empty."""
    text = (reply or '').strip()
    lines = text.split('\n')
    opener = None   # lines inside a code fence are content, never a label
    for index, line in enumerate(lines[:40]):
        fence = FENCE.match(line)
        if fence:
            mark, info = fence.groups()
            if opener is None:
                opener = mark
            elif mark[0] == opener[0] and len(mark) >= len(opener) and not info.strip():
                opener = None
            continue
        label = line.strip()
        if opener or len(label) > 60 or not SPEC_MARKER.match(line):
            continue
        before = '\n'.join(lines[:index]).strip()
        if len(before) > PREAMBLE_LIMIT:
            break
        labelled = label.rstrip('*_').endswith((':', '：')) or label.startswith(('**', '__')) or (label.startswith('#') and before)
        rest = '\n'.join(lines[index + 1:]).strip()
        if labelled and len(rest) >= 20:
            return unwrap_fence(rest)
    return unwrap_fence(text) or text


def register_revision(connection, job, reply):
    """If job is an automatic Opus feedback message, turn ChatGPT's reply into a review-pending revision plan (once)."""
    if not autorevise_enabled():
        return None
    row = connection.execute('''SELECT f.plan_id AS old, j.plan_id AS new FROM desktop_feedback f
        JOIN desktop_jobs j ON j.id = f.job_id WHERE f.job_id = ? AND f.kind = 'revise' ''', (job,)).fetchone()
    if not row or row['new']:
        return None
    old = connection.execute('SELECT project, cwd, title, review FROM plans WHERE id = ?', (row['old'],)).fetchone()
    if not old:
        return None
    now = time.time()
    # Superseded: someone (a human, MCP resubmission, an earlier delivery of this reply) already revised that plan.
    child = connection.execute("SELECT id FROM plans WHERE revises = ? AND status != 'failed' ORDER BY created LIMIT 1", (row['old'],)).fetchone()
    if child:
        connection.execute("UPDATE desktop_jobs SET status = 'registered', plan_id = ?, updated = ?, detail = ? WHERE id = ?",
                           (child['id'], now, '이미 수정본이 등록되어 새 기획을 만들지 않았습니다.', job))
        return child['id']
    try:
        plan = save_plan(old['project'], old['cwd'], old['title'], extract_spec(reply), connection=connection,
                         status='review-pending', revises=row['old'])
    except ValueError as error:   # e.g. over-long reply: keep the reply, tell the human, never lose the transaction
        connection.execute('UPDATE plans SET review = ?, updated = ? WHERE id = ?',
                           ((old['review'] or '') + f"\n\n[자동 수정 답변을 등록하지 못했습니다: {error}]", now, row['old']))
        connection.execute('UPDATE desktop_jobs SET detail = ?, updated = ? WHERE id = ?', ('답변을 기획으로 등록하지 못했습니다.', now, job))
        return None
    connection.execute("UPDATE desktop_jobs SET status = 'registered', plan_id = ?, updated = ? WHERE id = ?",
                       (plan['id'], now, job))
    return plan['id']


def register_spec(job, specification, projects):
    with database() as connection:
        table(connection)
        connection.execute('BEGIN IMMEDIATE')
        row = connection.execute('''SELECT j.project, j.title, j.status, j.plan_id, t.reply, r.id AS result_id
            FROM desktop_jobs j JOIN desktop_turns t ON t.job_id = j.id
            JOIN desktop_project_sessions binding ON binding.session_id = t.session_id
            LEFT JOIN plan_run_results r ON r.id = j.id WHERE j.id = ?''', (job,)).fetchone()
        if not row or row['status'] not in ('sent', 'registered'):
            raise ValueError('전송된 기획 요청을 선택하세요.')
        if row['plan_id']:
            return row['plan_id']
        if row['project'] not in projects:
            raise ValueError('등록된 프로젝트를 확인하세요.')
        if row['result_id'] and not row['reply']:
            raise ValueError('이 실행 결과에 대한 ChatGPT 답변을 받은 뒤 기획에 등록하세요.')
        plan = save_plan(row['project'], projects[row['project']], row['title'], specification,
                         connection=connection, status='review-pending')
        connection.execute('''UPDATE desktop_jobs SET status = 'registered', plan_id = ?, updated = ?
            WHERE id = ? AND status = 'sent' ''', (plan['id'], time.time(), job))
        return plan['id']


def plan_path(inbox, job, suffix='.md'):
    try:
        if str(uuid.UUID(job)) != job:
            return None
    except ValueError:
        return None
    return inbox / f'{job}{suffix}'


def collect_specs(inbox, recent_jobs, projects):
    for job in recent_jobs:
        if job['status'] not in ('sent', 'registered'):
            continue
        for suffix in ('.reply.md', '.md'):
            if (suffix == '.reply.md' and job['reply']) or (suffix == '.md' and job['plan_id']):
                continue
            path = plan_path(inbox, job['id'], suffix)
            if path is None or path.is_symlink() or not path.is_file():
                continue
            try:
                info = path.stat()
                if not 0 < info.st_size <= 160000 or time.time() - info.st_mtime < 2:
                    continue
                content = path.read_text(encoding='utf-8-sig')
                if suffix == '.reply.md':
                    save_reply(job['id'], content)
                else:
                    register_spec(job['id'], content, projects)
            except (OSError, ValueError):
                continue
