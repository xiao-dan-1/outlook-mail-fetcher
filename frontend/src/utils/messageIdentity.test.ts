import { describe, expect, it } from 'vitest';
import type { Message } from '../types';
import { messageKey } from './messageIdentity';

function message(overrides: Partial<Message> = {}): Message {
  return {
    id: 1,
    account_email: 'user@example.com',
    mailbox: 'INBOX',
    uid: '42',
    uidvalidity: '7',
    message_id: '<42@example.com>',
    subject: 'Subject',
    sender: 'sender@example.com',
    recipients: 'user@example.com',
    sent_at: null,
    body_preview: 'Body',
    verification: {
      code: '', source: '', confidence: 'none', provider: null, provider_label: null,
    },
    ...overrides,
  };
}

describe('messageKey', () => {
  it('distinguishes the same UID across UIDVALIDITY generations', () => {
    expect(messageKey(message({ uidvalidity: '7' }))).not.toBe(
      messageKey(message({ uidvalidity: '8' })),
    );
  });

  it('distinguishes accounts and mailboxes', () => {
    const base = messageKey(message());
    expect(base).not.toBe(messageKey(message({ account_email: 'other@example.com' })));
    expect(base).not.toBe(messageKey(message({ mailbox: 'Archive' })));
  });

  it('falls back to the API id when UID is absent', () => {
    expect(messageKey(message({ uid: '', id: 1 }))).not.toBe(
      messageKey(message({ uid: '', id: 2 })),
    );
  });
});
