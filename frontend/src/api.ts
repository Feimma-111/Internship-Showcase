// Typed calls to the Python API (showcase/api.py).

export type Status =
  | "saved" | "applied" | "oa" | "screen" | "interview" | "final" | "offer" | "accepted"
  | "rejected" | "withdrawn" | "ghosted";

export const STATUS_LABELS: Record<Status, string> = {
  saved: "Saved", applied: "Applied", oa: "Online assessment", screen: "Recruiter screen",
  interview: "Interview", final: "Final round", offer: "Offer", accepted: "Accepted",
  rejected: "Rejected", withdrawn: "Withdrawn", ghosted: "Ghosted",
};
export const STATUSES = Object.keys(STATUS_LABELS) as Status[];
export const OPEN: Status[] = ["applied", "oa", "screen", "interview", "final"];
export const CLOSED: Status[] = ["rejected", "withdrawn", "ghosted"];
const RANK: Record<string, number> = { saved: 0, applied: 1, oa: 2, screen: 3, interview: 4, final: 5, offer: 6, accepted: 7 };
export const rank = (s: string) => RANK[s] ?? -1;

export interface AppEvent { id: number; status: Status; on_date: string; estimated: boolean; note: string }
export interface Ghost {
  kind: "ghosted" | "stalled" | "quiet"; days_silent: number; limit: number; last_activity: string; mid_process: boolean;
}
export interface Application {
  id: number; company: string; role: string; location: string; url: string; status: Status; status_label: string;
  applied_on: string | null; notes: string; source: string; snoozed_until: string | null; followed_up_on: string | null;
  /** The next deadline: "2026-10-02" or "2026-10-02T17:00", local time. */
  due_at: string | null;
  events: AppEvent[]; furthest: Status; furthest_label: string; last_activity: string | null; ghost: Ghost | null; family: string;
  links: Links;
}
/** Where an application's saved link leads: its page on Simplify, and the company's posting. */
export interface Links { simplify: string | null; posting: string | null }
export interface Row {
  id: number; company: string; role: string; status: Status; applied_on: string | null; furthest: Status;
  furthest_label: string; reached_on: string | null; family: string; links: Links;
}
export type AdviceAction = "follow_up" | "wait" | "reapply" | "let_go";
/** What to do about one ghosted or stalled application (rules in insights.ghost_advice). */
export interface Advice {
  action: AdviceAction; label: string; why: string[]; steps: string[]; wait_until: string | null; note: string | null;
}
export type GhostRow = Row & Ghost & { advice?: Advice };
export interface Timing { samples: number; median_days?: number; within_threshold_pct?: number; p90_days?: number }
export interface Brag { headline: string; summary: string; wins: string[]; model: string; written_on: string; stale: boolean }
export interface Overview {
  counts: { applied: number; heard: number; forward: number; interview: number; final: number; offer: number };
  companies: number; saved: number; active: number; first_applied: string | null;
  funnel: { key: string; label: string; count: number; pct_of_applied: number | null }[];
  wins: Row[];
  weekly: { week: string; forward: number; rejected: number; no_answer: number }[];
  families: { family: string; applied: number; forward: number; forward_pct: number }[];
  ghosts: { ghost_rate_pct: number | null; judged: number; never_answered: number; confirmed: number; flagged: number; timing: Timing };
  profile: { name?: string | null; school?: string | null; major?: string | null; grad_month?: string | null; highlights?: string[] | null };
  brag: Brag | null;
}
export interface GhostReport {
  ghosted: GhostRow[]; stalled: GhostRow[]; quiet: GhostRow[]; ghost_days: number; stall_days: number;
  judged: number; never_answered: number; ghost_rate_pct: number | null; confirmed: number; timing: Timing;
  todo: Record<AdviceAction, number>;
}
export type ContactKind = "coffee_chat" | "recruiter" | "referral" | "interviewer" | "event" | "other";
export const CONTACT_KINDS: Record<ContactKind, string> = {
  coffee_chat: "Coffee chat", recruiter: "Recruiter", referral: "Referral", interviewer: "Interviewer",
  event: "Career fair or event", other: "Other",
};
/** Someone you've talked to at a company, outside any one application. */
export interface Contact {
  id: number; company: string; name: string; kind: ContactKind; kind_label: string; on_date: string | null; note: string;
}

export interface ChatSummary { id: number; title: string; created_at: string; updated_at: string; messages: number }
export interface ChatMessage {
  id: number; role: "user" | "assistant"; content: string; model: string; unverified: string[]; created_at: string;
}
export interface Chat { id: number; title: string; messages: ChatMessage[] }

export interface Profile {
  name?: string | null; school?: string | null; degree?: string | null; major?: string | null;
  grad_month?: string | null; gpa?: number | null; needs_sponsorship?: boolean | null; skills?: string[];
  internships?: number; other_roles?: number; projects?: number; highlights?: string[]; target_roles?: string[];
  experiences?: { title: string; organization: string; dates: string; internship: boolean }[];
  project_list?: { name: string; technologies: string[] }[];
}
export interface ResumeInfo {
  resume: { filename: string; parsed_by: string; uploaded_at: string; chars: number } | null;
  profile: Profile; note?: string | null;
}
export interface Gate { key: string; label: string; status: "pass" | "fail" | "unknown"; detail: string }
export interface Part { key: string; label: string; points: number; max: number; detail: string }
export interface SkillCheck { name: string; have: boolean }
export type Band = "strong" | "competitive" | "reach" | "long_shot";
export type Selectivity = "typical" | "selective" | "elite";
export interface OddsResult {
  score: number; band: Band; band_label: string; reasons: string[]; selectivity: Selectivity; gates: Gate[];
  parts: Part[]; skills: { required: SkillCheck[]; preferred: SkillCheck[] };
  history: {
    family?: string; family_applied?: number; family_heard?: number; family_forward?: number;
    family_forward_pct?: number; company_history?: Row[];
  };
}
export interface Requirements {
  company: string | null; role: string | null; required_skills: string[]; preferred_skills: string[];
  min_gpa: number | null; grad_earliest: string | null; grad_latest: string | null; degree_levels: string[];
  majors: string[]; majors_flexible?: boolean; sponsorship: string; min_years_experience: number | null;
}
export interface Summary { headline: string; strengths: string[]; gaps: string[]; next_steps: string[]; by: string; note?: string }
export interface Analysis {
  id: number; application_id: number | null; company: string; role: string; job_text: string;
  requirements: Requirements; result: OddsResult; summary: Summary | null; model: string; created_at: string;
  note?: string | null;
}
export interface AnalysisRow {
  id: number; company: string; role: string; created_at: string; application_id: number | null; score: number;
  band: Band; band_label: string;
}
export interface Settings {
  ai_url: string; ai_model: string; ai_fallback: boolean; ghost_days: number; stall_days: number;
  theme: "system" | "light" | "dark"; simplify_auto: boolean; simplify_folder: string;
  readonly data_file?: string;
}
export interface AIStatus {
  on: boolean; reason?: string; url?: string; model?: string; models?: string[]; fallback?: boolean; configured_url: string;
}
export interface ImportRecord {
  line: number; company: string; role: string; status: Status; raw_status: string; status_understood: boolean;
  applied_on: string | null; updated_on: string | null; problem: string | null;
}
export type Mapping = Record<string, number | null>;
export interface ImportPreview {
  headers: string[]; mapping: Mapping; fields: { key: string; label: string }[]; rows: number;
  sample: ImportRecord[]; statuses: { raw: string; status: Status; label: string; understood: boolean; count: number }[];
  problems: number; missing_dates: number;
}
export interface ImportResult { added: number; updated: number; unchanged: number; skipped: string[]; changes: string[] }
/** Simplify exports found in a folder (usually Downloads) and imported by themselves. */
export interface SimplifyStatus {
  enabled: boolean; folder: string; imported: boolean; found: string | null; error: string | null;
  last: { file: string; saved_at: string; imported_at: string; result: ImportResult } | null;
}
export interface Reminder {
  key: string; id: number; company: string; role: string; action: AdviceAction; label: string; why: string; links: Links;
}
export interface Posting { text: string; title: string; company: string; url: string; source: string }

async function request<T>(method: string, path: string, body?: unknown, raw?: Blob): Promise<T> {
  const init: RequestInit = { method };
  if (raw) {
    init.body = raw;
    init.headers = { "Content-Type": "application/octet-stream" };
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers = { "Content-Type": "application/json" };
  }
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new Error("Can't reach the app's server. Is it still running?");
  }
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      if (typeof data.detail === "string") message = data.detail;
      else if (Array.isArray(data.detail) && data.detail[0]?.msg) {
        const field = data.detail[0].loc?.slice(-1)[0];
        message = `${field ? field + ": " : ""}${data.detail[0].msg}`;
      }
    } catch {
      /* keep the generic message */
    }
    throw new Error(message.charAt(0).toUpperCase() + message.slice(1));
  }
  return response.json() as Promise<T>;
}

const get = <T,>(path: string) => request<T>("GET", path);
const post = <T,>(path: string, body?: unknown) => request<T>("POST", path, body ?? {});

export const api = {
  overview: () => get<Overview>("/api/overview"),
  writeBrag: () => post<Brag>("/api/brag"),

  applications: () => get<Application[]>("/api/applications"),
  application: (id: number) => get<Application>(`/api/applications/${id}`),
  addApplication: (body: Partial<Application> & { company: string; role: string }) =>
    post<Application>("/api/applications", body),
  updateApplication: (id: number, body: Partial<Application>) =>
    request<Application>("PATCH", `/api/applications/${id}`, body),
  setStatus: (id: number, status: Status, on_date?: string, note = "") =>
    post<Application>(`/api/applications/${id}/status`, { status, on_date: on_date || null, note }),
  /** Undo a status change: put the application back as it was in ``before``. */
  restore: (before: Application) => post<Application>(`/api/applications/${before.id}/restore`, {
    status: before.status, applied_on: before.applied_on, due_at: before.due_at, snoozed_until: before.snoozed_until,
    event_ids: before.events.map((e) => e.id),
  }),
  snooze: (id: number, days = 14) => post<Application>(`/api/applications/${id}/snooze?days=${days}`),
  followedUp: (id: number) => post<Application>(`/api/applications/${id}/followed-up`),
  deleteEvent: (id: number, eventId: number) => request<Application>("DELETE", `/api/applications/${id}/events/${eventId}`),
  deleteApplication: (id: number) => request<{ ok: boolean }>("DELETE", `/api/applications/${id}`),

  importPreview: (text: string, mapping?: Mapping) => post<ImportPreview>("/api/import/preview", { text, mapping }),
  importCommit: (text: string, mapping: Mapping) => post<ImportResult>("/api/import/commit", { text, mapping }),

  ghosts: () => get<GhostReport>("/api/ghosts"),
  confirmGhosts: (ids: number[]) => post<{ marked: number }>("/api/ghosts/confirm", { ids }),

  contacts: (company?: string) =>
    get<Contact[]>(`/api/contacts${company === undefined ? "" : `?company=${encodeURIComponent(company)}`}`),
  addContact: (body: { company: string; name: string; kind: ContactKind; on_date: string | null; note: string }) =>
    post<Contact>("/api/contacts", body),
  deleteContact: (id: number) => request<{ ok: boolean }>("DELETE", `/api/contacts/${id}`),

  chats: () => get<ChatSummary[]>("/api/chats"),
  chat: (id: number) => get<Chat>(`/api/chats/${id}`),
  newChat: () => post<Chat>("/api/chats"),
  deleteChat: (id: number) => request<{ ok: boolean }>("DELETE", `/api/chats/${id}`),

  resume: () => get<ResumeInfo>("/api/resume"),
  resumeText: () => get<{ text: string }>("/api/resume/text"),
  uploadResume: (file: File, useAI: boolean) =>
    request<ResumeInfo>("POST", `/api/resume?filename=${encodeURIComponent(file.name)}&use_ai=${useAI}`, undefined, file),
  saveProfile: (profile: Profile) => request<Profile>("PUT", "/api/profile", profile),

  odds: () => get<AnalysisRow[]>("/api/odds"),
  oddsCheck: (id: number) => get<Analysis>(`/api/odds/${id}`),
  checkOdds: (body: { job_text: string; company: string; role: string; application_id: number | null; selectivity: Selectivity | null }) =>
    post<Analysis>("/api/odds", body),
  rescore: (id: number, body: { selectivity?: Selectivity; required_skills?: string[]; preferred_skills?: string[] }) =>
    post<Analysis>(`/api/odds/${id}/rescore`, body),
  summarize: (id: number) => post<Analysis>(`/api/odds/${id}/summary`),
  deleteOdds: (id: number) => request<{ ok: boolean }>("DELETE", `/api/odds/${id}`),

  settings: () => get<Settings>("/api/settings"),
  simplify: () => get<SimplifyStatus>("/api/simplify"),
  simplifySync: (force = false) => post<SimplifyStatus>(`/api/simplify/sync${force ? "?force=true" : ""}`),
  reminders: () => get<{ items: Reminder[]; total: number }>("/api/reminders"),
  remindersSeen: (keys: string[]) => post<{ seen: number }>("/api/reminders/seen", { keys }),
  fetchPosting: (url: string) => post<Posting>("/api/odds/fetch", { url }),
  saveSettings: (body: Partial<Settings>) => request<Settings>("PUT", "/api/settings", body),
  aiStatus: (fresh = false) => get<AIStatus>(`/api/ai/status${fresh ? "?fresh=true" : ""}`),
};

/** Ask the AI in a chat. Calls onDelta with each piece of the answer as it's
 *  written, and resolves with the saved answer and the chat's title. */
export async function askAI(chatId: number, content: string, onDelta: (text: string) => void,
  signal?: AbortSignal): Promise<{ message: ChatMessage; title: string }> {
  let response: Response;
  try {
    response = await fetch(`/api/chats/${chatId}/messages`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ content }), signal,
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new Error("Can't reach the app's server. Is it still running?");
  }
  if (!response.ok || !response.body) {
    let message = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      /* keep the generic message */
    }
    throw new Error(message);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const lines = buffer.split("\n");
    buffer = done ? "" : lines.pop() ?? "";
    for (const line of lines) {
      if (!line.trim()) continue;
      const event = JSON.parse(line);
      if (event.error) throw new Error(event.error);
      if (event.delta) onDelta(event.delta);
      if (event.done) return { message: event.message, title: event.title };
    }
    if (done) throw new Error("The answer was cut off. Try again.");
  }
}
