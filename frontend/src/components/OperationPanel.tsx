import React, { useCallback, useState } from 'react';
import { Check, Copy, Filter, KeyRound, Play, Settings2, UserRound, UsersRound } from 'lucide-react';
import { useAppStore } from '../stores/appStore';
import { useWebSocketFetch } from '../hooks/useWebSocket';
import { confidenceLabel } from '../utils/format';
import { messageKey } from '../utils/messageIdentity';
import type { FetchProgressEvent } from '../types';

export const OperationPanel: React.FC = () => {
  const fetchRun = useAppStore((s) => s.fetchRun);
  const fetchScope = useAppStore((s) => s.fetchScope);
  const setFetchScope = useAppStore((s) => s.setFetchScope);
  const filterRecipient = useAppStore((s) => s.filterRecipient);
  const setFilterRecipient = useAppStore((s) => s.setFilterRecipient);
  const accounts = useAppStore((s) => s.accounts);
  const accountText = useAppStore((s) => s.accountText);
  const selectedAccountEmail = useAppStore((s) => s.selectedAccountEmail);
  const beginFetch = useAppStore((s) => s.beginFetch);
  const updateFetchRun = useAppStore((s) => s.updateFetchRun);
  const addLog = useAppStore((s) => s.addLog);
  const addMessages = useAppStore((s) => s.addMessages);
  const resetSession = useAppStore((s) => s.resetSession);
  const setAccountStatus = useAppStore((s) => s.setAccountStatus);
  const setAccountPrivacy = useAppStore((s) => s.setAccountPrivacy);
  const messagesByAccount = useAppStore((s) => s.messagesByAccount);
  const selectedMessageKey = useAppStore((s) => s.selectedMessageKey);

  const [mailbox, setMailbox] = useState('INBOX');
  const [limit, setLimit] = useState(5);
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'failed'>('idle');

  const selectedMessage = React.useMemo(() => {
    if (!selectedMessageKey) return null;
    for (const messages of messagesByAccount.values()) {
      const match = messages.find((message) => messageKey(message) === selectedMessageKey);
      if (match) return match;
    }
    return null;
  }, [messagesByAccount, selectedMessageKey]);

  const verification = selectedMessage?.verification || null;

  const handleProgress = useCallback((data: FetchProgressEvent) => {
    updateFetchRun({
      status: data.status === 'error' ? 'error' : 'running',
      total: data.total || 0,
      completed: data.completed || 0,
      failed: data.failed || 0,
      fetched: data.status === 'started'
        ? 0
        : useAppStore.getState().fetchRun.fetched + (data.fetched || 0),
      error: data.error,
    });

    if (data.status === 'progress' && data.account) {
      if (data.messages?.length) {
        addMessages(data.account, data.messages);
      }
      setAccountStatus(data.account, {
        kind: 'fetch',
        fetched: data.fetched ?? data.messages?.length ?? 0,
        elapsed_ms: data.row?.elapsed_ms,
        stage: data.row?.stage,
        error: data.row?.error || undefined,
      });
      addLog({
        id: Math.random().toString(36).substring(2, 9),
        timestamp: new Date(),
        level: 'ok',
        context: data.account,
        detail: `已拉取 ${data.fetched ?? data.messages?.length ?? 0} 封邮件`,
      });
    } else if (data.status === 'account_failed' && data.account) {
      setAccountStatus(data.account, {
        kind: 'fail',
        error: data.error || data.row?.error || 'Unknown error',
        stage: data.row?.stage,
      });
      addLog({
        id: Math.random().toString(36).substring(2, 9),
        timestamp: new Date(),
        level: 'fail',
        context: data.account,
        detail: data.error || data.row?.error || '拉取失败',
      });
    }
  }, [addLog, addMessages, setAccountStatus, updateFetchRun]);

  const handleComplete = useCallback((data: FetchProgressEvent) => {
    updateFetchRun({ status: 'completed', total: data.total, completed: data.completed, failed: data.failed, fetched: data.fetched || 0 });
    addLog({
      id: Math.random().toString(36).substring(2, 9),
      timestamp: new Date(),
      level: data.failed > 0 ? 'warning' : 'ok',
      context: '拉取完成',
      detail: `完成 ${data.completed}/${data.total} 个账号，失败 ${data.failed} 个`,
    });
  }, [addLog, updateFetchRun]);

  const handleError = useCallback((error: string) => {
    updateFetchRun({ status: 'error', error });
    const state = useAppStore.getState();
    for (const account of state.accounts) {
      if (state.accountStatus.get(account.email)?.kind === 'busy') {
        state.setAccountStatus(account.email, {
          kind: 'fail',
          stage: 'request',
          error,
        });
      }
    }
    addLog({
      id: Math.random().toString(36).substring(2, 9),
      timestamp: new Date(),
      level: 'fail',
      context: '拉取失败',
      detail: error,
    });
  }, [addLog, updateFetchRun]);

  const { isConnected, startFetch } = useWebSocketFetch({
    onProgress: handleProgress,
    onComplete: handleComplete,
    onError: handleError,
  });

  const handleFetch = useCallback(() => {
    if (!accountText.trim()) return;
    
    resetSession();
    setAccountPrivacy(true);
    const targetAccounts = fetchScope === 'all'
      ? accounts
      : accounts.filter((account) => account.email === selectedAccountEmail);
    targetAccounts.forEach((account) => {
      setAccountStatus(account.email, { kind: 'busy' });
    });
    beginFetch(targetAccounts.length);
    
    startFetch({
      account_text: accountText,
      account: fetchScope === 'selected' ? selectedAccountEmail : undefined,
      mailbox,
      limit,
      filter_recipient: filterRecipient,
    });
  }, [accountText, accounts, beginFetch, fetchScope, filterRecipient, limit, mailbox, resetSession, selectedAccountEmail, setAccountPrivacy, setAccountStatus, startFetch]);

  const busy = fetchRun.status === 'running';

  const handleCopyCode = useCallback(async () => {
    if (!verification?.code) return;
    try {
      await navigator.clipboard.writeText(verification.code);
      setCopyState('copied');
    } catch {
      setCopyState('failed');
    }
  }, [verification?.code]);

  React.useEffect(() => {
    setCopyState('idle');
  }, [selectedMessageKey]);

  return (
    <section className="panel operation-panel">
      <div className="section-title operation-panel-title">
        <div>
          <h2>控制台</h2>
        </div>
        <div className="operation-header-hint" title={isConnected ? '实时通道已连接' : '实时通道未连接'}>
          <span className={`status-dot ${isConnected ? 'connected' : ''}`} />
          <span>当前范围</span>
          <strong>{fetchScope === 'all' ? '全部账号' : (selectedAccountEmail || '选中账号')}</strong>
          <span>· 最多 {limit} 封 · 快速预览</span>
        </div>
      </div>

      {busy && (
        <div className="progress-bar">
          <div 
            className="progress-fill"
            style={{ 
              width: `${fetchRun.total > 0 ? (fetchRun.completed / fetchRun.total) * 100 : 0}%`
            }}
          />
          <span className="progress-text">
            {fetchRun.completed}/{fetchRun.total} ({fetchRun.failed} 失败)
          </span>
        </div>
      )}

      <div className="operation-command-row">
        <div className="operation-command-actions">
          <div className="action-stack">
            <button
              type="button"
              className={`button primary ${busy ? 'is-busy' : ''}`}
              onClick={handleFetch}
              disabled={
                busy
                || accounts.length === 0
                || !isConnected
                || (fetchScope === 'selected' && !selectedAccountEmail)
              }
              aria-busy={busy}
            >
              {busy ? (
                <>
                  <span className="button-spinner" aria-hidden="true"></span>
                  <span>拉取中... {fetchRun.completed}/{fetchRun.total}</span>
                </>
              ) : (
                <>
                  <Play className="icon" aria-hidden="true" />
                  <span>开始拉取邮件</span>
                </>
              )}
            </button>
          </div>
        </div>
      </div>

      <section
        className={`operation-verification-card ${verification?.code ? '' : 'is-empty'}`}
        aria-label="当前验证码"
      >
        {verification?.code ? (
          <>
            <div>
              <span className="verification-eyebrow"><KeyRound className="icon" aria-hidden="true" />验证码摘要</span>
              <strong>{verification.code}</strong>
              <small>{verification.provider_label ? `${verification.provider_label} · ` : ''}{verification.source} · {confidenceLabel(verification.confidence)}</small>
            </div>
            <button
              type="button"
              className="button secondary"
              aria-label={copyState === 'copied' ? '已复制当前验证码' : '复制当前验证码'}
              title="复制当前验证码"
              onClick={handleCopyCode}
            >
              {copyState === 'copied' ? <Check className="icon" aria-hidden="true" /> : <Copy className="icon" aria-hidden="true" />}
              <span>{copyState === 'copied' ? '已复制' : copyState === 'failed' ? '复制失败' : '复制验证码'}</span>
            </button>
          </>
        ) : (
          <div className="verification-empty-copy">
            <span className="verification-eyebrow"><KeyRound className="icon" aria-hidden="true" />验证码摘要</span>
            <strong>等待邮件</strong>
            <small>拉取后自动提取可用验证码</small>
          </div>
        )}
      </section>

      <details className="react-advanced-settings" open>
        <summary><Settings2 className="icon" aria-hidden="true" /><span>高级设置</span><small>范围 · 邮箱目录 · 数量 · 过滤 · 原文</small></summary>
        <div className="advanced-settings-body">
          <div className="scope-toggle-group" role="group" aria-label="拉取范围">
            <button
              type="button"
              className={`scope-toggle ${fetchScope === 'selected' ? 'is-active' : ''}`}
              aria-pressed={fetchScope === 'selected'}
              onClick={() => setFetchScope('selected')}
              disabled={busy}
            >
              <UserRound className="icon" aria-hidden="true" />
              选中账号
            </button>
            <button
              type="button"
              className={`scope-toggle ${fetchScope === 'all' ? 'is-active' : ''}`}
              aria-pressed={fetchScope === 'all'}
              onClick={() => setFetchScope('all')}
              disabled={busy}
            >
              <UsersRound className="icon" aria-hidden="true" />
              全部账号
            </button>
          </div>

          <div className="advanced-fields">
            <label className="compact-field">
              <span>邮箱目录</span>
              <input value={mailbox} onChange={(event) => setMailbox(event.target.value)} disabled={busy} />
            </label>
            <label className="compact-field compact-number-field">
              <span>每账号最多</span>
              <input type="number" min={0} max={100} value={limit} onChange={(event) => setLimit(Math.max(0, Math.min(100, Number(event.target.value) || 0)))} disabled={busy} />
            </label>
          </div>

          <label className="react-advanced-toggle">
            <input
              type="checkbox"
              checked={filterRecipient}
              onChange={(event) => setFilterRecipient(event.target.checked)}
              disabled={busy}
            />
            <span>
              <strong><Filter className="icon" aria-hidden="true" />按收件人过滤</strong>
              <small>精确匹配 To</small>
            </span>
          </label>
        </div>
      </details>
    </section>
  );
};
