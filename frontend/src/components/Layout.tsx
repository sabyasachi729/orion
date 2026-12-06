import { useEffect, useRef, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  LayoutDashboard, ArrowLeftRight, Wallet, Target,
  RefreshCw, Landmark, BarChart3, CloudSun, Sparkles, Upload, Settings as SettingsIcon,
  LogOut, Menu, X, Bell, Sun, Moon, ChevronDown, PanelLeftClose, PanelLeftOpen,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { Toast, useToast } from './ui';
import DialogBox from './DialogBox';
import OrionLogo from './OrionLogo';

const NAV = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/transactions', label: 'Transactions', icon: ArrowLeftRight },
  { to: '/budgets', label: 'Budgets', icon: Wallet },
  { to: '/goals', label: 'Goals', icon: Target },
  { to: '/recurring', label: 'Recurring', icon: RefreshCw },
  { to: '/assets', label: 'Assets & Net Worth', icon: Landmark },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/forecast', label: 'Forecast', icon: CloudSun },
  { to: '/advisor', label: 'Advisor', icon: Sparkles },
  { to: '/import', label: 'Import / Export', icon: Upload },
  { to: '/settings', label: 'Settings', icon: SettingsIcon },
];

/** Dropdown behaviour: closes on outside click, on Escape, and on navigation. */
function useDropdown() {
  const ref = useRef<HTMLDivElement | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open ]);
  return { ref, open, setOpen };
}

export default function Layout() {
  const { user, workspace, workspaces, selectWorkspace, logout, notifications, unreadCount, refreshNotifications, theme, saveTheme } = useApp();
  // The theme the header toggle flips between: light <-> dark. "system"
  // resolves to whatever the OS asks for right now.
  const isDark = theme === 'dark' || (theme === 'system' && typeof window !== 'undefined' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(
    () => localStorage.getItem('orion_sidebar_collapsed') === '1',
  );
  const notifs = useDropdown();
  const wsMenu = useDropdown();
  const [dialogOpen, setDialogOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const toast = useToast();

  const toggleCollapsed = () => {
    setCollapsed((c) => {
      localStorage.setItem('orion_sidebar_collapsed', c ? '0' : '1');
      return !c;
    });
  };

  // Close any open dropdown when navigating to another page.
  useEffect(() => {
    notifs.setOpen(false);
    wsMenu.setOpen(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname]);

  const doLogout = async () => {
    await logout();
    navigate('/login');
  };

  const markRead = async (id: string) => {
    try { await fetch(`/api/v1/notifications/${id}/read`, { method: 'POST', credentials: 'include' }); refreshNotifications(); } catch { /* ignore */ }
  };

  // `isCollapsed` is the desktop rail state; the mobile drawer always
  // renders expanded, and hides the collapse toggles.
  // Header rhythm matches the nav below: the logo box sits in the same
  // column as the nav icons (px-3, 40px mark -> centre lines up with the
  // 18px icons), the name is pushed right of the logo, and the single
  // collapse chevron sits at the far right. Collapsed, the header is a
  // column — logo centred on the nav-icon axis, chevron right below it.
  const sidebarContent = (isCollapsed: boolean, showCollapse: boolean) => (
    <div className="flex flex-col h-full">
      <div className={isCollapsed
        ? 'flex flex-col items-center gap-2 pt-6 pb-4'
        : 'flex items-center gap-2.5 px-3 pt-6 pb-4'}>
        <OrionLogo size={40} className="shrink-0 shadow-lg shadow-violet-600/40 rounded-2xl" />
        {!isCollapsed && (
          <div className="min-w-0 flex-1 pl-1">
            <div className="text-xl font-black tracking-wide gradient-text leading-none">ORION</div>
            <div className="text-[10px] uppercase tracking-[0.2em] text-[#6B6390] dark:text-[#C4B5FD] mt-0.5">Your money · Your universe</div>
          </div>
        )}
        {showCollapse && (
          <button onClick={toggleCollapsed} title={isCollapsed ? 'Expand' : 'Collapse'} aria-label={isCollapsed ? 'Expand' : 'Collapse'}
            className="p-2 rounded-lg hover:bg-violet-600/15 text-[#24143D] dark:text-[#C4B5FD] shrink-0">
            {isCollapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </button>
        )}
      </div>
      <div className="px-3 mb-3">
        <button onClick={() => { setDialogOpen(true); setSidebarOpen(false); }} title="Tell ORION…"
          className={`gradient-btn text-white text-sm font-semibold rounded-xl px-4 py-2.5 flex items-center justify-center gap-2 w-full ${isCollapsed ? '!px-0' : ''}`}>
          <Sparkles size={16} className="shrink-0" /> {!isCollapsed && 'Tell ORION…'}
        </button>
      </div>
      <nav className="flex-1 overflow-y-auto px-3 pb-4 space-y-1">
        {NAV.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} title={item.label}
            onClick={() => setSidebarOpen(false)}
            className={({ isActive }) =>
              `nav-link flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition min-h-11 ${isCollapsed ? 'justify-center !px-0' : ''} ${
                isActive
                  ? 'bg-[#EDE9FE] text-[#7C3AED] dark:bg-[#2E2150] dark:text-[#A78BFA] shadow-sm ring-1 ring-[#7C3AED]/25 dark:ring-[#A78BFA]/30'
                  : 'text-[#24143D] dark:text-[#F5F3FF] hover:bg-[#7C3AED]/10 dark:hover:bg-[#A78BFA]/10'
              }`}>
            <item.icon size={18} className="shrink-0" />
            {!isCollapsed && item.label}
          </NavLink>
        ))}
      </nav>
      {/* One collapse control only: the icon button at the top of the
          sidebar. Nothing here at the bottom. */}
      <div className="p-3 border-t border-[#E9E4F5] dark:border-[#3B2A5E]">
        <div className={`flex items-center gap-3 mt-1 ${isCollapsed ? 'justify-center' : ''}`}>
          <div className="w-9 h-9 rounded-full bg-gradient-to-br from-violet-600 to-violet-400 flex items-center justify-center text-white font-bold text-sm shrink-0">
            {(user?.name || 'O').charAt(0).toUpperCase()}
          </div>
          {!isCollapsed && (
            <>
              <div className="min-w-0 flex-1">
                <div className="text-sm font-semibold text-[#24143D] dark:text-[#F5F3FF] truncate">{user?.name}</div>
                <div className="text-xs text-[#6B6390] dark:text-[#C4B5FD] truncate">{user?.email}</div>
              </div>
              <button onClick={doLogout} title="Sign out" className="p-2 rounded-lg hover:bg-red-600/10 text-[#6B6390] hover:text-red-600">
                <LogOut size={17} />
              </button>
            </>
          )}
        </div>
        {isCollapsed && (
          <button onClick={doLogout} title="Sign out" className="w-full flex justify-center p-2 mt-1 rounded-lg hover:bg-red-600/10 text-[#6B6390] hover:text-red-600">
            <LogOut size={17} />
          </button>
        )}
      </div>
    </div>
  );

  return (
    <div className="min-h-screen app-bg text-[#24143D] dark:text-[#F5F3FF]">
      <div className="relative flex">
        {/* Desktop sidebar — collapsible to an icon-only rail */}
        <aside className={`hidden lg:block shrink-0 sticky top-0 h-screen orion-sidebar sidebar-anim ${collapsed ? 'w-[76px]' : 'w-64'}`}>
          {sidebarContent(collapsed, true)}
        </aside>
        {/* Mobile sidebar */}
        {sidebarOpen && (
          <div className="fixed inset-0 z-40 lg:hidden">
            <div className="absolute inset-0 bg-slate-950/60" onClick={() => setSidebarOpen(false)} />
            <aside className="absolute left-0 top-0 bottom-0 w-72 orion-sidebar shadow-2xl">{sidebarContent(false, false)}</aside>
          </div>
        )}

        <div className="flex-1 min-w-0">
          <header className="sticky top-0 z-30 orion-header">
            <div className="flex items-center gap-2 px-4 sm:px-6 py-3">
              <button className="lg:hidden p-2 rounded-lg hover:bg-violet-600/10" onClick={() => setSidebarOpen(true)} aria-label="Menu">
                <Menu size={20} />
              </button>
              {/* Workspace switcher */}
              <div className="relative" ref={wsMenu.ref}>
                <button onClick={() => wsMenu.setOpen(!wsMenu.open)} aria-expanded={wsMenu.open}
                  className="flex items-center gap-2 px-3 py-2 rounded-xl border border-[#E9E4F5] dark:border-[#3B2A5E] text-sm font-semibold hover:bg-violet-600/10 max-w-[55vw] min-h-10">
                  <span className="truncate">{workspace?.name || 'No workspace'}</span>
                  <ChevronDown size={15} className={`shrink-0 text-[#6B6390] transition-transform ${wsMenu.open ? 'rotate-180' : ''}`} />
                </button>
                {wsMenu.open && (
                  <div className="absolute left-0 mt-2 w-64 rounded-2xl orion-panel shadow-2xl p-2 z-50">
                    {workspaces.map((w) => (
                      <button key={w.id} onClick={() => { selectWorkspace(w); wsMenu.setOpen(false); }}
                        className="w-full text-left px-3 py-2.5 rounded-xl text-sm hover:bg-violet-600/10">
                        <span className="font-semibold block">{w.name}</span>
                        <span className="text-xs text-[#6B6390] capitalize">{w.type}</span>
                      </button>
                    ))}
                    <button onClick={() => { wsMenu.setOpen(false); navigate('/onboarding'); }}
                      className="w-full text-left px-3 py-2.5 rounded-xl text-sm text-violet-600 dark:text-violet-300 font-semibold hover:bg-violet-600/10">
                      + New workspace
                    </button>
                  </div>
                )}
              </div>
              <div className="flex-1" />
              {/* Notifications */}
              <div className="relative" ref={notifs.ref}>
                <button onClick={() => { notifs.setOpen(!notifs.open); }} className="relative p-2.5 rounded-xl hover:bg-violet-600/10" aria-label="Notifications" aria-expanded={notifs.open}>
                  <Bell size={19} />
                  {unreadCount > 0 && (
                    <span className="absolute top-1 right-1 w-4 h-4 rounded-full bg-red-600 text-white text-[10px] font-bold flex items-center justify-center">{unreadCount}</span>
                  )}
                </button>
                {notifs.open && (
                  <div className="absolute right-0 mt-2 w-80 max-w-[90vw] rounded-2xl orion-panel shadow-2xl p-2 z-50 max-h-96 overflow-y-auto">
                    {notifications.length === 0 && <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD] p-3">No notifications yet. Budget warnings and reminders will appear here.</p>}
                    {notifications.map((n) => (
                      <button key={n.id} onClick={() => markRead(n.id)} className="w-full text-left px-3 py-2.5 rounded-xl hover:bg-violet-600/10">
                        <span className="text-sm font-semibold block">{n.title}</span>
                        <span className="text-xs text-[#6B6390] dark:text-[#C4B5FD] block">{n.message}</span>
                        {!n.is_read && <span className="text-[10px] font-bold text-violet-600">NEW</span>}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              {/* Light / dark toggle — beside the bell, on every page */}
              <button onClick={() => saveTheme(isDark ? 'light' : 'dark')}
                className="p-2.5 rounded-xl hover:bg-violet-600/10 text-[#24143D] dark:text-[#F5F3FF] transition hover:rotate-12"
                title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
                aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}>
                {isDark ? <Sun size={19} /> : <Moon size={19} />}
              </button>
              <button onClick={() => { setDialogOpen(true); }} className="hidden sm:inline-flex gradient-btn text-white text-sm font-semibold rounded-xl px-4 py-2.5 items-center gap-2 min-h-11">
                <Sparkles size={16} /> Tell ORION…
              </button>
            </div>
          </header>
          <motion.main
            key={location.pathname}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, ease: 'easeOut' }}
            className="px-4 sm:px-6 py-6 max-w-6xl mx-auto w-full"
          >
            <Outlet />
          </motion.main>
          <footer className="text-center text-xs text-[#6B6390] dark:text-[#C4B5FD] pb-6 px-4">
            ORION — Your Money. Your Universe. Your Future.
          </footer>
        </div>
      </div>
      <DialogBox open={dialogOpen} onClose={() => setDialogOpen(false)} onSaved={() => { setDialogOpen(false); }} />
      <Toast msg={toast} />
      {sidebarOpen && <button className="fixed top-4 right-4 z-50 lg:hidden p-2 rounded-full orion-panel shadow-lg" onClick={() => setSidebarOpen(false)} aria-label="Close menu"><X size={18} /></button>}
    </div>
  );
}
