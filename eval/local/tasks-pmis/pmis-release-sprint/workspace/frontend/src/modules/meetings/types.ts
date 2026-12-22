import type { User } from "../../types";

export interface Meeting { id: number; project_id: number; title: string; held_on: string; body: string; author: User; created_at: string }
