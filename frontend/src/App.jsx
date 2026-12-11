import { useCallback, useEffect, useState } from 'react';
import { BrowserRouter, Route, Routes } from 'react-router-dom';
import AppLayout from './components/AppLayout';
import AgentActivityPage from './pages/AgentActivityPage';
import CalendarPage from './pages/CalendarPage';
import DashboardPage from './pages/DashboardPage';
import PreparationTasksPage from './pages/PreparationTasksPage';
import RecruitmentPage from './pages/RecruitmentPage';
import StudentProfilePage from './pages/StudentProfilePage';
import { fetchApiHealth } from './services/api';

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
      <AppLayout healthState={healthState} onRefreshHealth={() => checkHealth()}>
        <Routes>
          <Route path="/" element={<DashboardPage healthState={healthState} />} />
          <Route path="/profile" element={<StudentProfilePage />} />
          <Route path="/opportunities" element={<RecruitmentPage />} />
          <Route path="/preparation" element={<PreparationTasksPage />} />
          <Route path="/calendar" element={<CalendarPage />} />
          <Route path="/agent-activity" element={<AgentActivityPage healthState={healthState} />} />
        </Routes>
      </AppLayout>
    </BrowserRouter>
  );
}
