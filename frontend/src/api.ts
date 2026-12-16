// const API_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
const API_URL: string = import.meta.env.VITE_API_URL ?? "";

export const STATUSES = ["new", "open", "pending", "resolved", "closed"] as const;
export const PRIORITIES = ["low", "medium", "high", "urgent"] as const;
export type TicketStatus = (typeof STATUSES)[number];
export type TicketPriority = (typeof PRIORITIES)[number];
export type Role = "user" | "agent" | "admin";

export interface User {
  id: number;
  name: string;
  email: string;
  role: Role;
}

export interface TicketComment {
  id: number;
  author: User;
  body: string;
  is_ai_draft: boolean;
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
  title: string;
  description: string;
  status: TicketStatus;
  priority: TicketPriority;
  category: string | null;
  ai_summary: string | null;
  ai_confidence: number | null;
  requester: User;
  assignee: User | null;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface TicketDetail extends Ticket {
  comments: TicketComment[];
  status_history: StatusChange[];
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
  };
  articles: {
    id: number;
    title: string;
    category: string;
    yes: number;
    no: number;
    helped_rate: number | null;
  }[];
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
      const data = await response.json();
      message = formatDetail(data.detail) ?? message;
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
  listUsers: () => request<User[]>("/users"),
  listTickets: (params: Record<string, string | number | undefined>) =>
    request<TicketPage>(`/tickets${toQuery(params)}`),
  getTicket: (id: number) => request<TicketDetail>(`/tickets/${id}`),
  createTicket: (title: string, description: string) =>
    request<Ticket>("/tickets", {
      method: "POST",
      body: JSON.stringify({ title, description }),
    }),
  updateTicket: (id: number, changes: TicketUpdate) =>
    request<Ticket>(`/tickets/${id}`, {
      method: "PATCH",
      body: JSON.stringify(changes),
    }),
  addComment: (id: number, body: string) =>
    request<TicketComment>(`/tickets/${id}/comments`, {
      method: "POST",
      body: JSON.stringify({ body }),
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
};
