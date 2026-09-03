import React from 'react';
import { Moon, Sun } from 'lucide-react';
import { useTheme } from '../hooks/useMail';

export const ThemeToggle: React.FC = () => {
  const { theme, setTheme } = useTheme();

  return (
    <div className="theme-toggle" role="group" aria-label="主题">
      <button
        type="button"
        className={theme === 'light' ? 'is-active' : ''}
        aria-label="浅色主题"
        aria-pressed={theme === 'light'}
        onClick={() => setTheme('light')}
      >
        <Sun className="icon" aria-hidden="true" />
        <span>浅色</span>
      </button>
      <button
        type="button"
        className={theme === 'dark' ? 'is-active' : ''}
        aria-label="深色主题"
        aria-pressed={theme === 'dark'}
        onClick={() => setTheme('dark')}
      >
        <Moon className="icon" aria-hidden="true" />
        <span>深色</span>
      </button>
    </div>
  );
};
