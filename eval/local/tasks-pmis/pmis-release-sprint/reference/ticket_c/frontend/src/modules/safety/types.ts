import type { User } from "../../types";

export type Severity = "low" | "medium" | "high";
export interface Inspection { id: number; project_id: number; title: string; inspected_on: string; inspector: User; created_at: string }
export interface Finding { id: number; project_id: number; inspection_id: number; number: string; description: string; severity: Severity; created_at: string }

export type ActionStatus = "open" | "in_progress" | "done";
export interface CorrectiveAction {
  id: number; finding_id: number; assignee: User; due_date: string; status: ActionStatus; completion_note: string;
  completed_at: string | null; overdue: boolean; created_at: string; updated_at: string;
}
export interface ActionRow extends CorrectiveAction { finding: { id: number; number: string; description: string; severity: Severity } }
export interface ActionHistoryItem { id: number; actor: User; from_status: ActionStatus | null; to_status: ActionStatus; note: string; created_at: string }
export interface ActionSummary { total: number; open: number; in_progress: number; done: number; overdue: number; by_assignee: { assignee_id: number; username: string; total: number; overdue: number }[] }
export const STATUS_LABEL: Record<ActionStatus, string> = { open: "Open", in_progress: "In progress", done: "Done" };
