import { afterEach, describe, expect, it, vi } from 'vitest';
import { getConfig } from './client';

describe('API client errors', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('preserves a readable non-JSON server error', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response('Bad gateway', {
          status: 502,
          headers: { 'Content-Type': 'text/plain' },
        }),
      ),
    );

    await expect(getConfig()).rejects.toThrow('HTTP 502: Bad gateway');
  });
});
