import { afterEach, describe, expect, it, vi } from 'vitest';
import { getHealth } from './client';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('api client', () => {
  it('turns structured server errors into useful exceptions', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ error: 'account_text is required' }), {
        status: 400,
        headers: { 'Content-Type': 'application/json' },
      }),
    ));

    await expect(getHealth()).rejects.toThrow('account_text is required');
  });

  it('rejects successful non-JSON responses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
      new Response('not-json', { status: 200 }),
    ));

    await expect(getHealth()).rejects.toThrow('expected a JSON response');
  });
});
