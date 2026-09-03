import React, { useCallback, useEffect } from 'react';
import { ClipboardPaste, Copy, Eye, EyeOff, UsersRound } from 'lucide-react';
import { useAppStore } from '../stores/appStore';
import { useAccounts } from '../hooks/useMail';

const normalizeAccountTargetEmail = (value: string): string =>
  value.trim().replace(/^mailto:/i, '').trim();

const maskAccountText = (value: string): string => value
  .split(/\r?\n/)
  .map((line) => line.replace(/[^\r\n]/g, '\u2022'))
  .join('\n');

const statusLabel = (kind: string, fetched?: number, elapsedMs?: number): string => {
  if (kind === 'busy') return '拉取中';
  if (kind === 'fetch') {
    const elapsed = elapsedMs == null ? '' : ` · ${(elapsedMs / 1000).toFixed(1)}s`;
    return `已拉取 · ${fetched || 0} 封${elapsed}`;
  }
  if (kind === 'fail') return '失败';
  return '就绪';
};

export const AccountInput: React.FC = () => {
  const {
    accountText: input,
    setAccountText: setInput,
    parseAccounts,
    isParsing,
  } = useAccounts();
  const fetchRunning = useAppStore((s) => s.fetchRun.status === 'running');
  const busy = isParsing || fetchRunning;
  const accountPrivacy = useAppStore((s) => s.accountPrivacy);
  const setAccountPrivacy = useAppStore((s) => s.setAccountPrivacy);
  const accounts = useAppStore((s) => s.accounts);
  const accountStatus = useAppStore((s) => s.accountStatus);
  const selectedAccountEmail = useAppStore((s) => s.selectedAccountEmail);
  const activeAccountEmail = useAppStore((s) => s.activeAccountEmail);
  const messagesByAccount = useAppStore((s) => s.messagesByAccount);
  const setSelectedAccount = useAppStore((s) => s.setSelectedAccount);
  const setActiveAccount = useAppStore((s) => s.setActiveAccount);
  const displayedInput = accountPrivacy ? maskAccountText(input) : input;
  const messageCount = Array.from(messagesByAccount.values())
    .reduce((total, messages) => total + messages.length, 0);

  const handleParse = useCallback(async () => {
    try {
      await parseAccounts(input);
    } catch {
      // Error handled in hook
    }
  }, [input, parseAccounts]);

  const handleKeyDown = useCallback((e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
      handleParse();
    }
  }, [handleParse]);

  useEffect(() => {
    if (!input.trim()) {
      void parseAccounts(input);
      return;
    }
    const timer = setTimeout(() => {
      void handleParse();
    }, 300);
    return () => clearTimeout(timer);
  }, [input, handleParse]);

  const inspectResult = React.useMemo(() => {
    const lines = input.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    let valid = 0;
    let invalid = 0;
    for (const line of lines) {
      const parts = line.split('----').map((p) => p.trim());
      const email = normalizeAccountTargetEmail(parts[0] || '');
      const looksValid = parts.length === 4
        && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)
        && parts.slice(1).every(Boolean);
      if (looksValid) valid++;
      else invalid++;
    }
    return { total: lines.length, valid, invalid, quality: lines.length === 0 ? 0 : Math.round((valid / lines.length) * 100) };
  }, [input]);

  return (
    <section className="panel account-input-panel">
      <div className="section-title">
        <div>
          <h2>账号管理</h2>
        </div>
        <div className="section-actions">
          <button
            type="button"
            className="button ghost privacy-toggle"
            aria-pressed={accountPrivacy}
            onClick={() => setAccountPrivacy(!accountPrivacy)}
            disabled={!input}
          >
            {accountPrivacy ? <Eye className="icon" aria-hidden="true" /> : <EyeOff className="icon" aria-hidden="true" />}
            <span>{accountPrivacy ? '显示原文' : '隐藏敏感字段'}</span>
          </button>
          <span className="count-chip"><UsersRound className="icon" aria-hidden="true" />{accounts.length} 个账号</span>
        </div>
      </div>

      <label className="field-label">
        <span><ClipboardPaste className="icon" aria-hidden="true" />粘贴账号</span>
        <textarea
          value={displayedInput}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          spellCheck={false}
          autoComplete="off"
          autoCapitalize="none"
          autoCorrect="off"
          wrap="off"
          className={accountPrivacy ? 'is-private' : undefined}
          placeholder="邮箱----密码----客户端 ID----刷新令牌"
          disabled={busy}
          readOnly={accountPrivacy}
        />
      </label>

      {inspectResult.total > 0 && (
        <div className="input-quality">
          <div className="quality-meter" aria-hidden="true">
            <span style={{ width: `${inspectResult.quality}%` }}></span>
          </div>
          <div className="quality-copy">
            <span className={`quality-chip is-${inspectResult.invalid > 0 ? 'warn' : 'good'}`}>
              {inspectResult.valid} / {inspectResult.total} 行有效
            </span>
            <span>{inspectResult.invalid > 0 ? `${inspectResult.invalid} 行格式需要检查` : '格式完整'}</span>
          </div>
        </div>
      )}

      {accounts.length > 0 ? (
        <>
          <div className="account-list-heading">
            <strong>账号状态</strong>
            <span>{messageCount > 0 ? `${messageCount} 封邮件` : '等待拉取'}</span>
          </div>
          <div className="account-status-list" role="list" aria-label="账号状态">
          {messageCount > 0 && accounts.length > 1 && (
            <button
              type="button"
              className={`account-status-row ${activeAccountEmail === '' ? 'is-active' : ''}`}
              onClick={() => setActiveAccount('')}
            >
              <span className="account-status-mark is-results" aria-hidden="true"><Copy className="icon" /></span>
              <span className="account-status-email">全部结果</span>
              <span className="account-status-pill is-fetch">{messageCount} 封</span>
            </button>
          )}
          {accounts.map((account) => {
            const status = accountStatus.get(account.email);
            const kind = status?.kind || 'ready';
            return (
              <button
                type="button"
                key={`${account.line}-${account.email}`}
                className={`account-status-row ${selectedAccountEmail === account.email ? 'is-selected' : ''} ${activeAccountEmail === account.email ? 'is-active' : ''}`}
                title={account.email}
                onClick={() => {
                  setSelectedAccount(account.email);
                  setActiveAccount(account.email);
                }}
                disabled={busy}
              >
                <span className={`account-status-mark is-${kind}`} aria-hidden="true"><Copy className="icon" /></span>
                <span className="account-status-email">{account.email}</span>
                <span className={`account-status-pill is-${kind}`}>
                  {statusLabel(kind, status?.fetched, status?.elapsed_ms)}
                </span>
              </button>
            );
          })}
          </div>
        </>
      ) : (
        <div className="account-empty-state">
          <strong>还没有账号</strong>
          <span>粘贴凭据后，系统会自动检查格式并列出账号。</span>
        </div>
      )}
    </section>
  );
};
