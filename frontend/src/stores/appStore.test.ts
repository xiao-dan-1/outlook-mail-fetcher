import { beforeEach, describe, expect, it } from 'vitest';
import type { Account } from '../types';
import { useAppStore } from './appStore';

const accounts: Account[] = [
  {
    line: 1,
    email: 'a@example.com',
    password: '********',
    client_id: 'client-a',
    refresh_token: 'refresh-a',
  },
  {
    line: 2,
    email: 'b@example.com',
    password: '********',
    client_id: 'client-b',
    refresh_token: 'refresh-b',
  },
];

describe('appStore account parsing state', () => {
  beforeEach(() => {
    useAppStore.getState().resetAll();
  });

  it('keeps parsed account text and selects the first account', () => {
    const rawText = 'a@example.com----password----client-a----refresh-a';

    useAppStore.getState().setAccounts(accounts, rawText);

    const state = useAppStore.getState();
    expect(state.accountText).toBe(rawText);
    expect(state.parsedText).toBe(rawText);
    expect(state.selectedAccountEmail).toBe('a@example.com');
  });
});
