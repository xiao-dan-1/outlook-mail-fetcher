import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Message } from '../types';
import { useAppStore } from '../stores/appStore';
import { MailReader } from './MailReader';

const message: Message = {
  id: 1,
  account_email: 'a@example.com',
  mailbox: 'INBOX',
  uid: '42',
  uidvalidity: '7',
  message_id: '<42@example.com>',
  subject: 'Your verification code is 123456',
  sender: 'sender@example.com',
  recipients: 'a@example.com',
  sent_at: '2026-08-01T00:00:00+00:00',
  body_preview: 'Use verification code 123456 to continue.',
  verification: { code: '123456', source: '关键词附近', confidence: 'high', provider: 'generic', provider_label: '通用' },
};

describe('MailReader', () => {
  beforeEach(() => {
    useAppStore.getState().resetAll();
    useAppStore.getState().addMessages('a@example.com', [message]);
  });

  it('renders the automatically selected message', () => {
    render(<MailReader />);

    expect(screen.getByRole('heading', { name: message.subject })).toBeInTheDocument();
    expect(screen.getByText('123456')).toBeInTheDocument();
  });

  it('copies the server-provided verification code', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    });
    render(<MailReader />);

    fireEvent.click(screen.getByRole('button', { name: '复制验证码' }));

    await waitFor(() => expect(writeText).toHaveBeenCalledWith('123456'));
    expect(screen.getByRole('button', { name: '已复制' })).toBeInTheDocument();
  });
});
