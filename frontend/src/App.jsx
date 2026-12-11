import { useCallback, useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import AppLayout from './components/AppLayout';
import { ProtectedRoute, PublicOnlyRoute } from './components/ProtectedRoute';
import { AuthProvider } from './context/AuthContext';
import AdminDashboardPage from './pages/AdminDashboardPage';
import AgentActivityPage from './pages/AgentActivityPage';
import CalendarPage from './pages/CalendarPage';
import DashboardPage from './pages/DashboardPage';
import LoginPage from './pages/LoginPage';
import PreparationTasksPage from './pages/PreparationTasksPage';
import RecruitmentPage from './pages/RecruitmentPage';
import StudentProfilePage from './pages/StudentProfilePage';
import { fetchApiHealth } from './services/api';

export function AppRoutes({ healthState, onRefreshHealth }) {
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <PublicOnlyRoute>
            <LoginPage />
          </PublicOnlyRoute>
        }
      />

      <Route
        path="/admin"
        element={
          <ProtectedRoute allowedRoles={['ADMIN']}>
            <AppLayout healthState={healthState} onRefreshHealth={onRefreshHealth}>
              <AdminDashboardPage />
            </AppLayout>
          </ProtectedRoute>
        }
      />

      <Route
        path="/"
        element={
          <ProtectedRoute>
            <AppLayout healthState={healthState} onRefreshHealth={onRefreshHealth}>
              <DashboardPage healthState={healthState} />
            </AppLayout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/profile"
        element={
          <ProtectedRoute>
            <AppLayout healthState={healthState} onRefreshHealth={onRefreshHealth}>
              <StudentProfilePage />
            </AppLayout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/opportunities"
        element={
          <ProtectedRoute>
            <AppLayout healthState={healthState} onRefreshHealth={onRefreshHealth}>
              <RecruitmentPage />
            </AppLayout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/preparation"
        element={
          <ProtectedRoute>
            <AppLayout healthState={healthState} onRefreshHealth={onRefreshHealth}>
              <PreparationTasksPage />
            </AppLayout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/calendar"
        element={
          <ProtectedRoute>
            <AppLayout healthState={healthState} onRefreshHealth={onRefreshHealth}>
              <CalendarPage />
            </AppLayout>
          </ProtectedRoute>
        }
      />
      <Route
        path="/agent-activity"
        element={
          <ProtectedRoute>
            <AppLayout healthState={healthState} onRefreshHealth={onRefreshHealth}>
              <AgentActivityPage healthState={healthState} />
            </AppLayout>
          </ProtectedRoute>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  const [healthState, setHealthState] = useState({
    loading: true,
    connected: false,
    data: null,
    error: null,
  });

  const checkHealth = useCallback(async (signal) => {
    setHealthState((prev) => ({ ...prev, loading: true, error: null }));
    try {
      const data = await fetchApiHealth(signal);
      setHealthState({
        loading: false,
        connected: data?.status === 'ok',
        data,
        error: null,
      });
    } catch (err) {
      if (err.name === 'AbortError') return;
      setHealthState({
        loading: false,
        connected: false,
        data: null,
        error: err.message || 'Unable to reach backend API',
      });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    checkHealth(controller.signal);
    return () => controller.abort();
  }, [checkHealth]);

  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes healthState={healthState} onRefreshHealth={() => checkHealth()} />
      </AuthProvider>
    </BrowserRouter>
  );
}
