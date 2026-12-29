// Time left until an application's deadline: "2026-10-02", or "2026-10-02T17:00" in local time.

export interface Deadline {
  hours: number;       // left; negative once it's passed
  label: string;       // "45m", "14h", "3d", "2d ago"
  critical: boolean;   // under 48 hours away
  overdue: boolean;
  fraction: number;    // how much of the last two weeks is left, 1 → 0
}

const HOUR = 3_600_000;
const WINDOW_HOURS = 14 * 24;

/** The moment it's due. A day with no time lasts until that day ends. */
export function dueDate(due: string): Date {
  const [day, time] = due.split("T");
  const [y, m, d] = day.split("-").map(Number);
  if (!time) return new Date(y, m - 1, d, 23, 59, 59);
  const [hh, mm] = time.split(":").map(Number);
  return new Date(y, m - 1, d, hh, mm);
}

export function deadlineOf(due: string, now: Date = new Date()): Deadline {
  const at = dueDate(due);
  const hours = (at.getTime() - now.getTime()) / HOUR;
  const overdue = hours < 0;
  const midnight = (t: Date) => Date.UTC(t.getFullYear(), t.getMonth(), t.getDate());
  const days = Math.round((midnight(at) - midnight(now)) / (24 * HOUR));

  let label: string;
  if (overdue) label = days === 0 ? "passed" : `${-days}d ago`;
  else if (!due.includes("T")) label = days === 0 ? "today" : `${days}d`;
  else if (hours < 1) label = `${Math.max(1, Math.ceil(hours * 60))}m`;
  else if (hours < 48) label = `${Math.floor(hours)}h`;
  else label = `${days}d`;

  return {
    hours, label, overdue, critical: !overdue && hours < 48,
    fraction: Math.max(0, Math.min(1, hours / WINDOW_HOURS)),
  };
}
