import { nav as edms } from "../modules/edms/routes";
import { nav as meetings } from "../modules/meetings/routes";
import { nav as safety } from "../modules/safety/routes";
import { nav as schedule } from "../modules/schedule/routes";

export interface NavItem { label: string; description: string; to: (pid: number) => string }

/** Order of the module tabs and hub cards. */
export const navItems: NavItem[] = [edms, schedule, safety, meetings];
