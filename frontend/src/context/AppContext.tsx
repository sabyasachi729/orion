import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { api, setWorkspaceId, workspaceId, type NotificationItem, type Settings, type User, type Workspace } from '../lib/api';

interface AppState {
  user: User | null;
  loading: boolean;
  workspaces: Workspace[];
  workspace: Workspace | null;
  settings: Settings | null;
  theme: 'light' | 'dark' | 'system';
  notifications: NotificationItem[];
  unreadCount: number;
  refreshAuth: () => Promise<void>;
  refreshWorkspaces: () => Promise<Workspace[]>;
  selectWorkspace: (w: Workspace | null) => void;
  setTheme: (t: 'light' | 'dark' | 'system') => void;
  saveTheme: (t: 'light' | 'dark' | 'system') => Promise<void>;
  logout: () => Promise<void>;
  refreshNotifications: () => Promise<void>;
}

const Ctx = createContext<AppState | null>(null);

const DEFAULT_SETTINGS: Settings = {
  currency_display: 'INR', date_format: 'DD/MM/YYYY', theme: 'dark',
  number_format: 'en-IN', dashboard_layout: 'default',
};

export function AppProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [theme, setThemeState] = useState<'light' | 'dark' | 'system'>(
    () => (localStorage.getItem('orion_theme') as 'light' | 'dark' | 'system') || 'dark',
  );
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);

  const applyTheme = (t: 'light' | 'dark' | 'system') => {
    const dark = t === 'dark' || (t === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
    document.documentElement.classList.toggle('dark', dark);
  };

  const setTheme = (t: 'light' | 'dark' | 'system') => {
    setThemeState(t);
    localStorage.setItem('orion_theme', t);
    applyTheme(t);
  };

  // User-initiated theme change (the header toggle): set it locally AND
  // save it to the server, or the next page load would revert to the
  // stored setting ("system" by default) and the toggle would not stick.
  const saveTheme = async (t: 'light' | 'dark' | 'system') => {
    setTheme(t);
    try {
      await api.put('/settings', { ...(settings || DEFAULT_SETTINGS), theme: t });
    } catch { /* the theme still applies locally */ }
  };

  useEffect(() => { applyTheme(theme); }, [theme]);

  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = () => { if (theme === 'system') applyTheme('system'); };
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, [theme]);

  const refreshNotifications = async () => {
    try { setNotifications(await api.get<NotificationItem[]>('/notifications')); } catch { /* ignore */ }
  };

  const refreshWorkspaces = async (): Promise<Workspace[]> => {
    try {
      const list = await api.get<Workspace[]>('/workspaces');
      setWorkspaces(list);
      const stored = workspaceId();
      const current = list.find((w) => w.id === stored) || list[0] || null;
      if (current) { setWorkspace(current); setWorkspaceId(current.id); }
      else { setWorkspace(null); setWorkspaceId(null); }
      return list;
    } catch {
      setWorkspaces([]);
      return [];
    }
  };

  const refreshAuth = async () => {
    setLoading(true);
    try {
      const me = await api.get<User>('/auth/me');
      setUser(me);
      await refreshWorkspaces();
      try {
        const s = await api.get<Settings>('/settings');
        setSettings(s);
        if (s.theme) setTheme(s.theme);
      } catch { setSettings(DEFAULT_SETTINGS); }
      await refreshNotifications();
    } catch {
      setUser(null);
      setWorkspace(null);
      setWorkspaces([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { refreshAuth(); }, []);

  const selectWorkspace = (w: Workspace | null) => {
    setWorkspace(w);
    setWorkspaceId(w ? w.id : null);
  };

  const logout = async () => {
    try { await api.post('/auth/logout'); } catch { /* ignore */ }
    setUser(null);
    setWorkspace(null);
    setWorkspaces([]);
    setWorkspaceId(null);
  };

  return (
    <Ctx.Provider value={{
      user, loading, workspaces, workspace, settings, theme, notifications,
      unreadCount: notifications.filter((n) => !n.is_read).length,
      refreshAuth, refreshWorkspaces, selectWorkspace, setTheme, saveTheme, logout, refreshNotifications,
    }}>
      {children}
    </Ctx.Provider>
  );
}

export function useApp(): AppState {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error('useApp must be used inside AppProvider');
  return ctx;
}
