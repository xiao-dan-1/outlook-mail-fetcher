import React, { useEffect, useState } from 'react';
import { CircleAlert, Mail } from 'lucide-react';
import { useAppStore } from './stores/appStore';
import { getHealth } from './api/client';
import { AccountInput } from './components/AccountInput';
import { OperationPanel } from './components/OperationPanel';
import { MailList } from './components/MailList';
import { MailReader } from './components/MailReader';
import { LogPanel } from './components/LogPanel';
import { ThemeToggle } from './components/ThemeToggle';
import './App.css';

function App() {
  const theme = useAppStore((s) => s.theme);
  const accounts = useAppStore((s) => s.accounts);
  const messagesByAccount = useAppStore((s) => s.messagesByAccount);
  const fetchRun = useAppStore((s) => s.fetchRun);
  const [serviceStatus, setServiceStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [serviceVersion, setServiceVersion] = useState('');
  const messageCount = Array.from(messagesByAccount.values())
    .reduce((total, messages) => total + messages.length, 0);
  const serviceSummary = serviceStatus === 'loading'
    ? '连接中'
    : serviceStatus === 'error'
      ? '连接失败'
      : fetchRun.status === 'running'
        ? '正在拉取...'
        : (messageCount > 0 || fetchRun.failed > 0)
          ? `拉取完成：邮件 ${messageCount}，失败 ${fetchRun.failed}`
          : '准备就绪';

  useEffect(() => {
    getHealth().then((data) => {
      setServiceVersion(data.version);
      setServiceStatus('ready');
    }).catch((err) => {
      setServiceStatus('error');
      console.error('Failed to load health status:', err);
    });
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  return (
    <div className="app-shell" data-theme={theme}>
      <header className="app-header">
        <div className="brand-lockup">
          <div className="brand-mark">
            <Mail className="icon" aria-hidden="true" />
          </div>
          <div>
            <h1>Outlook 邮件</h1>
            <p className="brand-subtitle">
              <span>账号校验、IMAP 拉取与本次结果审阅</span>
              {serviceVersion && (
                <span className="version-badge">v{serviceVersion}</span>
              )}
            </p>
          </div>
        </div>
        <div className="header-actions">
          <ThemeToggle />
          <div className={`status-module is-${serviceStatus}`} data-status={serviceStatus}>
            <span className="status-orb"></span>
            <div>
                <span>服务状态</span>
              <strong>{serviceSummary}</strong>
            </div>
          </div>
        </div>
      </header>

      <main className="workspace dashboard-grid">
        <div className="control-column command-center">
          <AccountInput />
          <OperationPanel />
        </div>

        <div className="review-column mail-review-stage">
          <section className="panel result-panel">
            <div className="section-title result-panel-title">
              <div className="section-heading">
                <h2>邮件结果</h2>
                <p>本次拉取结果</p>
              </div>
            </div>
            <div className="result-summary-strip">
              <div className="result-summary-copy">
                <strong>本次 {messageCount} 封</strong>
                <span>选择左侧邮件查看正文和关键信息。</span>
              </div>
              <div className="result-summary-metrics" aria-label="结果统计">
                <span>邮件 <strong>{messageCount}</strong></span>
                <span>账号 <strong>{accounts.length}</strong></span>
                <span className={fetchRun.failed > 0 ? 'has-fail' : ''}>
                  {fetchRun.failed > 0 && <CircleAlert className="icon" aria-hidden="true" />}
                  受限 <strong>{fetchRun.failed}</strong>
                </span>
              </div>
            </div>
            <div className="mail-workbench">
              <MailList />
              <div className="mail-reader-shell">
                <MailReader />
              </div>
            </div>
          </section>
        </div>
      </main>

      <LogPanel />
    </div>
  );
}

export default App;
