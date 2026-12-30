import { newerUserMessage, readTurn } from "./claude-turn.ts";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { linesBackwards } from "./lines-backwards.ts";

const qaOff = /\bqa\b\s*(?:는|를|도)?\s*(?:꺼(?:\s*줘)?|끄기|빼(?:\s*줘)?|제외(?:\s*해\s*줘)?|(?:실행\s*)?하지\s*마|안\s*해|off\b|disabled\b)|\b(?:disable|skip|turn\s+off|no)\s+qa\b/i;
// QA is switched off only by a plain instruction. A question, a request for advice or a
// condition leaves it on.
const qaDoubt = /[?？]\s*$|\b(?:whether|should|if|advi[sc]e|recommend|wonder|think)\b|될까|될지|할까|할지|괜찮|어떨|어때|좋을/i;
const qaOffEnglish = /^(?:(?:please|and|also|just|so|ok(?:ay)?|anyway|then|now)\b\s*)*(?:(?:disable|skip|turn\s+off|no)\s+qa|qa\s+off)(?=\s*(?:$|[.!])|\s+(?:please|for|this|today|here|entirely|and|from|now)\b)/i;
const qaOffKorean = /\bqa\b\s*(?:는|를|도)?\s*(?:꺼(?:\s*줘)?|끄기|빼(?:\s*줘)?|제외(?:\s*해(?:\s*줘)?)?|(?:실행\s*)?하지\s*마(?:라|세요|셈)?|안\s*해|off)(?:\s*(?:주세요|라|요|버려(?:\s*줘)?))?(?=\s*(?:$|[.!~])|고\s)/i;
const qaOn = /\bqa\b\s*(?:는|를|도)?\s*(?:켜|실행해|다시\s*해|on\b)|\b(?:enable|turn\s+on)\s+qa\b/i;
// The read-only shortcut skips the router, so it is taken only on positive evidence: every
// sentence asks a question and none is shaped like a request. Anything else is the router's call,
// which is why no list of action verbs is needed here.
// Asking to be told something is worded as a request but is a question.
const explainRequest = /(?:알려|설명(?:해)?|말해|가르쳐)\s*(?:줘|줄래|줄\s*수\s*있어|주세요|달라)|\b(?:(?:can|could|would|will) you (?:please )?|please )(?=explain\b|tell me\b|describe\b|clarify\b)/gi;
// A false match here only costs a router call.
export const requestForm = /줘|줄래|줄\s*수|주라|주세요|주시|주겠|부탁|해라|하라|하세요|해\s*봐|하자|해\s*(?=[.!,~]|$)|고쳐(?![졌져지진])|(?:바꿔|만들어|지워|넣어)(?![졌져지진])|[할칠]\s*수\s*있(?:어|나|니|을까|겠)|시[켜키]|(?:하는|하면|해\s*보는)\s*(?:게|건|거)?\s*어때|\b(?:can|could|would|will) you\b|\bplease\b|\blet'?s\b|\b(?:need|want) you to\b|\bhow about\b|\bwhy (?:don't|not)\b/i;
// Korean asks at the end of a sentence. A question word elsewhere ("뭐해 계속 작업시켜") shows nothing.
const koreanQuestion = /(?:[?？]|뭐야|뭐지|뭐임|뭔데|뭐냐|뭔가요|어때|어때요|까|까요|나요|가요|냐|냐고|알려|설명)[.~\s]*$|^질문(?:입니다)?[.]?$/;
const englishQuestion = /^(?:what|why|how|which|where|when|who|is|are|am|was|were|do|does|did|has|have|had|can|could|would|will|should|shall|may|might|any)\b.*\?$/i;
// Questions that often come without a question mark. "Explain X and then ..." may ask for more.
const englishAsk = /^(?:explain|describe|clarify|tell me)\b(?!.*\b(?:and|then)\b)|^(?:what|why|how|which|where|who)(?:'s|\s+(?:is|are|do|does|did|can|should|would|to|come)\b)/i;
const filler = /^(?:(?:so|and|also|but|ok(?:ay)?|hey|anyway|question)\b[,:]?\s*)+/i;
// A ban on all changes. A scoped limit ("do not edit anything outside src", "src 아래 파일은
// 건드리지 마") must not make a task read-only, so a ban counts only when nothing narrows it:
// unrecognised wording is treated as scoped.
// "Do not edit any files, except README.md" allows an edit, wherever the exception is punctuated.
const exception = String.raw`(?!\s*[.,;:(—-]?\s*(?:except|excluding|other than|apart from|aside from|besides|unless|save for|but\s+(?:the\s+)?[\w/-]*\.[a-z]\w*)\b)`;
const unnarrowed = String.raw`${exception}(?=\s*(?:$|[.!?,;:)—]|(?:and|but|just|only|yet|please|at all|for now)\b))`;
// Everything, or files or code as a whole. "the test files" and "the file header" are narrower.
const everything = String.raw`(?:anything|any\s+(?:source\s+)?file|(?:(?:any\s+(?:of\s+the\s+)?|the\s+)?(?:source\s+)?(?:files|code(?:base)?)))`;
const target = String.raw`${everything}(?:\s+(?:or|and)\s+${everything})?`;
// The narrowing can also come first: "Except for README.md, ...", "In vendor/, ...", "In the
// tests, ...". "In this task, ..." and "In general, ..." name no part of the code.
const notAPlace = String.raw`(?!(?:this|the|any|each|every)\s+(?:task|turn|session|conversation|chat|meantime|case|step|phase|review|investigation|analysis|pass|run)\b|(?:general|short|particular|summary|principle|practice|any case|the meantime)\b)`;
const noScopeBefore = String.raw`(?<!\b(?:except|other than|apart from|aside from)\b(?:[^.!?\n]|\.(?=\w)){0,60},\s*|\b(?:in|under|inside|outside|within)\s+(?:[\w.-]*/[\w./-]*|${notAPlace}[\w.-]+(?:\s+[\w.-]+){0,3}),\s*)`;
// A list of verbs bans all changes when one of them does on its own: "create, edit, or delete",
// "생성, 수정, 삭제". "Do not delete or create files" still allows editing them.
const changeVerbs = (general: string, other: string) => {
  const verb = String.raw`(?:${general}|${other})`;
  const item = String.raw`${verb}(?:\s*,\s*(?:(?:or|and|nor)\s+)?|\s+(?:or|and|nor)\s+)`;
  return String.raw`(?=(?:${item})*(?:${general})\b)(?:${item})*${verb}`;
};
const verbs = changeVerbs("change|modify|edit|touch|write", "create|delete|remove|rename|add|move|overwrite");
const verbsIng = changeVerbs("changing|modifying|editing", "creating|deleting|removing|renaming|adding|moving|overwriting");
const koreanGeneral = "수정|변경|편집";
const koreanAll = String.raw`(?:${koreanGeneral}|생성|추가|삭제|제거|작성)`;
const koreanSep = String.raw`(?:하거나|하고|이나|나)?\s*(?:[,/·]|또는|및|혹은)?\s*`;
const koreanItem = String.raw`${koreanAll}${koreanSep}`;
const koreanDont = String.raw`(?:(?:${koreanItem})*(?:(?:${koreanGeneral})하지|고치지|바꾸지|건드리지|건들지|손대지)|(?:${koreanItem})*(?:${koreanGeneral})${koreanSep}(?:${koreanItem})*${koreanAll}하지)\s*(?:는\s*)?(?:마|말)`;
// "~면 안 돼" bans only after a verb that changes files or code: "멈추면 안 돼" or "느리면 안 돼" bans nothing. Nor does asking "~면 안 돼?".
const koreanMustNot = String.raw`(?:${koreanItem})*(?:(?:${koreanGeneral}|삭제|제거)하면|고치면|바꾸면|건드리면|건들면|손대면|지우면)\s*안\s*(?:돼요?|됨|된다|됩니다|되(?:고|니까?))(?=\s*(?:$|[.!,~;])|\s+[^?\s])`;
const koreanVerb = String.raw`(?:${koreanDont}|${koreanMustNot})(?![^\n]{0,40}(?<!qa\s*)(?:빼고|빼곤|제외하고|말고는))`;
const noChanges = new RegExp([
  String.raw`${noScopeBefore}\b(?:do not|don't|dont|never)\s+(?:${verbs}\s+(?:(?:to|into|in)\s+)?${target}|make\s+(?:any\s+)?(?:(?:file|code)\s+)?changes(?:\s+to\s+${target})?)\b${unnarrowed}`,
  String.raw`${noScopeBefore}\bwithout\s+(?:${verbsIng}\s+${target}|making\s+(?:any\s+)?changes)\b${unnarrowed}`,
  // "No file changes." as a sentence of its own, not "there are no changes in the diff".
  String.raw`(?:^|[.!?,;:—])\s*no\s+(?:(?:file|code)\s+(?:changes|edits|modifications)|edits|modifications)\b${exception}(?=\s*(?:$|[.!?,;:)—]|(?:please|at all|for now)\b))`,
  String.raw`^\s*read[- ]only\b|\bread[- ]only\s+(?:task|review|investigation|analysis|research|exploration)\b`,
  // Korean puts the scope before the verb: only words meaning "all of it" may precede it in the clause.
  // A comma or "하고" inside a verb list ("생성, 수정", "생성하고 수정") does not start a clause.
  String.raw`(?:^|[.!?;]|(?<!${koreanAll}\s*),|(?<!${koreanAll})하고(?=\s)|(?:보고|해서)(?=\s))\s*(?:(?:절대|일단|지금은|아직|그냥|우선|제발|전혀|일절|하나도|아무\s*것도|(?:아무|어떤)\s*(?:코드|파일)도|(?:소스\s*)?(?:코드|파일)(?:들)?(?:는|은|를|을|도)?)\s*)*${koreanVerb}`,
  String.raw`읽기\s*전용으로`,
].join("|"), "im");
// "Don't merge, only check": one action is ruled out and all that is asked for is a look.
const lookOnly = /(?:머지|병합|푸시|커밋|배포|적용|삭제|제거|추가|생성|업데이트|리팩터링?|리팩토링)하지\s*(?:는\s*)?말고[^.!?,\n]*만\s*(?:확인|알려|분석|설명|검토|보여|조사|파악|봐)(?:해\s*(?:줘|주세요|라|봐)?|\s*(?:줘|주세요))?\s*(?=[.!?,~]|$)/m;
const bansChanges = (text: string) => noChanges.test(text) || lookOnly.test(text);
// Text the writer is quoting (logs, transcripts, an earlier instruction) is not their own instruction.
const quoted = /```[\s\S]*?```|`[^`\n]*`|"[^"\n]*"|“[^”\n]*”|‘[^’\n]*’|(?<![A-Za-z])'[^'\n]*'(?![A-Za-z])|^[ \t]*>.*$/gm;
const unquoted = (text: string) => text.replace(quoted, " ");
const completionQuestion = /(?:고쳐졌|수정됐|해결됐|반영됐|완료됐|끝났|됐|되는지)(?:냐(?:고)?|어(?:요)?|나(?:요)?|는지|습니까|는데\s*어때)|(?:아직|벌써)\s*끝(?:났|났어|났냐)|\b(?:has\b.+\bbeen fixed|is\b.+\b(?:fixed|done|finished)|are (?:we|you) done)\b/i;
const statusRequest = /(?:지금|현재|아까|방금)\s*(?:작업\s*)?(?:진행\s*)?상태|(?:진행\s*상황|진행률|남은\s*작업|상태\s*좀|상태\s*(?:어때|확인|보여|알려|보고))|(?:지금|아직)\s*(?:잘\s*)?(?:돌아가|실행\s*중)|언제\s*까지.{0,25}(?:할\s*거|걸려|끝|완료)|\b(?:status update|progress update|current status|how far along|eta)\b/i;

// "Can you give me a status update on X?" asks to be told something. The whole sentence must be
// that ask: "and then fix them" makes it a request, and "update the status page" never matches.
const politeStatusRequest = /^(?:please\s+)?(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?(?:give|send|share|provide|post)(?:\s+(?:me|us))?(?:\s+with)?\s+(?:(?:a|an|the|some)\s+)?(?:(?:quick|brief|short)\s+)?(?:status|progress)\s+update\b(?:\s+(?:on|about|for|regarding)\b(?:(?!\b(?:and|then|also|but)\b)[^,;:])*)?[.?!]*$/i;

function isQuestion(sentence: string): boolean {
  const text = sentence.replace(explainRequest, match => /[a-z]/i.test(match) ? "" : "알려").replace(filler, "").trim();
  if (politeStatusRequest.test(text)) return true;
  if (requestForm.test(text)) return false;
  const status = completionQuestion.test(text) || statusRequest.test(text);
  if (/\p{Script=Hangul}/u.test(text)) return status || koreanQuestion.test(text);
  return englishQuestion.test(text) || englishAsk.test(text) || (status && text.split(/\s+/).length <= 4);
}

/** Whether the last word on QA is a direct instruction to skip it. */
function qaSwitchedOff(sentences: readonly string[]): boolean {
  let off = false;
  for (const sentence of sentences) {
    const doubtful = qaDoubt.test(sentence);
    for (const clause of sentence.split(/[,;:]/).map(part => part.trim())) {
      if (qaOn.test(clause)) off = false;
      else if (!doubtful && (qaOffEnglish.test(clause) || qaOffKorean.test(clause))) off = true;
    }
  }
  return off;
}

export const MARKER = "[JEV-WF]";
/** True when the mod already routed this prompt (leading marker only). */
export const isRouted = (text: string): boolean => text.trimStart().startsWith(MARKER);

/**
 * Whether what the user typed forbids all changes. Quoted text does not count. A routed prompt never does: the gate
 * routes no request that bans changes, and its own instructions ("do not edit files ...") are not the user's.
 */
export function hardBan(message: string): boolean {
  return !isRouted(message) && bansChanges(unquoted(userText(message)));
}

/**
 * The only prompts that need no classifier: a ban on changes, which makes the turn read-only,
 * and a message that only switches QA off, which restricts nothing.
 */
export function routerShortcut(message: string): "hard-ban" | "qa-toggle" | null {
  const typed = userText(message);
  if (!typed) return null;
  if (hardBan(message)) return "hard-ban";
  return claudeIntent(message, "").disableQa && isToggleOnly(typed) ? "qa-toggle" : null;
}

const isToggleOnly = (typed: string) => typed.replace(qaOff, "").replace(/[.?!\s]+/g, "") === "";

export function isQaCapability(id: string): boolean {
  return /(?:^|[:_-])qa(?:$|[:_-])/i.test(id);
}

// The harness submits other agents' reports and its own notices as if the user had typed them.
// It wraps them in tags like <agent-message>, <teammate-message> or <task-notification>.
const harnessTag = /<(\/?)((?:[a-z]+[-_])+(?:message|notification|reminder))(\s[^>]*)?>/g;
const harnessNotice = /^\[SYSTEM NOTIFICATION - NOT USER INPUT\][\s\S]*/m;
// Any XML-like tag, the harness banner, or a harness tag too broken to close.
const markup = /<\/?[a-z][\w:.-]*(?:\s[^<>]*)?\/?>|<\/?[\w-]*[-_](?:message|notification|reminder)|NOT USER INPUT/i;

/**
 * Removes harness blocks. A cleanly closed block goes by itself. When tags of one name are nested
 * or unbalanced there is no telling where the report ends, so everything from the first opening
 * tag to the last closing one goes, or to the end if any is left open.
 */
function dropHarnessBlocks(text: string): string {
  const all = [...text.matchAll(harnessTag)].map(match => ({
    closing: match[1] === "/", name: match[2], attributes: Boolean(match[3]),
    start: match.index, end: match.index + match[0].length,
  }));
  const closed = new Set(all.filter(tag => tag.closing).map(tag => tag.name));
  // A bare tag in running text that nothing closes is the user mentioning it by name. One that
  // opens the message is how the harness starts it.
  const tags = all.filter(tag => tag.closing || tag.attributes || closed.has(tag.name) ||
    /^\s*$/.test(text.slice(0, tag.start)) ||
    (/(?:^|\n)[ \t]*$/.test(text.slice(0, tag.start)) && /^[ \t]*(?:\r?\n|$)/.test(text.slice(tag.end))));
  let rest = "";
  let kept = 0;
  for (const [index, tag] of tags.entries()) {
    if (tag.closing || tag.start < kept) continue;
    const later = tags.slice(index + 1).filter(other => other.name === tag.name);
    const closes = later.filter(other => other.closing);
    const [next, afterNext] = later;
    const clean = next?.closing && !afterNext?.closing;
    const stillOpen = 1 + later.length - closes.length > closes.length;
    const end = clean ? next.end : stillOpen ? text.length : closes.at(-1)!.end;
    rest += text.slice(kept, tag.start);
    kept = end;
  }
  return rest + text.slice(kept);
}

// Harness messages that carry no closing tag: the whole message is the harness's. Only at the
// very start: a user may quote one of these mid-text.
const harnessWhole = /^\s*(?:\[Subagent hand-back\]|Another Claude session sent a message:)/;

/** Whether the harness, not the user, submitted all of this prompt. */
export function isHarnessPrompt(prompt: string): boolean {
  return !userText(prompt);
}

/** The part of a prompt the user typed. Empty when the harness delivered all of it. */
export function userText(text: string): string {
  if (harnessWhole.test(text)) return "";
  const rest = dropHarnessBlocks(text).replace(harnessNotice, "").trim();
  return harnessWhole.test(rest) ? "" : rest;
}

/**
 * What can be read off the text alone. `readOnly` is a regex guess: the classifier decides a
 * turn's mutability, but under the keyword fallback `readOnly` restricts a plain question. It
 * also gates `djangoReview` and is the baseline in `npm run eval:intent`.
 */
export function claudeIntent(message: string, cwd: string, latestUser = message) {
  const typed = userText(latestUser);
  if (!typed && latestUser.trim()) return { disableQa: false, readOnly: false, djangoReview: false, statusQuery: false };
  const own = unquoted(typed);
  const sentences = own.split(/(?<=[.?!。？！])\s+|\n+/).map(sentence => sentence.trim()).filter(sentence => /\p{L}/u.test(sentence));
  const questions = sentences.filter(isQuestion);
  // Dropping QA on the strength of a report would be silent, and where a report ends cannot be
  // told reliably. So a message with any markup in it never turns QA off.
  const disableQa = !markup.test(latestUser) && qaSwitchedOff(sentences);
  const toggleOnly = isToggleOnly(typed);
  const explicitLookup = /https?:\/\/|웹\s*검색|검색해|찾아봐|최신|\b(?:web search|look up|browse|latest)\b/i.test(typed);
  const onlyAsks = !explicitLookup && sentences.length > 0 && questions.length === sentences.length;
  const statusQuery = onlyAsks && (completionQuestion.test(typed) || statusRequest.test(typed));
  const readOnly = hardBan(latestUser) || toggleOnly || onlyAsks;
  const djangoReview = !readOnly && /리뷰|검토|\breview(?:er)?\b/i.test(message)
    && (/\bdjango\b/i.test(message) || ["manage.py", "backend/manage.py"].some(file => existsSync(join(cwd, file))));
  return { disableQa, readOnly, djangoReview, statusQuery };
}

/**
 * Intent for a subagent call. The delegated task alone says what the worker is for. The user's
 * latest message (when the transcript has one) adds only two things: a ban on changes, and the
 * QA opt-out, which the lead cannot grant by quoting the phrase in a task.
 */
export function claudeForkIntent(task: string, cwd: string, latestUser?: string) {
  const own = claudeIntent(task, cwd);
  const readOnly = own.readOnly || hardBan(latestUser ?? "");
  return {
    disableQa: latestUser !== undefined && claudeIntent(latestUser, cwd).disableQa,
    readOnly,
    djangoReview: !readOnly && own.djangoReview,
    statusQuery: own.statusQuery,
  };
}

// Tool results after the user's message can be large; how far back to look for it at most.
const TRANSCRIPT_SCAN_BYTES = 64 * 1024 * 1024;

export function latestClaudeUserMessage(path: string | undefined, sessionId: string): string | undefined {
  // The prompt hook's turn names the message; only a typed row written after it can supersede it.
  const turn = readTurn(sessionId);
  const newer = turn && path?.endsWith(".jsonl") ? newerUserMessage(path, turn, sessionId) : undefined;
  if (turn && newer !== null) return newer ?? turn.userMessage;
  if (!path?.endsWith(".jsonl")) return;
  try {
    for (const line of linesBackwards(path, TRANSCRIPT_SCAN_BYTES)) {
      // Only a user row can be the answer. Skipping the rest unparsed keeps large replies cheap.
      if (!line.includes('"user"')) continue;
      let row;
      try { row = JSON.parse(line); } catch { continue; }
      if (!row || row.type !== "user" || row.isMeta || row.isCompactSummary || (row.sessionId && row.sessionId !== sessionId)) continue;
      const content = row.message?.content;
      const text = typeof content === "string" ? content : Array.isArray(content) ? content
        .filter(block => block?.type === "text").map(block => block.text).join("\n") : "";
      // Harness-delivered text arrives as user rows but was not typed by the user. The row is
      // returned whole, so that a caller can still see any markup it came with.
      if (userText(text)) return text;
    }
  } catch { return; }
}
