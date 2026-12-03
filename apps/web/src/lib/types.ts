import type { components } from "./api-types";

type S = components["schemas"];

export type Me = S["MeOut"];
export type Task = S["TaskOut"];
export type TaskIn = S["TaskIn"];
export type TaskPage = S["Page"];
export type TaskList = S["ListOut"];
export type Note = S["NoteOut"];
export type NotePage = S["NotePage"];
export type Revision = S["RevisionOut"];
export type Project = S["ProjectOut"];
export type EventItem = S["EventOut"];
export type Occurrence = S["Occurrence"];
export type Reminder = S["ReminderOut"];
export type ReminderPage = S["ReminderPage"];
export type Contact = S["ContactOut"];
export type ContactPage = S["ContactPage"];
export type ContextOut = S["ContextOut"];
export type Message = S["MessageOut"];
export type MessagePage = S["MessagePage"];
export type Alert = S["AlertOut"];
export type AlertDetail = S["AlertDetail"];
export type AlertPage = S["AlertPage"];
export type Evidence = S["EvidenceOut"];
export type Memory = S["MemoryOut"];
export type MemoryDetail = S["MemoryDetail"];
export type MemoryGraph = S["GraphOut"];
export type MemoryCounts = S["MemoryCounts"];
export type Preferences = S["PreferencesOut"];
export type NotificationItem = S["NotificationOut"];
export type NotificationPage = S["NotificationPage"];
export type SearchOut = S["SearchOut"];
export type SearchHit = S["SearchHit"];
export type ChatOut = S["ChatOut"];
export type ChatAction = S["ActionOut"];
export type ImportPreview = S["PreviewOut"];
export type ImportBatch = S["BatchOut"];
export type AuditPage = S["AuditPage"];

export interface Obligation {
  id: string;
  kind: string;
  actor: "owner" | "contact" | "unknown";
  status: string;
  topic: string | null;
  contact_id: string | null;
  contact_name?: string | null;
  due_date: string | null;
  due_at: string | null;
  confidence?: number;
  needs_review?: boolean;
}

export interface ObligationPage {
  items: Obligation[];
  next_cursor: string | null;
}

export interface BriefTask {
  id: string;
  title: string;
  due_at: string | null;
  due_date: string | null;
  priority: string;
  version: number;
}

export interface BriefObligation {
  id: string;
  /** The alert this came from, so the row can open it. */
  alert_id?: string | null;
  topic: string | null;
  kind: string;
  status: string;
  contact: string | null;
  due_date: string | null;
  due_at: string | null;
}

export interface Dashboard {
  date: string;
  timezone: string;
  as_of: string;
  headline: string;
  overdue_tasks: BriefTask[];
  today_tasks: BriefTask[];
  today_events: Occurrence[];
  upcoming_events: Occurrence[];
  urgent_alerts: { id: string; title: string; band: string; contact: string | null; state: string }[];
  new_promises: BriefObligation[];
  waiting_on_others: BriefObligation[];
  unread_alerts: number;
  unread_notifications: number;
}

export interface WhatsAppStatus {
  mode: string;
  status: string;
  detail?: string | null;
  connection_id?: string;
  desired_state?: string;
  heartbeat_at?: string | null;
  last_event_at?: string | null;
  last_error_code?: string | null;
  gap_started_at?: string | null;
  gap_ended_at?: string | null;
  consent_at?: string | null;
  adapter_version?: string | null;
  qr_available?: boolean;
  /** The server has the collector's internal credentials, so the owner can connect from the screen. */
  available?: boolean;
  auto_actions?: boolean;
  /** Every direct chat is monitored (never groups); otherwise only the chats picked one by one. */
  monitor_all_direct?: boolean;
}

export interface AiPreset {
  id: "gemini" | "xai" | "openai";
  label: string;
  base_url: string;
  model: string;
  key_url: string;
}

export type AiProvider = "rules" | AiPreset["id"] | "custom";

export interface RuntimeSettings {
  version: number;
  whatsapp_enabled: boolean;
  whatsapp_available: boolean;
  ai_provider: AiProvider;
  llm_base_url: string | null;
  llm_model: string | null;
  llm_key_set: boolean;
  llm_active: boolean;
  mcp_enabled: boolean;
  semantic_enabled: boolean;
  semantic_available: boolean;
  semantic_external: boolean;
  auto_actions: boolean;
  wa_monitor_all_direct: boolean;
  presets: AiPreset[];
}

export interface WaChat {
  id: string;
  name: string;
  hint: string | null;
  last_at: string | null;
  contact_id: string | null;
  monitored: boolean;
}

export interface WaChatList {
  status: "ready" | "loading" | "waiting_connection";
  items: WaChat[];
}

interface JobInfo {
  last_finished_at: string | null;
  last_status: string | null;
  last_error_code: string | null;
}

export interface Integrations {
  whatsapp: WhatsAppStatus;
  ai: {
    mode: string;
    engine: "rules" | "provider";
    model: string | null;
    circuit_open: boolean;
    budget_ok: boolean;
    budget_reason: string | null;
    tokens_today: number;
    cost_today_usd: number;
    errors_today: number;
    detail: string | null;
  };
  push: { configured: boolean; failed_7d: number };
  grok_webhook: { configured: boolean; failed_7d: number; last_status: string | null; last_error_code: string | null; note: string };
  mcp: { enabled: boolean; active_tokens: number; endpoint: string | null };
  transcriber: { configured: boolean; audio_enabled: boolean };
  semantic_search: { mode: "disabled" | "local" | "provider"; model: string | null; external: boolean; indexed: number; detail: string | null };
  scheduler: JobInfo | null;
  dispatcher: JobInfo | null;
  outbox: { pending: number; dead: number; oldest_age_s: number };
}

export interface McpToken {
  id: string;
  name: string;
  scope: "read" | "write";
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface PushSubscriptionItem {
  id: string;
  endpoint_host?: string;
  created_at: string;
  last_success_at?: string | null;
}
