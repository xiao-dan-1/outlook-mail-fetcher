import { create } from 'zustand';
import type { Account, Message, AccountStatus, LogEntry, FetchScope, Theme, FetchRun } from '../types';
import { messageKey } from '../utils/messageIdentity';

interface AppState {
  // Accounts
  accounts: Account[];
  accountText: string;
  accountPrivacy: boolean;

  // Messages
  messagesByAccount: Map<string, Message[]>;
  selectedMessageKey: string | null;
  activeAccountEmail: string;
  selectedAccountEmail: string;

  // Status
  accountStatus: Map<string, AccountStatus>;
  fetchRun: FetchRun;

  // UI
  fetchScope: FetchScope;
  filterRecipient: boolean;
  theme: Theme;
  logs: LogEntry[];
  logDrawerOpen: boolean;

  // Actions
  setAccounts: (accounts: Account[], text: string) => void;
  setAccountText: (text: string) => void;
  setAccountPrivacy: (privacy: boolean) => void;
  addMessages: (accountEmail: string, messages: Message[]) => void;
  setMessagesByAccount: (messagesByAccount: Map<string, Message[]>) => void;
  selectMessage: (key: string | null) => void;
  setActiveAccount: (email: string) => void;
  setSelectedAccount: (email: string) => void;
  setAccountStatus: (email: string, status: AccountStatus) => void;
  beginFetch: (total: number) => void;
  updateFetchRun: (run: Partial<FetchRun>) => void;
  setFetchScope: (scope: FetchScope) => void;
  setFilterRecipient: (filterRecipient: boolean) => void;
  toggleTheme: () => void;
  setTheme: (theme: Theme) => void;
  addLog: (entry: LogEntry) => void;
  clearLogs: () => void;
  setLogDrawerOpen: (open: boolean) => void;
  resetSession: () => void;
  resetAll: () => void;
}

const THEME_STORAGE_KEY = 'mailReceiverTheme';

function readStoredTheme(): Theme {
  try {
    return localStorage.getItem(THEME_STORAGE_KEY) === 'dark' ? 'dark' : 'light';
  } catch {
    return 'light';
  }
}

function storeTheme(theme: Theme): void {
  try {
    localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // Theme state remains usable when browser storage is blocked.
  }
}

export const useAppStore = create<AppState>((set) => ({
  // Initial state
  accounts: [],
  accountText: '',
  accountPrivacy: false,
  messagesByAccount: new Map(),
  selectedMessageKey: null,
  activeAccountEmail: '',
  selectedAccountEmail: '',
  accountStatus: new Map(),
  fetchRun: { status: 'idle', total: 0, completed: 0, failed: 0, fetched: 0 },
  fetchScope: 'selected',
  filterRecipient: true,
  theme: readStoredTheme(),
  logs: [],
  logDrawerOpen: false,

  // Actions
  setAccounts: (accounts, text) => set((state) => ({
    accounts,
    accountText: text,
    selectedAccountEmail: accounts[0]?.email || '',
    ...(state.fetchRun.status === 'running' ? {} : {
      fetchRun: { status: 'idle', total: 0, completed: 0, failed: 0, fetched: 0 },
      messagesByAccount: new Map(),
      selectedMessageKey: null,
      activeAccountEmail: '',
      accountStatus: new Map(),
    }),
  })),

  setAccountText: (text) => set({ accountText: text }),

  setAccountPrivacy: (privacy) => set({ accountPrivacy: privacy }),

  addMessages: (accountEmail, messages) => set((state) => {
    const newMap = new Map(state.messagesByAccount);
    const existing = newMap.get(accountEmail) || [];
    newMap.set(accountEmail, [...existing, ...messages]);
    return {
      messagesByAccount: newMap,
      selectedMessageKey: state.selectedMessageKey || (
        messages[0] ? messageKey(messages[0]) : null
      ),
    };
  }),

  setMessagesByAccount: (messagesByAccount) => set({ messagesByAccount }),

  selectMessage: (key) => set({ selectedMessageKey: key }),

  setActiveAccount: (email) => set((state) => {
    const messages = email
      ? state.messagesByAccount.get(email) || []
      : Array.from(state.messagesByAccount.values()).flat();
    return {
      activeAccountEmail: email,
      selectedMessageKey: messages[0] ? messageKey(messages[0]) : null,
    };
  }),

  setSelectedAccount: (email) => set({ selectedAccountEmail: email }),

  setAccountStatus: (email, status) => set((state) => {
    const newMap = new Map(state.accountStatus);
    newMap.set(email, status);
    return { accountStatus: newMap };
  }),

  beginFetch: (total) => set({ fetchRun: { status: 'running', total, completed: 0, failed: 0, fetched: 0 } }),

  updateFetchRun: (run) => set((state) => ({ fetchRun: { ...state.fetchRun, ...run } })),

  setFetchScope: (scope) => set({ fetchScope: scope }),

  setFilterRecipient: (filterRecipient) => set({ filterRecipient }),

  toggleTheme: () => set((state) => {
    const next = state.theme === 'dark' ? 'light' : 'dark';
    storeTheme(next);
    return { theme: next };
  }),

  setTheme: (theme) => {
    storeTheme(theme);
    set({ theme });
  },

  addLog: (entry) => set((state) => ({
    logs: [entry, ...state.logs],
  })),

  clearLogs: () => set({ logs: [] }),

  setLogDrawerOpen: (open) => set({ logDrawerOpen: open }),

  resetSession: () => set({
    messagesByAccount: new Map(),
    selectedMessageKey: null,
    activeAccountEmail: '',
    accountStatus: new Map(),
    fetchRun: { status: 'idle', total: 0, completed: 0, failed: 0, fetched: 0 },
  }),

  resetAll: () => set({
    accounts: [],
    accountText: '',
    accountPrivacy: false,
    messagesByAccount: new Map(),
    selectedMessageKey: null,
    activeAccountEmail: '',
    selectedAccountEmail: '',
    accountStatus: new Map(),
    fetchRun: { status: 'idle', total: 0, completed: 0, failed: 0, fetched: 0 },
    fetchScope: 'selected',
    filterRecipient: true,
    logs: [],
  }),
}));
