import { describe, expect, it } from 'vitest';
import type { Message } from '../types';
import { extractVerificationCode } from './verification';

describe('extractVerificationCode', () => {
  it('extracts a generic numeric verification code near a keyword', () => {
    const message = {
      subject: 'Verification code',
      body_preview: 'Use verification code 123456 to continue.',
      sender: 'sender@example.com',
      recipients: 'a@example.com',
    } as Message;

    expect(extractVerificationCode(message)).toMatchObject({
      code: '123456',
      provider: 'generic',
      confidence: 'high',
    });
  });
});
