export type Status = "draft" | "in_review" | "approved" | "rejected";
export const STATUS_LABEL: Record<Status, string> = { draft: "Draft", in_review: "In review", approved: "Approved", rejected: "Rejected" };
export interface User { id: number; username: string; name: string }
export interface Project { id: number; name: string; role: string }
export interface DocumentSummary { id: number; number: string; title: string; author: User; status: Status; reviewer: User | null; created_at: string; updated_at: string }
export interface DocumentDetail extends DocumentSummary { project_id: number; body: string }
export interface Member extends User { role: string }
export interface HistoryItem { id: number; document_id: number; actor: User; from_status: Status; to_status: Status; reason: string; created_at: string }
export interface Dashboard { total: number; draft: number; in_review: number; approved: number; rejected: number; awaiting_my_review: number }
