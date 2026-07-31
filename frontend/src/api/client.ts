import type { AppConfig, FetchOptions, FetchResponse, Account } from '../types';

const API_BASE = '';

async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  const rawBody = await response.text();
  let data: unknown = null;
  if (rawBody) {
    try {
      data = JSON.parse(rawBody);
    } catch {
      data = rawBody;
    }
  }
  if (!response.ok) {
    const structuredError = (
      typeof data === 'object'
      && data !== null
      && 'error' in data
      && typeof data.error === 'string'
    ) ? data.error : null;
    const plainError = typeof data === 'string' && data.trim() ? data.trim() : null;
    throw new Error(
      structuredError
      || (plainError ? `HTTP ${response.status}: ${plainError}` : `HTTP ${response.status}`),
    );
  }
  if (typeof data !== 'object' || data === null) {
    throw new Error(`HTTP ${response.status}: expected a JSON response`);
  }
  return data as T;
}

export async function getConfig(): Promise<AppConfig> {
  return api<AppConfig>('/api/config');
}

export async function inspectAccounts(accountText: string): Promise<{ count: number; accounts: Account[] }> {
  return api('/api/accounts', {
    method: 'POST',
    body: JSON.stringify({ account_text: accountText }),
  });
}

export async function fetchMail(options: FetchOptions): Promise<FetchResponse> {
  return api('/api/fetch', {
    method: 'POST',
    body: JSON.stringify(options),
  });
}
