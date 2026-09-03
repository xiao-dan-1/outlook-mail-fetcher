import { useCallback, useRef, useState } from 'react';
import { useAppStore } from '../stores/appStore';
import { inspectAccounts } from '../api/client';

function generateId(): string {
  return Math.random().toString(36).substring(2, 9);
}

export function useAccounts() {
  const accounts = useAppStore((s) => s.accounts);
  const accountText = useAppStore((s) => s.accountText);
  const [isParsing, setIsParsing] = useState(false);
  const setAccounts = useAppStore((s) => s.setAccounts);
  const setAccountText = useAppStore((s) => s.setAccountText);
  const addLog = useAppStore((s) => s.addLog);
  const parseRevision = useRef(0);

  const parseAccounts = useCallback(async (text: string) => {
    const revision = ++parseRevision.current;
    if (!text.trim()) {
      setIsParsing(false);
      setAccounts([], text);
      return;
    }
    setIsParsing(true);
    try {
      const data = await inspectAccounts(text);
      if (revision !== parseRevision.current) return data;
      setAccounts(data.accounts, text);
      addLog({
        id: generateId(),
        timestamp: new Date(),
        level: 'ok',
        context: '账号解析',
        detail: `解析完成：${data.count} 个账号`,
      });
      return data;
    } catch (error) {
      if (revision === parseRevision.current) {
        setAccounts([], text);
        const message = error instanceof Error ? error.message : String(error);
        addLog({
          id: generateId(),
          timestamp: new Date(),
          level: 'fail',
          context: '账号解析',
          detail: message,
        });
      }
      throw error;
    } finally {
      if (revision === parseRevision.current) setIsParsing(false);
    }
  }, [setAccounts, addLog]);

  return {
    accounts,
    accountText,
    isParsing,
    setAccountText,
    parseAccounts,
  };
}

export function useTheme() {
  const theme = useAppStore((s) => s.theme);
  const toggleTheme = useAppStore((s) => s.toggleTheme);
  const setTheme = useAppStore((s) => s.setTheme);

  return { theme, toggleTheme, setTheme };
}

export function useLogs() {
  const logs = useAppStore((s) => s.logs);
  const addLog = useAppStore((s) => s.addLog);
  const clearLogs = useAppStore((s) => s.clearLogs);
  const logDrawerOpen = useAppStore((s) => s.logDrawerOpen);
  const setLogDrawerOpen = useAppStore((s) => s.setLogDrawerOpen);

  return { logs, addLog, clearLogs, logDrawerOpen, setLogDrawerOpen };
}
