// @vitest-environment node

import { describe, expect, it } from 'vitest';
import config from '../vite.config';

describe('Vite production configuration', () => {
  it('proxies both API transports to the documented backend port', () => {
    const userConfig = config as {
      server?: { proxy?: Record<string, { target?: string }> };
    };

    expect(userConfig.server?.proxy?.['/api']?.target).toBe('http://localhost:8765');
    expect(userConfig.server?.proxy?.['/ws']?.target).toBe('http://localhost:8765');
  });
});
