export interface Activity { id: number; project_id: number; code: string; name: string; start_date: string; end_date: string; progress: number }
export interface ImportRow { line: number; code: string; name: string; start_date: string; end_date: string; progress: number | string; action: "create" | "update" | "error"; errors: string[] }
export interface ImportPreview { rows: ImportRow[]; summary: { create: number; update: number; error: number } }
