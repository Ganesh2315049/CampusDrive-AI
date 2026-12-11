import { Loader2 } from 'lucide-react';
import { Navigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

function AuthLoadingScreen() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-6">
      <div className="flex items-center gap-2.5 rounded-xl border border-slate-200 bg-white px-5 py-3.5 text-sm font-medium text-slate-600 shadow-xs">
        <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
        <span>Verifying session...</span>
      </div>
    </div>
  );
}

export function ProtectedRoute({ allowedRoles, children }) {
  const auth = useAuth();
  if (!auth || auth.loading) {
    return <AuthLoadingScreen />;
  }

  if (!auth.isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  if (allowedRoles && !allowedRoles.includes(auth.user.role)) {
    const fallback = auth.user.role === 'ADMIN' ? '/admin' : '/';
    return <Navigate to={fallback} replace />;
  }

  return children;
}

export function PublicOnlyRoute({ children }) {
  const auth = useAuth();
  if (!auth || auth.loading) {
    return <AuthLoadingScreen />;
  }

  if (auth.isAuthenticated) {
    const target = auth.user.role === 'ADMIN' ? '/admin' : '/';
    return <Navigate to={target} replace />;
  }

  return children;
}
