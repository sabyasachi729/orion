import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { AppProvider, useApp } from './context/AppContext';
import Layout from './components/Layout';
import Auth from './pages/Auth';
import VerifyEmail from './pages/VerifyEmail';
import ForgotPassword from './pages/ForgotPassword';
import ResetPassword from './pages/ResetPassword';
import Onboarding from './pages/Onboarding';
import Dashboard from './pages/Dashboard';
import Transactions from './pages/Transactions';
import Budgets from './pages/Budgets';
import Goals from './pages/Goals';
import Recurring from './pages/Recurring';
import Assets from './pages/Assets';
import Analytics from './pages/Analytics';
import Forecast from './pages/Forecast';
import Advisor from './pages/Advisor';
import ImportExport from './pages/ImportExport';
import Settings from './pages/Settings';

function LoadingScreen() {
  return (
    <div className="min-h-screen app-bg flex flex-col items-center justify-center gap-3 text-[#24143D] dark:text-[#F5F3FF]">
      <div className="w-12 h-12 rounded-2xl gradient-btn animate-pulse" />
      <p className="text-sm text-[#6B6390] dark:text-[#C4B5FD]">Opening your universe…</p>
    </div>
  );
}

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, loading } = useApp();
  const location = useLocation();
  if (loading) return <LoadingScreen />;
  if (!user) return <Navigate to="/login" state={{ from: location }} replace />;
  return <>{children}</>;
}

function RequireWorkspace({ children }: { children: React.ReactNode }) {
  const { workspaces, loading } = useApp();
  if (loading) return <LoadingScreen />;
  if (workspaces.length === 0) return <Navigate to="/onboarding" replace />;
  return <>{children}</>;
}

function AuthedRoutes() {
  return (
    <RequireAuth>
      <Routes>
        <Route path="/onboarding" element={<Onboarding />} />
        <Route element={<RequireWorkspace><Layout /></RequireWorkspace>}>
          <Route index element={<Dashboard />} />
          <Route path="transactions" element={<Transactions />} />
          <Route path="budgets" element={<Budgets />} />
          <Route path="goals" element={<Goals />} />
          <Route path="recurring" element={<Recurring />} />
          <Route path="assets" element={<Assets />} />
          <Route path="analytics" element={<Analytics />} />
          <Route path="forecast" element={<Forecast />} />
          <Route path="advisor" element={<Advisor />} />
          <Route path="import" element={<ImportExport />} />
          <Route path="settings" element={<Settings />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </RequireAuth>
  );
}

export default function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Auth />} />
          <Route path="/verify-email" element={<VerifyEmail />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />
          <Route path="/reset-password" element={<ResetPassword />} />
          <Route path="/*" element={<AuthedRoutes />} />
        </Routes>
      </BrowserRouter>
    </AppProvider>
  );
}
