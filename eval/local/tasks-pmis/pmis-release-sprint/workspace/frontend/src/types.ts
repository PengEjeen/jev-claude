export interface User { id: number; username: string; name: string }
export interface Project { id: number; name: string; role: "member" | "manager" }
export interface Member extends User { role: "member" | "manager" }
