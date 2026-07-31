import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import { useAppStore } from '../stores/appStore';
import { AccountInput } from './AccountInput';

describe('AccountInput', () => {
  beforeEach(() => {
    useAppStore.getState().resetAll();
  });

  it('writes textarea edits to the shared account text state', () => {
    render(<AccountInput />);

    fireEvent.change(screen.getByRole('textbox'), {
      target: { value: 'a@example.com----password----client-a----refresh-a' },
    });

    expect(useAppStore.getState().accountText).toBe(
      'a@example.com----password----client-a----refresh-a',
    );
  });
});
