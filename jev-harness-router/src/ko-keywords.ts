import { KO_KEYWORDS } from "./ko-keywords-data.ts";

type Keyword = { phrase: RegExp | string; tokens: string[]; weight: number };
/** Applied when every word of a phrase is present but not adjacent, as in "코드 좀 봐줘". */
const SCATTERED = 0.7;
const HANGUL = /\p{Script=Hangul}/u;

const squash = (value: string) => value.replace(/\s+/g, "");
let index: Map<string, Keyword[]> | undefined;

function load(): Map<string, Keyword[]> {
  const count = Object.keys(KO_KEYWORDS).length;
  const uses = new Map<string, number>();
  for (const list of Object.values(KO_KEYWORDS)) for (const word of new Set(list.map(squash))) uses.set(word, (uses.get(word) ?? 0) + 1);
  return new Map(Object.entries(KO_KEYWORDS).map(([id, list]) => [id, list.flatMap((raw): Keyword[] => {
    const joined = squash(raw);
    // One character matches inside unrelated words ("번" in "한번").
    if (joined.length < 2) return [];
    // Hangul takes particles, so it matches as a substring and ignores spacing. Latin needs word edges.
    const phrase = HANGUL.test(raw) ? joined
      : new RegExp(`(?<![a-z0-9])${raw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![a-z0-9])`);
    const parts = raw.split(/\s+/);
    const tokens = HANGUL.test(raw) && parts.length > 1 && parts.every(part => part.length > 1) ? parts : [];
    return [{ phrase, tokens, weight: Math.log(1 + count / uses.get(joined)!) }];
  })]));
}

/** IDF-weighted Korean keyword matches per capability id. Empty for messages without Hangul. */
export function koScores(message: string): Map<string, number> {
  const scores = new Map<string, number>();
  if (!HANGUL.test(message)) return scores;
  const raw = message.toLowerCase();
  const joined = squash(raw);
  for (const [id, keywords] of index ??= load()) {
    let score = 0;
    for (const { phrase, tokens, weight } of keywords) {
      if (typeof phrase === "string" ? joined.includes(phrase) : phrase.test(raw)) score += weight;
      else if (tokens.length && tokens.every(token => raw.includes(token))) score += weight * SCATTERED;
    }
    if (score) scores.set(id, score);
  }
  return scores;
}
