import type { User } from "../../types";

export interface Meeting { id: number; project_id: number; title: string; held_on: string; body: string; author: User; created_at: string }
export interface Followup {
  id: number; meeting_id: number; assignee: User; description: string; due_date: string;
  done: boolean; done_at: string | null; created_at: string; updated_at: string;
}
export interface FollowupWithMeeting extends Followup { meeting: { id: number; title: string; held_on: string } }
export interface WeeklySummary {
  week_start: string; week_end: string; meetings: number; followups_total: number; followups_done: number; followups_open: number;
  by_assignee: { assignee_id: number; username: string; total: number; done: number }[];
}
