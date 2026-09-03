// Types for the Outlook Mail Fetcher application

export interface Account {
  line: number;
  email: string;
}

export interface HealthResponse {
  version: string;
  status: string;
  frontend: boolean;
}

export interface FetchOptions {
  account_text: string;
  mailbox?: string;
  limit?: number;
  account?: string;
  filter_recipient?: boolean;
}

export type FetchProgressStatus =
  | 'started'
  | 'progress'
  | 'completed'
  | 'account_failed'
  | 'error'
  | 'cancelled';

export interface FetchProgressEvent {
  type?: 'progress';
  job_id?: string;
  status: FetchProgressStatus;
  total: number;
  completed: number;
  failed: number;
  account?: string;
  fetched?: number;
  messages?: Message[];
  row?: FetchResultRow;
  error?: string;
}

export interface FetchRun {
  status: 'idle' | 'running' | 'completed' | 'error';
  total: number;
  completed: number;
  failed: number;
  fetched: number;
  error?: string;
}

export interface Message {
  id: number;
  account_email: string;
  mailbox: string;
  uid: string;
  uidvalidity: string;
  message_id: string | null;
  subject: string;
  sender: string;
  recipients: string;
  sent_at: string | null;
  body_preview: string;
  verification: VerificationCode;
}

export interface FetchResultRow {
  email: string;
  ok: boolean;
  fetched?: number;
  elapsed_ms?: number;
  error?: string | null;
  stage?: string;
  timings?: Record<string, number>;
  raw_bytes?: number;
  downloaded_bytes?: number;
  message_count?: number;
}

export interface AccountStatus {
  kind: 'busy' | 'fetch' | 'fail' | 'ready';
  fetched?: number;
  elapsed_ms?: number;
  stage?: string;
  error?: string;
  raw_bytes?: number;
  downloaded_bytes?: number;
  message_count?: number;
  timings?: Record<string, number>;
}

export interface VerificationCode {
  code: string;
  source: string;
  confidence: 'high' | 'medium' | 'none';
  provider: string | null;
  provider_label: string | null;
}

export interface LogEntry {
  id: string;
  timestamp: Date;
  level: 'info' | 'ok' | 'fail' | 'warning';
  context: string;
  detail: string;
}

export type FetchScope = 'selected' | 'all';
export type Theme = 'light' | 'dark';
