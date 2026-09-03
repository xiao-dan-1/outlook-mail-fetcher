import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Account, FetchProgressEvent, Message } from '../types';
import { useAppStore } from '../stores/appStore';
import { messageKey } from '../utils/messageIdentity';
import { OperationPanel } from './OperationPanel';

const websocketMock = vi.hoisted(() => ({
  startFetch: vi.fn(),
  options: null as null | {
    onProgress?: (event: FetchProgressEvent) => void;
    onComplete?: (event: FetchProgressEvent) => void;
    onError?: (error: string) => void;
  },
}));

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocketFetch: (options: typeof websocketMock.options) => {
    websocketMock.options = options;
    return {
      isConnected: true,
      startFetch: websocketMock.startFetch,
      disconnect: vi.fn(),
    };
  },
}));

const accounts: Account[] = [
  {
    line: 1,
    email: 'a@example.com',
  },
  {
    line: 2,
    email: 'b@example.com',
  },
];

const accountText = [
  'a@example.com----password----client-a----refresh-a',
  'b@example.com----password----client-b----refresh-b',
].join('\n');

const message: Message = {
  id: 1,
  account_email: 'a@example.com',
  mailbox: 'INBOX',
  uid: '42',
  uidvalidity: '7',
  message_id: '<42@example.com>',
  subject: 'Verification code',
  sender: 'sender@example.com',
  recipients: 'a@example.com',
  sent_at: '2026-08-01T00:00:00+00:00',
  body_preview: 'Your code is 123456',
  verification: {
    code: '123456', source: '关键词附近', confidence: 'high',
    provider: 'generic', provider_label: '通用',
  },
};

describe('OperationPanel', () => {
  beforeEach(() => {
    websocketMock.startFetch.mockReset();
    websocketMock.options = null;
    useAppStore.getState().resetAll();
    useAppStore.getState().setAccounts(accounts, accountText);
  });

  it('sends the selected account and recipient filter', () => {
    render(<OperationPanel />);

    fireEvent.click(screen.getByRole('button', { name: /开始拉取邮件/ }));

    expect(websocketMock.startFetch).toHaveBeenCalledWith(
      expect.objectContaining({
        account: 'a@example.com',
        account_text: accountText,
        filter_recipient: true,
      }),
    );
    expect(useAppStore.getState().accountStatus.get('a@example.com')).toMatchObject({
      kind: 'busy',
    });
    expect(useAppStore.getState().accountPrivacy).toBe(true);
  });

  it('omits the account selector value in all-account scope', () => {
    render(<OperationPanel />);

    fireEvent.click(screen.getByRole('button', { name: '全部账号' }));
    fireEvent.click(screen.getByRole('button', { name: /开始拉取邮件/ }));

    expect(websocketMock.startFetch).toHaveBeenCalledWith(
      expect.objectContaining({ account: undefined }),
    );
  });

  it('stores and selects messages from progress events', () => {
    render(<OperationPanel />);

    act(() => {
      websocketMock.options?.onProgress?.({
        type: 'progress',
        status: 'progress',
        account: 'a@example.com',
        total: 1,
        completed: 1,
        failed: 0,
        fetched: 1,
        messages: [message],
      });
    });

    expect(useAppStore.getState().messagesByAccount.get('a@example.com')).toEqual([
      message,
    ]);
    expect(useAppStore.getState().selectedMessageKey).toBe(messageKey(message));
  });

  it('keeps structured account failures for recovery', () => {
    render(<OperationPanel />);

    act(() => {
      websocketMock.options?.onProgress?.({
        type: 'progress',
        status: 'account_failed',
        account: 'b@example.com',
        total: 2,
        completed: 2,
        failed: 1,
        error: 'authenticate failed',
        row: {
          email: 'b@example.com',
          ok: false,
          stage: 'auth',
          error: 'authenticate failed',
        },
      });
    });

    expect(useAppStore.getState().accountStatus.get('b@example.com')).toMatchObject({
      kind: 'fail',
      stage: 'auth',
    });
    expect(useAppStore.getState().fetchRun.failed).toBe(1);
  });
});
