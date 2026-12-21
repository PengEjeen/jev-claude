export type Kind = "RUNNING" | "DONE" | "FACT" | "NEED" | "QUESTION" | "ANSWER" | "DECISION";
export interface Entry { n: number; t: string; by: string; role: string; kind: Kind; text: string; re?: string }
export function boardDisabled(): boolean;
export function boardDir(sessionId: string): string | undefined;
export function post(sessionId: string, e: { by: string; role: string; kind: Kind; text: string; re?: string }): Entry | undefined;
export function stripEmoji(s: string): string;
export function entriesSince(sessionId: string, offset: number): { entries: Entry[]; end: number };
export function boardSize(sessionId: string): number;
export function getCursor(sessionId: string, agentId: string): number | undefined;
export function setCursor(sessionId: string, agentId: string, offset: number): void;
export function formatEntries(entries: Entry[], max: number): { text: string; shown: number };
export function openItems(sessionId: string): Entry[];
export function runningCount(sessionId: string): number;
export function summary(sessionId: string, max?: number, end?: number): string;
