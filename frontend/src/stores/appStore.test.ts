import { afterEach, describe, expect, it } from 'vitest';
import { useAppStore } from './appStore';
import type { Account, Message } from '../types';

const account: Account = {
  line: 1,
  email: 'user@example.com',
};

const message: Message = {
  id: 1,
  account_email: account.email,
  mailbox: 'INBOX',
  uid: '1',
  uidvalidity: '1',
  message_id: '<1@example.com>',
  subject: 'Subject',
  sender: 'sender@example.com',
  recipients: account.email,
  sent_at: '',
  body_preview: 'Body',
  verification: {
    code: '', source: '', confidence: 'none', provider: null, provider_label: null,
  },
};

afterEach(() => {
  useAppStore.getState().resetAll();
});

describe('app store session boundaries', () => {
  it('synchronizes input selection and clears old messages when accounts change', () => {
    const store = useAppStore.getState();
    store.addMessages(account.email, [message]);
    store.setAccounts([account], 'user@example.com----p----c----r');

    const next = useAppStore.getState();
    expect(next.accountText).toBe('user@example.com----p----c----r');
    expect(next.selectedAccountEmail).toBe(account.email);
    expect(next.messagesByAccount.size).toBe(0);
    expect(next.selectedMessageKey).toBeNull();
  });

  it('resets a completed run when accounts change', () => {
    const store = useAppStore.getState();
    store.beginFetch(1);
    store.updateFetchRun({ status: 'completed', completed: 1, failed: 1 });
    store.setAccounts([account], 'new input');
    expect(useAppStore.getState().fetchRun).toEqual({
      status: 'idle', total: 0, completed: 0, failed: 0, fetched: 0,
    });
  });

  it('does not let parsing overwrite a running run or its results', () => {
    const store = useAppStore.getState();
    store.beginFetch(1);
    store.setAccountStatus(account.email, { kind: 'busy' });
    store.addMessages(account.email, [message]);
    store.setAccounts([account], 'new input');
    const next = useAppStore.getState();
    expect(next.fetchRun.status).toBe('running');
    expect(next.messagesByAccount.get(account.email)).toEqual([message]);
    expect(next.accountStatus.get(account.email)?.kind).toBe('busy');
  });

  it('keeps theme state usable when browser storage is unavailable', () => {
    const store = useAppStore.getState();
    store.setTheme('dark');
    expect(useAppStore.getState().theme).toBe('dark');
  });
});
