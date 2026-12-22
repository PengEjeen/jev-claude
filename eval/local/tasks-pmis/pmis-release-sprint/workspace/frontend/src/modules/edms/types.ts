import type { User } from "../../types";

export interface DocumentSummary { id: number; number: string; title: string; original_name: string; author: User; created_at: string; updated_at: string }
export interface DocumentDetail extends DocumentSummary { project_id: number; body: string }
