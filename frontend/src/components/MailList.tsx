import React from 'react';
import { Inbox } from 'lucide-react';
import { FixedSizeList as List } from 'react-window';
import { useAppStore } from '../stores/appStore';
import { formatMailDate, senderDisplayName, senderInitial } from '../utils/format';
import { messageKey } from '../utils/messageIdentity';
import type { Message } from '../types';

interface MailRowData {
  messages: Message[];
  selectedKey: string | null;
  onSelect: (key: string) => void;
}

export function mailListHeight(viewportWidth: number): number {
  if (viewportWidth <= 600) return 304;
  if (viewportWidth <= 900) return 352;
  return 600;
}

const MailRow = React.memo(function MailRow({
  index,
  style,
  data,
}: {
  index: number;
  style: React.CSSProperties;
  data: MailRowData;
}) {
  const mail = data.messages[index];
  const key = messageKey(mail);
  const isSelected = key === data.selectedKey;
  const senderName = senderDisplayName(mail.sender);
  const initial = senderInitial(mail.sender);
  const displayDate = formatMailDate(mail.sent_at);

  return (
    <button
      type="button"
      id={`mail-option-${index}`}
      className={`mail-row ${isSelected ? 'active' : ''}`}
      style={style}
      onClick={() => data.onSelect(key)}
      tabIndex={-1}
      role="option"
      aria-selected={isSelected}
    >
      <div className="mail-row-main">
        <span className="mail-row-avatar" aria-hidden="true">{initial}</span>
        <span className="mail-row-title-group">
          <span className="mail-row-title-line">
            <span className="mail-row-status-dot" aria-hidden="true"></span>
            <strong className="subject">{mail.subject || '(无主题)'}</strong>
          </span>
          <span className="mail-row-meta-line">
            <span className="mail-row-sender">{senderName}</span>
            <span className="mail-row-account">{mail.account_email}</span>
          </span>
          <span className="mail-row-preview">{mail.body_preview?.slice(0, 100)}</span>
        </span>
        <span className="mail-time">{displayDate}</span>
      </div>
    </button>
  );
});

export const MailList: React.FC = () => {
  const messagesByAccount = useAppStore((s) => s.messagesByAccount);
  const activeAccountEmail = useAppStore((s) => s.activeAccountEmail);
  const selectedMessageKey = useAppStore((s) => s.selectedMessageKey);
  const selectMessage = useAppStore((s) => s.selectMessage);
  const listRef = React.useRef<InstanceType<typeof List> | null>(null);
  const viewportWidth = typeof window === 'undefined' ? 1024 : window.innerWidth;
  const [listHeight, setListHeight] = React.useState(() => (
    mailListHeight(viewportWidth)
  ));

  React.useEffect(() => {
    const updateHeight = () => setListHeight(mailListHeight(window.innerWidth));
    window.addEventListener('resize', updateHeight);
    return () => window.removeEventListener('resize', updateHeight);
  }, []);

  const messages = React.useMemo(() => {
    if (activeAccountEmail) {
      return messagesByAccount.get(activeAccountEmail) || [];
    }
    return Array.from(messagesByAccount.values()).flat();
  }, [messagesByAccount, activeAccountEmail]);

  const handleSelect = React.useCallback((key: string) => {
    selectMessage(key);
  }, [selectMessage]);

  const handleKeyDown = React.useCallback((event: React.KeyboardEvent) => {
    if (!messages.length) return;
    const currentIndex = Math.max(
      0,
      messages.findIndex((message) => messageKey(message) === selectedMessageKey),
    );
    let nextIndex = currentIndex;
    if (event.key === 'ArrowDown') nextIndex = Math.min(messages.length - 1, currentIndex + 1);
    else if (event.key === 'ArrowUp') nextIndex = Math.max(0, currentIndex - 1);
    else if (event.key === 'Home') nextIndex = 0;
    else if (event.key === 'End') nextIndex = messages.length - 1;
    else return;

    event.preventDefault();
    selectMessage(messageKey(messages[nextIndex]));
    listRef.current?.scrollToItem(nextIndex, 'smart');
  }, [messages, selectMessage, selectedMessageKey]);

  if (messages.length === 0) {
    return (
      <div className="mail-list empty">
        <div className="mail-empty-panel">
          <Inbox className="empty-list-icon" aria-hidden="true" />
          <div className="mail-empty-copy">
            <strong>等待邮件</strong>
            <span>拉取后显示邮件与验证码。</span>
          </div>
        </div>
      </div>
    );
  }

  const itemData: MailRowData = {
    messages,
    selectedKey: selectedMessageKey,
    onSelect: handleSelect,
  };
  const activeIndex = messages.findIndex(
    (message) => messageKey(message) === selectedMessageKey,
  );

  return (
    <div
      className="mail-list-shell"
      role="listbox"
      aria-label="邮件列表"
      aria-activedescendant={activeIndex >= 0 ? `mail-option-${activeIndex}` : undefined}
      tabIndex={0}
      onKeyDown={handleKeyDown}
    >
      <List
        ref={listRef}
        height={listHeight}
        itemCount={messages.length}
        itemSize={88}
        width="100%"
        itemData={itemData}
      >
        {MailRow as any}
      </List>
    </div>
  );
};
