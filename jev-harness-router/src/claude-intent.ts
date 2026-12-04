import { closeSync, existsSync, fstatSync, openSync, readSync } from "node:fs";
import { join } from "node:path";

const qaOff = /\bqa\b\s*(?:는|를|도)?\s*(?:꺼(?:\s*줘)?|끄기|빼(?:\s*줘)?|제외(?:\s*해\s*줘)?|(?:실행\s*)?하지\s*마|안\s*해|off\b|disabled\b)|\b(?:disable|skip|turn\s+off|no)\s+qa\b/i;
const qaOn = /\bqa\b\s*(?:는|를|도)?\s*(?:켜|실행해|다시\s*해|on\b)|\b(?:enable|turn\s+on)\s+qa\b/i;
const work = /(?:수정|변경|구현|작성|설치|리뷰|검토|검증|실행|테스트)\s*(?:해(?![졌])|하라|하세요|부탁)|고쳐(?:\s*(?:줘|주세요|줄|라|봐)|\s*(?=[.!?]|$))|\b(?:fix|implement|edit|modify|run|review|install)\s+(?:the|this|that|these|it|a|an|tests?)\b/i;
const completionQuestion = /(?:고쳐졌|수정됐|해결됐|반영됐|완료됐|끝났|됐|되는지)(?:냐(?:고)?|어(?:요)?|나(?:요)?|는지|습니까|는데\s*어때)|(?:아직|벌써)\s*끝(?:났|났어|났냐)|\b(?:has\b.+\bbeen fixed|is\b.+\b(?:fixed|done|finished)|are (?:we|you) done)\b/i;
const statusRequest = /(?:지금|현재|아까|방금)\s*(?:작업\s*)?(?:진행\s*)?상태|(?:진행\s*상황|진행률|남은\s*작업|상태\s*좀|상태\s*(?:어때|확인|보여|알려|보고))|(?:지금|아직)\s*(?:잘\s*)?(?:돌아가|실행\s*중)|언제\s*까지.{0,25}(?:할\s*거|걸려|끝|완료)|\b(?:status update|progress update|current status|how far along|eta)\b/i;

export function isQaCapability(id: string): boolean {
  return /(?:^|[:_-])qa(?:$|[:_-])/i.test(id);
}

export function claudeIntent(message: string, cwd: string, latestUser = message) {
  const off = [...latestUser.matchAll(new RegExp(qaOff, "gi"))].at(-1)?.index ?? -1;
  const on = [...latestUser.matchAll(new RegExp(qaOn, "gi"))].at(-1)?.index ?? -1;
  const disableQa = off >= 0 && off > on;
  const toggleOnly = latestUser.replace(qaOff, "").replace(/[.?!\s]+/g, "") === "";
  const explicitLookup = /https?:\/\/|웹\s*검색|검색해|찾아봐|최신|\b(?:web search|look up|browse|latest)\b/i.test(latestUser);
  const question = /질문|설명해\s*줘|알려\s*줘|뭐야|무엇|어떻게|왜|\?\s*$|\b(?:explain|what|why|how|which|where)\b/i.test(latestUser);
  const statusQuery = !explicitLookup && !work.test(latestUser) && (completionQuestion.test(latestUser) || statusRequest.test(latestUser));
  const readOnly = toggleOnly || statusQuery || (!explicitLookup && !work.test(latestUser) && question);
  const djangoReview = !readOnly && /리뷰|검토|\breview(?:er)?\b/i.test(message)
    && (/\bdjango\b/i.test(message) || ["manage.py", "backend/manage.py"].some(file => existsSync(join(cwd, file))));
  return { disableQa, readOnly, djangoReview, statusQuery };
}

export function latestClaudeUserMessage(path: string | undefined, sessionId: string): string | undefined {
  if (!path?.endsWith(".jsonl")) return;
  try {
    const fd = openSync(path, "r");
    let lines: string[];
    try {
      const size = fstatSync(fd).size;
      const buffer = Buffer.alloc(Math.min(size, 256 * 1024));
      const start = size - buffer.length;
      const count = readSync(fd, buffer, 0, buffer.length, start);
      lines = buffer.toString("utf8", 0, count).split("\n");
      if (start) lines.shift();
    } finally { closeSync(fd); }
    for (const line of lines.reverse()) {
      let row;
      try { row = JSON.parse(line); } catch { continue; }
      if (!row || row.type !== "user" || row.isMeta || (row.sessionId && row.sessionId !== sessionId)) continue;
      const content = row.message?.content;
      const text = typeof content === "string" ? content : Array.isArray(content) ? content
        .filter(block => block?.type === "text").map(block => block.text).join("\n") : "";
      const prompt = text.replace(/<system-reminder>[\s\S]*?<\/system-reminder>/g, "").trim();
      if (prompt) return prompt;
    }
  } catch { return; }
}
