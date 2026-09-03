import { describe, expect, it } from 'vitest';
import { formatBytes, formatElapsedTime, senderAddress } from './format';

describe('format helpers', () => {
  it('formats elapsed time at readable boundaries', () => {
    expect(formatElapsedTime(42)).toBe('42ms');
    expect(formatElapsedTime(1250)).toBe('1.3s');
  });

  it('formats byte counts without losing the unit', () => {
    expect(formatBytes(512)).toBe('512B');
    expect(formatBytes(2048)).toBe('2.0KB');
  });

  it('extracts an address from a display-name sender', () => {
    expect(senderAddress('Example <mailto:user@example.com>')).toBe(
      'user@example.com',
    );
  });
});
