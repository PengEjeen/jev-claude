import type { User } from "../../types";

export type Severity = "low" | "medium" | "high";
export interface Inspection { id: number; project_id: number; title: string; inspected_on: string; inspector: User; created_at: string }
export interface Finding { id: number; project_id: number; inspection_id: number; number: string; description: string; severity: Severity; created_at: string }
