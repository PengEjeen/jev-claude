export interface User { id: number; username: string; name: string }
export interface Project { id: number; name: string; role: string }
export interface DocumentSummary { id: number; number: string; title: string; author: User; created_at: string; updated_at: string }
export interface DocumentDetail extends DocumentSummary { project_id: number; body: string }
