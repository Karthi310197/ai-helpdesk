const API_URL: string = import.meta.env.VITE_API_URL ?? "";

export const STATUSES = ["new", "open", "pending", "resolved", "closed"] as const;
export const PRIORITIES = ["low", "medium", "high", "urgent"] as const;
export const TICKET_TYPES = [
  { value: "incident", label: "Incident (something is broken)" },
  { value: "request", label: "Service request (I need something)" },
] as const;
export const RESOLUTIONS = [
  { value: "solution_provided", label: "Solution provided" },
  { value: "solved_by_on_call", label: "Solved by on-call" },
  { value: "resolved_by_user", label: "Ticket resolved by user" },
] as const;

export type TicketStatus = (typeof STATUSES)[number];
export type TicketPriority = (typeof PRIORITIES)[number];
export type TicketType = (typeof TICKET_TYPES)[number]["value"];
export type ResolutionCode = (typeof RESOLUTIONS)[number]["value"];
export type Role = "user" | "agent" | "admin";

export function resolutionLabel(code: string | null): string {
  return RESOLUTIONS.find((r) => r.value === code)?.label ?? code ?? "";
}

export interface User {
  id: number;
  name: string;
  email: string;
  role: Role;
}

export interface Group {
  id: number;
  name: string;
  description: string | null;
  members: User[];
}

export interface GroupInput {
  name: string;
  description: string;
  member_ids: number[];
}

export interface ArticleSummary {
  id: number;
  title: string;
  category: string;
  tags: string[];
  published: boolean;
  created_at: string;
}

export interface ArticleInput {
  title: string;
  category: string;
  symptoms: string;
  steps: string;
  tags: string[];
  source_ticket_id?: number | null;
}

export interface Article extends ArticleSummary {
  symptoms: string;
  steps: string;
  source_ticket_id: number | null;
}

export interface SimilarTicket {
  id: number;
  number: string;
  title: string;
  resolution_code: ResolutionCode | null;
  resolution_note: string | null;
  resolved_at: string | null;
}

export interface Account extends User {
  is_active: boolean;
  created_at: string;
}

export interface Profile extends User {
  phone: string | null;
  contact_hours: string | null;
  department_id: number | null;
}

export interface ProfileUpdate {
  name?: string;
  phone?: string | null;
  contact_hours?: string | null;
  department_id?: number | null;
}

export interface Department {
  id: number;
  name: string;
}

export interface SubcategoryNode {
  slug: string;
  name: string;
}

export interface CategoryNode {
  slug: string;
  name: string;
  children: SubcategoryNode[];
}

export interface TicketComment {
  id: number;
  author: User;
  body: string;
  is_ai_draft: boolean;
  is_internal: boolean;
  created_at: string;
}

export interface StatusChange {
  from_status: string | null;
  to_status: string;
  changed_by_id: number | null;
  created_at: string;
}

export interface Ticket {
  id: number;
  number: string;
  ticket_type: TicketType;
  title: string;
  description: string;
  status: TicketStatus;
  priority: TicketPriority;
  category: string | null;
  subcategory: string | null;
  department: Department | null;
  group: { id: number; name: string } | null;
  contact_name: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  contact_hours: string | null;
  resolution_code: ResolutionCode | null;
  resolution_note: string | null;
  escalation_level: number;
  escalated_at: string | null;
  ai_summary: string | null;
  ai_confidence: number | null;
  requester: User;
  assignee: User | null;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  sla: SlaInfo | null;
}

export interface TicketDetail extends Ticket {
  comments: TicketComment[];
  status_history: StatusChange[];
  attachments: Attachment[];
}

export interface TicketPage {
  items: Ticket[];
  total: number;
  page: number;
  page_size: number;
}

export interface TicketUpdate {
  status?: TicketStatus;
  priority?: TicketPriority;
  assignee_id?: number | null;
  department_id?: number | null;
  group_id?: number | null;
  category?: string | null;
  subcategory?: string | null;
  resolution_code?: ResolutionCode | null;
  resolution_note?: string | null;
}

export interface NewTicketInput {
  title: string;
  description: string;
  ticket_type: TicketType;
  category?: string;
  subcategory?: string;
  department_id?: number;
  contact_name?: string;
  contact_email?: string;
  contact_phone?: string;
  contact_hours?: string;
  save_to_profile?: boolean;
}

export interface HelpArticle {
  id: number;
  title: string;
  category: string;
  steps: string;
  similarity: number;
}

export interface HelpAnswer {
  matched: boolean;
  answer: string | null;
  message: string | null;
  articles: HelpArticle[];
}

export interface DraftReply {
  reply: string;
  source: "ai" | "template";
  articles: { id: number; title: string }[];
  warnings: string[];
}

export interface DailyPoint {
  date: string;
  created: number;
  resolved: number;
}

export interface AnalyticsSummary {
  days: number;
  scope: "all" | "mine";
  generated_at: string;
  totals: { created: number; resolved: number; open_now: number; triaged: number };
  by_status_now: Record<string, number>;
  by_priority: Record<string, number>;
  by_category: Record<string, number>;
  daily: DailyPoint[];
  resolution: { resolved_count: number; avg_hours: number | null; median_hours: number | null };
  self_service: {
    asked: number;
    answered: number;
    no_match: number;
    feedback_yes: number;
    feedback_no: number;
    answer_rate: number | null;
    feedback_rate: number | null;
    solved_rate_of_responses: number | null;
    deflection_rate: number | null;
  } | null; // null for agents
  articles: {
    id: number;
    title: string;
    category: string;
    yes: number;
    no: number;
    helped_rate: number | null;
  }[];

  sla: {
    target_business_days: number;
    targets: Record<TicketPriority, number>;
    timezone: string;
    open: { on_track: number; at_risk: number; breached: number; paused: number };
    finished: { met: number; missed: number; met_rate: number | null };
  };

  records: {
    open_problems: number;
    known_errors: number;
    awaiting_approval: number;
    upcoming_changes: number;
    open_emergencies: number;
  } | null; // null for agents
}

export interface KnowledgeGaps {
  days: number;
  checked: number;
  uncovered: number;
  coverage_rate: number | null;
  threshold: number;
  groups: {
    category: string;
    count: number;
    share: number;
    avg_similarity: number;
    examples: string[];
  }[];
}
export interface Attachment {
  id: number;
  filename: string;
  content_type: string;
  size_bytes: number;
  width: number;
  height: number;
  created_at: string;
  uploader: User;
}
export type SlaState = "none" | "on_track" | "at_risk" | "breached" | "paused" | "met" | "missed";

export interface SlaInfo {
  state: SlaState;
  due_at: string | null;
  target_minutes: number | null;
  remaining_minutes: number | null;
  business_timezone: string;
}
export const PROBLEM_STATUS_LABELS: Record<string, string> = {
  new: "New",
  investigating: "Investigating",
  known_error: "Known error",
  resolved: "Resolved",
  closed: "Closed",
};

export interface ProblemRef {
  id: number;
  number: string;
  title: string;
  status: string;
  workaround: string | null;
}

export interface Problem extends ProblemRef {
  description: string;
  priority: TicketPriority;
  root_cause: string | null;
  assignee: User | null;
  updated_at: string;
  incident_count: number;
}

export interface ProblemDetail extends Problem {
  incidents: { id: number; number: string; title: string; status: string }[];
  allowed_transitions: string[];
}

export interface ProblemChanges {
  status?: string;
  priority?: TicketPriority;
  root_cause?: string;
  workaround?: string;
  assignee_id?: number | null;
}


export const CHANGE_STATUS_LABELS: Record<string, string> = {
  draft: "Draft",
  submitted: "Submitted",
  approved: "Approved",
  scheduled: "Scheduled",
  implementing: "Implementing",
  implemented: "Implemented",
  closed: "Closed",
  rejected: "Rejected",
  cancelled: "Cancelled",
};

export interface ChangeInput {
  title?: string;
  change_type?: string;
  risk?: string;
  reason?: string;
  implementation_plan?: string;
  test_plan?: string;
  rollback_plan?: string;
  planned_start?: string | null;
  planned_end?: string | null;
  problem_number?: string;
  assignee_id?: number | null;
}

export interface Change {
  id: number;
  number: string;
  title: string;
  change_type: string;
  risk: string;
  status: string;
  reason: string | null;
  implementation_plan: string | null;
  test_plan: string | null;
  rollback_plan: string | null;
  planned_start: string | null;
  planned_end: string | null;
  problem: { id: number; number: string; title: string } | null;
  created_by: User;
  assignee: User | null;
  approved_by: User | null;
  updated_at: string;
}

export interface ChangeDetail extends Change {
  history: { to_status: string; note: string | null; changed_by: User; created_at: string }[];
  allowed_transitions: string[];
  overlaps: string[];
}
export type Channel = "phone" | "email" | "walk_in" | "chat";

export const CHANNEL_LABELS: Record<Channel, string> = {
  phone: "Phone call",
  email: "Email",
  walk_in: "Walk-in",
  chat: "Chat",
};

export const INTERACTION_STATUS_LABELS: Record<string, string> = {
  open: "Open",
  resolved: "Resolved on first contact",
  linked: "Linked to ticket",
};

export interface Interaction {
  id: number;
  number: string;
  channel: Channel;
  status: "open" | "resolved" | "linked";
  subject: string;
  details: string;
  resolution_note: string | null;
  caller: User;
  logged_by: User;
  ticket: { id: number; number: string; title: string } | null;
  created_at: string;
}

export interface InteractionInput {
  channel: Channel;
  caller_id: number;
  subject: string;
  details: string;
}

const TOKEN_KEY = "helpdesk_token";
export const getToken = (): string | null => localStorage.getItem(TOKEN_KEY);
export const setToken = (token: string): void => localStorage.setItem(TOKEN_KEY, token);
export const clearToken = (): void => localStorage.removeItem(TOKEN_KEY);

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function formatDetail(detail: unknown): string | null {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((d) =>
        typeof d === "object" && d !== null && "msg" in d
          ? String((d as { msg: unknown }).msg)
          : null,
      )
      .filter((m): m is string => m !== null);
    if (messages.length > 0) return messages.join("; ");
  }
  return null;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (typeof options.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_URL}${path}`, { ...options, headers });

  if (!response.ok) {
    let message = response.statusText || "Request failed";
    try {
      const data: unknown = await response.json();
      const detail = (data as { detail?: unknown }).detail;
      message = formatDetail(detail) ?? message;
    } catch {
      // response had no JSON body; keep the default message
    }
    if (response.status === 401 && token) {
      clearToken();
      window.dispatchEvent(new Event("auth:logout"));
    }
    throw new ApiError(response.status, message);
  }
  return (await response.json()) as T;
}

function toQuery(params: Record<string, string | number | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") query.set(key, String(value));
  }
  const text = query.toString();
  return text ? `?${text}` : "";
}

async function downloadReport(): Promise<void> {
  const token = getToken();
  const response = await fetch(`${API_URL}/reports/tickets.xlsx`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok) throw new ApiError(response.status, "Could not download the report");
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = "tickets-report.xlsx";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

async function attachmentBlob(ticketId: number, attachmentId: number): Promise<Blob> {
  // An <img src> cannot send the login token, so the image is fetched here and shown from a blob
  const token = getToken();
  const response = await fetch(`${API_URL}/tickets/${ticketId}/attachments/${attachmentId}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok) throw new ApiError(response.status, "Could not load the image");
  return response.blob();
}

export const api = {
  async login(email: string, password: string): Promise<void> {
    // The login endpoint expects form data with a field called "username"
    const body = new URLSearchParams({ username: email, password });
    const data = await request<{ access_token: string }>("/auth/login", {
      method: "POST",
      body,
    });
    setToken(data.access_token);
  },
  register: (name: string, email: string, password: string) =>
    request<User>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ name, email, password }),
    }),
  me: () => request<User>("/auth/me"),
  profile: () => request<Profile>("/users/me"),
  updateProfile: (changes: ProfileUpdate) =>
    request<Profile>("/users/me", { method: "PATCH", body: JSON.stringify(changes) }),
  listUsers: () => request<User[]>("/users"),
  listArticles: (params: Record<string, string | undefined>) =>
    request<ArticleSummary[]>(`/articles${toQuery(params)}`),
  getArticle: (id: number) => request<Article>(`/articles/${id}`),
  createArticle: (input: ArticleInput) =>
    request<Article>("/articles", { method: "POST", body: JSON.stringify(input) }),
  updateArticle: (id: number, input: ArticleInput) =>
    request<Article>(`/articles/${id}`, { method: "PUT", body: JSON.stringify(input) }),
  setArticlePublished: (id: number, published: boolean) =>
    request<Article>(`/articles/${id}/${published ? "publish" : "unpublish"}`, { method: "POST" }),
  deleteArticle: (id: number) =>
    request<{ status: string }>(`/articles/${id}`, { method: "DELETE" }),
  similarTickets: (id: number) => request<SimilarTicket[]>(`/tickets/${id}/similar`),
  listGroups: () => request<Group[]>("/groups"),
  createGroup: (input: GroupInput) =>
    request<Group>("/groups", { method: "POST", body: JSON.stringify(input) }),
  updateGroup: (id: number, input: GroupInput) =>
    request<Group>(`/groups/${id}`, { method: "PUT", body: JSON.stringify(input) }),
  deleteGroup: (id: number) =>
    request<{ status: string }>(`/groups/${id}`, { method: "DELETE" }),
  listAccounts: () => request<Account[]>("/users/accounts"),
  createAccount: (input: { name: string; email: string; password: string; role: Role }) =>
    request<Account>("/users", { method: "POST", body: JSON.stringify(input) }),
  updateAccount: (id: number, changes: { role?: Role; is_active?: boolean; password?: string }) =>
    request<Account & { unassigned_tickets: number }>(`/users/${id}`, {
      method: "PATCH",
      body: JSON.stringify(changes),
    }),
  departments: () => request<Department[]>("/departments"),
  categories: () => request<CategoryNode[]>("/categories"),
  listTickets: (params: Record<string, string | number | undefined>) =>
    request<TicketPage>(`/tickets${toQuery(params)}`),
  getTicket: (id: number) => request<TicketDetail>(`/tickets/${id}`),
  createTicket: (input: NewTicketInput) =>
    request<Ticket>("/tickets", { method: "POST", body: JSON.stringify(input) }),
  updateTicket: (id: number, changes: TicketUpdate) =>
    request<Ticket>(`/tickets/${id}`, {
      method: "PATCH",
      body: JSON.stringify(changes),
    }),
  addComment: (id: number, body: string, internal = false) =>
    request<TicketComment>(`/tickets/${id}/comments`, {
      method: "POST",
      body: JSON.stringify({ body, internal }),
    }),
  resolveByMe: (id: number, note: string | null) =>
    request<Ticket>(`/tickets/${id}/resolve-by-me`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  escalate: (id: number, reason: string) =>
    request<Ticket>(`/tickets/${id}/escalate`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  askHelp: (message: string) =>
    request<HelpAnswer>("/help/ask", {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  sendHelpFeedback: (articleId: number, helped: boolean) =>
    request<{ status: string }>("/help/feedback", {
      method: "POST",
      body: JSON.stringify({ article_id: articleId, helped }),
    }),
  draftReply: (ticketId: number) =>
    request<DraftReply>(`/tickets/${ticketId}/draft-reply`, { method: "POST" }),
  downloadReport,
  analyticsSummary: (days: number) =>
    request<AnalyticsSummary>(`/analytics/summary?days=${days}`),
  knowledgeGaps: (days: number) =>
    request<KnowledgeGaps>(`/analytics/knowledge-gaps?days=${days}`),
    uploadAttachment: (ticketId: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Attachment>(`/tickets/${ticketId}/attachments`, { method: "POST", body: form });
  },

  listChanges: (status: string) =>
    request<{ items: Change[]; total: number }>(`/changes${toQuery({ status })}`),
  getChange: (id: number) => request<ChangeDetail>(`/changes/${id}`),
  createChange: (input: ChangeInput) =>
    request<ChangeDetail>("/changes", { method: "POST", body: JSON.stringify(input) }),
  updateChange: (id: number, input: ChangeInput) =>
    request<ChangeDetail>(`/changes/${id}`, { method: "PATCH", body: JSON.stringify(input) }),
  moveChange: (id: number, to: string, note: string) =>
    request<ChangeDetail>(`/changes/${id}/transition`, {
      method: "POST",
      body: JSON.stringify({ to, note }),
    }),
  attachmentBlob,
  listInteractions: (params: Record<string, string | number | undefined>) =>
    request<{ items: Interaction[]; total: number }>(`/interactions${toQuery(params)}`),
  createInteraction: (input: InteractionInput) =>
    request<Interaction>("/interactions", { method: "POST", body: JSON.stringify(input) }),
  createIncidentFrom: (id: number) =>
    request<Interaction>(`/interactions/${id}/create-incident`, { method: "POST" }),
  linkInteraction: (id: number, ticketNumber: string) =>
    request<Interaction>(`/interactions/${id}/link`, {
      method: "POST",
      body: JSON.stringify({ ticket_number: ticketNumber }),
    }),
  resolveInteraction: (id: number, note: string) =>
    request<Interaction>(`/interactions/${id}/resolve`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  deleteAttachment: (ticketId: number, attachmentId: number) =>
    request<{ status: string }>(`/tickets/${ticketId}/attachments/${attachmentId}`, {
      method: "DELETE",
    }),
  listProblems: (params: Record<string, string | number | undefined>) =>
    request<{ items: Problem[]; total: number }>(`/problems${toQuery(params)}`),
  getProblem: (id: number) => request<ProblemDetail>(`/problems/${id}`),
  createProblem: (input: { title: string; description: string; incident_number?: string }) =>
    request<ProblemDetail>("/problems", { method: "POST", body: JSON.stringify(input) }),
  updateProblem: (id: number, changes: ProblemChanges) =>
    request<ProblemDetail>(`/problems/${id}`, { method: "PATCH", body: JSON.stringify(changes) }),
  linkIncident: (id: number, number: string) =>
    request<ProblemDetail>(`/problems/${id}/incidents`, {
      method: "POST",
      body: JSON.stringify({ number }),
    }),
  unlinkIncident: (id: number, ticketId: number) =>
    request<ProblemDetail>(`/problems/${id}/incidents/${ticketId}`, { method: "DELETE" }),
  problemForTicket: (ticketId: number) =>
    request<ProblemRef | null>(`/problems/for-ticket/${ticketId}`),
};
