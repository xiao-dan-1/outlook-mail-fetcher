import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { buildWebSocketUrl, useWebSocketFetch } from './useWebSocket';

class FakeWebSocket {
  static OPEN = 1;
  static instances: FakeWebSocket[] = [];

  readonly url: string;
  readyState = 0;
  sent: string[] = [];
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
  }

  send(payload: string): void {
    this.sent.push(payload);
  }

  close(): void {
    this.readyState = 3;
  }
}

beforeEach(() => {
  FakeWebSocket.instances = [];
  vi.stubGlobal('WebSocket', FakeWebSocket);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('buildWebSocketUrl', () => {
  it('uses ws for a local HTTP page', () => {
    expect(buildWebSocketUrl('http:', 'localhost:8765')).toBe(
      'ws://localhost:8765/ws/fetch',
    );
  });

  it('uses wss when the page is served over HTTPS', () => {
    expect(buildWebSocketUrl('https:', 'mail.example.com')).toBe(
      'wss://mail.example.com/ws/fetch',
    );
  });

  it('sends one fetch request and dispatches progress and completion events', () => {
    const onProgress = vi.fn();
    const onComplete = vi.fn();
    const { result } = renderHook(() => useWebSocketFetch({ onProgress, onComplete }));
    const socket = FakeWebSocket.instances[0];

    act(() => {
      socket.readyState = FakeWebSocket.OPEN;
      socket.onopen?.(new Event('open'));
    });
    expect(result.current.isConnected).toBe(true);

    act(() => {
      result.current.startFetch({
        account_text: 'a@example.com----p----c----r',
        limit: 1,
      });
    });
    expect(JSON.parse(socket.sent[0])).toMatchObject({ limit: 1 });

    const completed = {
      type: 'progress',
      status: 'completed',
      total: 1,
      completed: 1,
      failed: 0,
    };
    act(() => {
      socket.onmessage?.(new MessageEvent('message', {
        data: JSON.stringify(completed),
      }));
    });

    expect(onProgress).toHaveBeenCalledWith(completed);
    expect(onComplete).toHaveBeenCalledWith(completed);
  });

  it('reports malformed and protocol error events consistently', () => {
    const onError = vi.fn();
    renderHook(() => useWebSocketFetch({ onError }));
    const socket = FakeWebSocket.instances[0];

    act(() => {
      socket.onmessage?.(new MessageEvent('message', { data: '{' }));
      socket.onmessage?.(new MessageEvent('message', {
        data: JSON.stringify({
          type: 'progress',
          status: 'error',
          error: 'invalid account',
        }),
      }));
    });

    expect(onError).toHaveBeenNthCalledWith(1, 'Invalid progress event from server');
    expect(onError).toHaveBeenNthCalledWith(2, 'invalid account');
  });

  it('reports a connection that closes during an active fetch', () => {
    const onError = vi.fn();
    const { result } = renderHook(() => useWebSocketFetch({ onError }));
    const socket = FakeWebSocket.instances[0];
    act(() => {
      socket.readyState = FakeWebSocket.OPEN;
      socket.onopen?.(new Event('open'));
      result.current.startFetch({ account_text: 'a@example.com----p----c----r' });
      socket.onclose?.(new CloseEvent('close'));
    });

    expect(onError).toHaveBeenCalledWith('WebSocket connection closed during fetch');
    expect(result.current.isConnected).toBe(false);
  });
});
