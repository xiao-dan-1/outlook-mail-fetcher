import { describe, expect, it } from 'vitest';
import { buildWebSocketUrl } from './useWebSocket';

describe('buildWebSocketUrl', () => {
  it('uses secure WebSockets for HTTPS pages', () => {
    expect(buildWebSocketUrl('https:', 'mail.example.com')).toBe(
      'wss://mail.example.com/ws/fetch',
    );
  });

  it('uses plain WebSockets for HTTP pages', () => {
    expect(buildWebSocketUrl('http:', '127.0.0.1:8765')).toBe(
      'ws://127.0.0.1:8765/ws/fetch',
    );
  });
});
