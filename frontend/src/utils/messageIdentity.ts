import type { Message } from '../types';

export function messageKey(message: Message): string {
  const account = message.account_email.trim().toLowerCase();
  const mailbox = message.mailbox.trim();
  const uid = String(message.uid || '').trim();
  const uidvalidity = String(message.uidvalidity || '').trim();
  if (uid) {
    return `${account}\u0000${mailbox}\u0000${uidvalidity}\u0000uid:${uid}`;
  }
  return `${account}\u0000${mailbox}\u0000id:${message.id}`;
}
