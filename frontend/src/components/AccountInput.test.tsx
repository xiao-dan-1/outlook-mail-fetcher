import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useAppStore } from '../stores/appStore';
import { AccountInput } from './AccountInput';

const apiMock = vi.hoisted(() => ({
  inspectAccounts: vi.fn(),
}));

vi.mock('../api/client', () => apiMock);

const accountText = 'a@example.com----password----client-a----refresh-a';
const account = {
  line: 1,
  email: 'a@example.com',
};

describe('AccountInput', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    apiMock.inspectAccounts.mockReset();
    apiMock.inspectAccounts.mockResolvedValue({ count: 1, accounts: [account] });
    useAppStore.getState().resetAll();
  });

  it('writes edits to shared state and auto-parses valid input', async () => {
    render(<AccountInput />);

    fireEvent.change(screen.getByRole('textbox'), {
      target: { value: accountText },
    });
    expect(useAppStore.getState().accountText).toBe(accountText);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(300);
    });

    expect(apiMock.inspectAccounts).toHaveBeenCalledWith(accountText);
    expect(useAppStore.getState().accounts).toEqual([account]);
    expect(screen.getByText('1 / 1 行有效')).toBeInTheDocument();
  });

  it('does not send an empty account input', async () => {
    render(<AccountInput />);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });

    expect(apiMock.inspectAccounts).not.toHaveBeenCalled();
  });

  it('invalidates a stale parse when input is cleared', async () => {
    let resolveRequest: ((value: { count: number; accounts: typeof account[] }) => void) | undefined;
    apiMock.inspectAccounts.mockReturnValue(new Promise((resolve) => {
      resolveRequest = resolve;
    }));
    render(<AccountInput />);

    fireEvent.change(screen.getByRole('textbox'), {
      target: { value: accountText },
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(300);
    });
    fireEvent.change(screen.getByRole('textbox'), {
      target: { value: '' },
    });
    await act(async () => {
      resolveRequest?.({ count: 1, accounts: [account] });
      await Promise.resolve();
    });

    expect(useAppStore.getState().accountText).toBe('');
    expect(useAppStore.getState().accounts).toEqual([]);
    expect(screen.getByRole('textbox')).not.toBeDisabled();
  });

  it('masks rendered credentials without changing shared input', async () => {
    render(<AccountInput />);
    const textarea = screen.getByRole('textbox');
    fireEvent.change(textarea, { target: { value: accountText } });

    fireEvent.click(screen.getByRole('button', { name: '隐藏敏感字段' }));

    expect(textarea).toHaveValue('\u2022'.repeat(accountText.length));
    expect(textarea).toHaveAttribute('readonly');
    expect(useAppStore.getState().accountText).toBe(accountText);
  });
});
