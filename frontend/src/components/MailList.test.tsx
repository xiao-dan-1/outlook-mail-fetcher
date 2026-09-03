import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import type { Message } from '../types';
import { useAppStore } from '../stores/appStore';
import { messageKey } from '../utils/messageIdentity';
import { MailList, mailListHeight } from './MailList';

function message(uidvalidity: string, id: number): Message {
  return {
    id,
    account_email: 'a@example.com',
    mailbox: 'INBOX',
    uid: '42',
    uidvalidity,
    message_id: `<${uidvalidity}@example.com>`,
    subject: `Message ${uidvalidity}`,
    sender: 'sender@example.com',
    recipients: 'a@example.com',
    sent_at: '2026-08-01T00:00:00+00:00',
    body_preview: 'Body',
    verification: {
      code: '', source: '', confidence: 'none', provider: null, provider_label: null,
    },
  };
}

describe('MailList', () => {
  const first = message('7', 1);
  const second = message('8', 2);

  beforeEach(() => {
    useAppStore.getState().resetAll();
    useAppStore.getState().addMessages('a@example.com', [first, second]);
  });

  it('exposes listbox selection and distinguishes UIDVALIDITY', () => {
    render(<MailList />);

    const listbox = screen.getByRole('listbox', { name: '邮件列表' });
    expect(screen.getByRole('option', { name: /Message 7/ })).toHaveAttribute(
      'aria-selected',
      'true',
    );

    fireEvent.click(screen.getByRole('option', { name: /Message 8/ }));

    expect(useAppStore.getState().selectedMessageKey).toBe(messageKey(second));
    expect(listbox).toHaveAttribute('aria-activedescendant', 'mail-option-1');
  });

  it('supports keyboard navigation through the listbox', () => {
    render(<MailList />);
    const listbox = screen.getByRole('listbox', { name: '邮件列表' });

    fireEvent.keyDown(listbox, { key: 'End' });
    expect(useAppStore.getState().selectedMessageKey).toBe(messageKey(second));

    fireEvent.keyDown(listbox, { key: 'Home' });
    expect(useAppStore.getState().selectedMessageKey).toBe(messageKey(first));
  });

  it('uses stable list heights at responsive breakpoints', () => {
    expect(mailListHeight(390)).toBe(304);
    expect(mailListHeight(768)).toBe(352);
    expect(mailListHeight(1440)).toBe(600);
  });
});
