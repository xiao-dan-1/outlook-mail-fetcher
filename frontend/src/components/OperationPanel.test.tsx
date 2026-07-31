import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Account, Message } from '../types';
import { useAppStore } from '../stores/appStore';
import { OperationPanel } from './OperationPanel';

const websocketMock = vi.hoisted(() => ({
  startFetch: vi.fn(),
  options: null as null | { onProgress?: (event: unknown) => void },
}));

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocketFetch: (options: typeof websocketMock.options) => {
    websocketMock.options = options;
    return {
      isConnected: true,
      isFetching: false,
      startFetch: websocketMock.startFetch,
      disconnect: vi.fn(),
    };
  },
}));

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
  raw_message_complete: true,
};

describe('OperationPanel', () => {
  beforeEach(() => {
    websocketMock.startFetch.mockReset();
    websocketMock.options = null;
    useAppStore.getState().resetAll();
    useAppStore.getState().setAccounts(
      accounts,
      'a@example.com----password----client-a----refresh-a',
    );
    useAppStore.getState().setAccountText(
      'a@example.com----password----client-a----refresh-a',
    );
    useAppStore.getState().setSelectedAccount('a@example.com');
  });

  it('sends the selected account in selected scope', () => {
    render(<OperationPanel />);

    fireEvent.click(screen.getByRole('button', { name: /开始拉取邮件/ }));

    expect(websocketMock.startFetch).toHaveBeenCalledWith(
      expect.objectContaining({
        account: 'a@example.com',
        account_text: expect.stringContaining('a@example.com'),
      }),
    );
  });

  it('stores message records received from WebSocket progress', () => {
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
  });
});
