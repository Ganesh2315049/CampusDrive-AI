import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  ArrowRight,
  CalendarCheck2,
  CheckCircle2,
  Eye,
  EyeOff,
  FileText,
  GraduationCap,
  Loader2,
  Lock,
  Mail,
  ShieldCheck,
  Sparkles,
  User,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

const DEFAULT_GOOGLE_CLIENT_ID = (import.meta.env.VITE_GOOGLE_CLIENT_ID || '').trim();
const GIS_SCRIPT_SRC = 'https://accounts.google.com/gsi/client';

function getPasswordStrength(value) {
  if (!value) return { score: 0, label: '', color: 'bg-slate-200' };
  let score = 0;
  if (value.length >= 8) score += 1;
  if (/[A-Z]/.test(value) && /[a-z]/.test(value)) score += 1;
  if (/\d/.test(value)) score += 1;
  if (/[^A-Za-z0-9]/.test(value)) score += 1;

  if (score <= 1) return { score: 1, label: 'Weak', color: 'bg-rose-500' };
  if (score === 2) return { score: 2, label: 'Fair', color: 'bg-amber-500' };
  if (score === 3) return { score: 3, label: 'Good', color: 'bg-indigo-500' };
  return { score: 4, label: 'Strong', color: 'bg-emerald-500' };
}

export default function LoginPage({ googleClientId = DEFAULT_GOOGLE_CLIENT_ID }) {
  const { loginWithGoogle, loginWithPassword, registerWithPassword } = useAuth();
  const navigate = useNavigate();
  const buttonContainerRef = useRef(null);

  const [mode, setMode] = useState('login'); // 'login' | 'register'
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [signingInGoogle, setSigningInGoogle] = useState(false);
  const [gisReady, setGisReady] = useState(false);
  const [error, setError] = useState(null);

  const resolvedClientId = (googleClientId || '').trim();
  const isClientConfigured =
    Boolean(resolvedClientId) && resolvedClientId !== 'your_google_client_id_here';

  const passwordStrength = useMemo(() => getPasswordStrength(password), [password]);

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setError(null);
    setPassword('');
    setConfirmPassword('');
  };

  const handleCredentialResponse = useCallback(
    async (response) => {
      if (!response?.credential) {
        setError('Google sign-in was cancelled or did not return a credential.');
        return;
      }

      setError(null);
      setSigningInGoogle(true);
      try {
        const result = await loginWithGoogle(response.credential);
        const destination = result.user?.role === 'ADMIN' ? '/admin' : '/';
        navigate(destination, { replace: true });
      } catch (err) {
        setError(err.message || 'Unable to sign in with Google.');
      } finally {
        setSigningInGoogle(false);
      }
    },
    [loginWithGoogle, navigate]
  );

  const handleFormSubmit = async (event) => {
    event.preventDefault();
    setError(null);

    const trimmedEmail = email.trim();
    if (!trimmedEmail) {
      setError('Please enter your email address.');
      return;
    }

    if (mode === 'register') {
      if (fullName.trim().length < 2) {
        setError('Please enter your full name.');
        return;
      }
      if (password.length < 8) {
        setError('Password must be at least 8 characters long.');
        return;
      }
      if (password !== confirmPassword) {
        setError('Passwords do not match.');
        return;
      }
    } else if (!password) {
      setError('Please enter your password.');
      return;
    }

    setSubmitting(true);
    try {
      const result =
        mode === 'register'
          ? await registerWithPassword({
              fullName: fullName.trim(),
              email: trimmedEmail,
              password,
            })
          : await loginWithPassword({
              email: trimmedEmail,
              password,
            });
      const destination = result.user?.role === 'ADMIN' ? '/admin' : '/';
      navigate(destination, { replace: true });
    } catch (err) {
      setError(
        err.message ||
          (mode === 'register' ? 'Unable to create account.' : 'Invalid email or password.')
      );
    } finally {
      setSubmitting(false);
    }
  };

  useEffect(() => {
    if (!isClientConfigured) return;

    const initGoogleButton = () => {
      if (!window.google?.accounts?.id || !buttonContainerRef.current) return;
      window.google.accounts.id.initialize({
        client_id: resolvedClientId,
        callback: handleCredentialResponse,
        auto_select: false,
        cancel_on_tap_outside: true,
      });
      buttonContainerRef.current.innerHTML = '';
      window.google.accounts.id.renderButton(buttonContainerRef.current, {
        theme: 'outline',
        size: 'large',
        width: 360,
        text: mode === 'register' ? 'signup_with' : 'continue_with',
        shape: 'rectangular',
      });
      setGisReady(true);
    };

    if (window.google?.accounts?.id) {
      initGoogleButton();
      return;
    }

    let script = document.querySelector(`script[src="${GIS_SCRIPT_SRC}"]`);
    if (!script) {
      script = document.createElement('script');
      script.src = GIS_SCRIPT_SRC;
      script.async = true;
      script.defer = true;
      document.head.appendChild(script);
    }

    const onLoad = () => initGoogleButton();
    const onError = () => setError('Unable to load Google Sign-In script.');
    script.addEventListener('load', onLoad);
    script.addEventListener('error', onError);

    return () => {
      script.removeEventListener('load', onLoad);
      script.removeEventListener('error', onError);
    };
  }, [isClientConfigured, resolvedClientId, handleCredentialResponse, mode]);

  const busy = submitting || signingInGoogle;

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-slate-100 px-4 py-8 sm:px-6 lg:px-8">
      {/* Subtle Background Ambient Glow */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -top-32 -left-32 h-96 w-96 rounded-full bg-indigo-200/50 blur-3xl"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-32 -bottom-32 h-96 w-96 rounded-full bg-sky-200/40 blur-3xl"
      />

      <div className="relative grid w-full max-w-5xl overflow-hidden rounded-3xl border border-slate-200/90 bg-white shadow-xl shadow-slate-900/5 lg:grid-cols-12">
        {/* Left Architectural Hero & Product Preview */}
        <div className="relative flex flex-col justify-between overflow-hidden bg-gradient-to-br from-slate-950 via-indigo-950 to-slate-900 p-8 text-white sm:p-10 lg:col-span-6">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -top-24 -right-24 h-72 w-72 rounded-full bg-indigo-500/20 blur-3xl"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -bottom-24 -left-24 h-72 w-72 rounded-full bg-sky-500/10 blur-3xl"
          />

          <div className="relative">
            <div className="flex items-center justify-between">
              <div className="inline-flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-lg shadow-indigo-600/30 ring-1 ring-white/15">
                  <GraduationCap className="h-5 w-5" />
                </div>
                <div>
                  <h1 className="text-lg font-bold tracking-tight text-white">CampusDrive AI</h1>
                  <p className="text-[11px] font-medium text-indigo-300">
                    Autonomous Placement Copilot
                  </p>
                </div>
              </div>
              <span className="rounded-full border border-indigo-400/30 bg-indigo-500/15 px-2.5 py-1 text-[11px] font-semibold text-indigo-200">
                Enterprise Ready
              </span>
            </div>

            <h2 className="mt-8 text-2xl font-bold leading-tight tracking-tight text-white sm:text-3xl">
              From placement PDFs to ranked priorities &amp; scheduled prep.
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-slate-300">
              Deterministic eligibility checks, AI-structured study plans, and human-approved
              Google Calendar scheduling in one unified workspace.
            </p>

            {/* Live Product Preview Card */}
            <div className="mt-7 rounded-2xl border border-white/10 bg-white/5 p-4 backdrop-blur-md">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-[11px] font-semibold tracking-wider text-indigo-300 uppercase">
                  <Sparkles className="h-3.5 w-3.5" />
                  <span>Top Recommended Focus</span>
                </div>
                <span className="rounded-full border border-emerald-400/30 bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">
                  High · 88/100
                </span>
              </div>
              <p className="mt-2 text-sm font-semibold text-white">
                Acme Tech — Software Engineer
              </p>
              <div className="mt-3 grid grid-cols-3 gap-2 text-[11px]">
                <div className="rounded-lg bg-white/5 px-2.5 py-2 text-slate-200">
                  <span className="block text-slate-400">Eligibility</span>
                  <span className="mt-0.5 inline-flex items-center gap-1 font-semibold text-emerald-300">
                    <CheckCircle2 className="h-3 w-3" /> Eligible
                  </span>
                </div>
                <div className="rounded-lg bg-white/5 px-2.5 py-2 text-slate-200">
                  <span className="block text-slate-400">Deadline</span>
                  <span className="mt-0.5 block font-semibold text-white">5 days left</span>
                </div>
                <div className="rounded-lg bg-white/5 px-2.5 py-2 text-slate-200">
                  <span className="block text-slate-400">Calendar</span>
                  <span className="mt-0.5 block font-semibold text-indigo-200">2 slots ready</span>
                </div>
              </div>
            </div>

            {/* Compact Capability Highlights */}
            <div className="mt-6 grid grid-cols-1 gap-2.5 text-xs text-slate-300">
              <div className="flex items-center gap-2.5">
                <FileText className="h-4 w-4 shrink-0 text-indigo-400" />
                <span>Automated PDF requirement &amp; cutoff extraction</span>
              </div>
              <div className="flex items-center gap-2.5">
                <CalendarCheck2 className="h-4 w-4 shrink-0 text-indigo-400" />
                <span>Human-in-the-loop Google Calendar event approval</span>
              </div>
              <div className="flex items-center gap-2.5">
                <ShieldCheck className="h-4 w-4 shrink-0 text-indigo-400" />
                <span>HttpOnly sessions, CSRF protection &amp; strict RBAC</span>
              </div>
            </div>
          </div>

          <div className="relative mt-8 flex items-center justify-between border-t border-white/10 pt-4 text-[11px] text-slate-400">
            <span>CampusDrive AI</span>
            <span>Google OAuth 2.0 · RBAC Secured</span>
          </div>
        </div>

        {/* Right Auth Form Panel */}
        <div className="flex flex-col justify-center p-8 sm:p-10 lg:col-span-6">
          <div className="mx-auto w-full max-w-sm">
            {/* Segmented Mode Tabs */}
            <div
              role="tablist"
              aria-label="Authentication mode"
              className="grid grid-cols-2 rounded-xl border border-slate-200/80 bg-slate-100/80 p-1"
            >
              <button
                type="button"
                role="tab"
                aria-selected={mode === 'login'}
                onClick={() => switchMode('login')}
                disabled={busy}
                className={`rounded-lg py-2 text-sm font-semibold transition-all ${
                  mode === 'login'
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === 'register'}
                onClick={() => switchMode('register')}
                disabled={busy}
                className={`rounded-lg py-2 text-sm font-semibold transition-all ${
                  mode === 'register'
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Create Account
              </button>
            </div>

            <div className="mt-6">
              <h3 className="text-2xl font-bold tracking-tight text-slate-900">
                {mode === 'login' ? 'Welcome back' : 'Create your account'}
              </h3>
              <p className="mt-1.5 text-sm text-slate-500">
                {mode === 'login'
                  ? 'Enter your credentials or continue with Google.'
                  : 'Register with your email or sign up with Google in one click.'}
              </p>
            </div>

            {error && (
              <div
                role="alert"
                className="mt-5 flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-sm text-rose-800"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                <span>{error}</span>
              </div>
            )}

            <form onSubmit={handleFormSubmit} className="mt-6 space-y-4">
              {mode === 'register' && (
                <div>
                  <label
                    htmlFor="auth-full-name"
                    className="block text-xs font-semibold text-slate-700"
                  >
                    Full Name
                  </label>
                  <div className="relative mt-1.5">
                    <User className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      id="auth-full-name"
                      type="text"
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="Aarav Sharma"
                      disabled={busy}
                      className="w-full rounded-xl border border-slate-300 bg-white py-2.5 pr-3.5 pl-10 text-sm text-slate-900 transition-colors placeholder:text-slate-400 hover:border-slate-400 focus:border-indigo-600 focus:ring-4 focus:ring-indigo-500/15 focus:outline-none disabled:bg-slate-50"
                    />
                  </div>
                </div>
              )}

              <div>
                <label htmlFor="auth-email" className="block text-xs font-semibold text-slate-700">
                  Email Address
                </label>
                <div className="relative mt-1.5">
                  <Mail className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    id="auth-email"
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@college.edu"
                    disabled={busy}
                    className="w-full rounded-xl border border-slate-300 bg-white py-2.5 pr-3.5 pl-10 text-sm text-slate-900 transition-colors placeholder:text-slate-400 hover:border-slate-400 focus:border-indigo-600 focus:ring-4 focus:ring-indigo-500/15 focus:outline-none disabled:bg-slate-50"
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="auth-password"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Password
                </label>
                <div className="relative mt-1.5">
                  <Lock className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    id="auth-password"
                    type={showPassword ? 'text' : 'password'}
                    required
                    autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={mode === 'register' ? 'Minimum 8 characters' : 'Enter your password'}
                    disabled={busy}
                    className="w-full rounded-xl border border-slate-300 bg-white py-2.5 pr-10 pl-10 text-sm text-slate-900 transition-colors placeholder:text-slate-400 hover:border-slate-400 focus:border-indigo-600 focus:ring-4 focus:ring-indigo-500/15 focus:outline-none disabled:bg-slate-50"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="absolute top-1/2 right-3 -translate-y-1/2 rounded-md p-1 text-slate-400 transition-colors hover:text-slate-600"
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>

                {mode === 'register' && password.length > 0 && (
                  <div className="mt-2">
                    <div className="flex gap-1">
                      {[1, 2, 3, 4].map((level) => (
                        <div
                          key={level}
                          className={`h-1 flex-1 rounded-full transition-colors ${
                            passwordStrength.score >= level
                              ? passwordStrength.color
                              : 'bg-slate-200'
                          }`}
                        />
                      ))}
                    </div>
                    <p className="mt-1 text-[11px] text-slate-500">
                      Strength: <span className="font-medium text-slate-700">{passwordStrength.label}</span>{' '}
                      · Use 8+ characters with letters &amp; numbers
                    </p>
                  </div>
                )}
              </div>

              {mode === 'register' && (
                <div>
                  <label
                    htmlFor="auth-confirm-password"
                    className="block text-xs font-semibold text-slate-700"
                  >
                    Confirm Password
                  </label>
                  <div className="relative mt-1.5">
                    <Lock className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      id="auth-confirm-password"
                      type={showPassword ? 'text' : 'password'}
                      required
                      autoComplete="new-password"
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      placeholder="Re-enter your password"
                      disabled={busy}
                      className="w-full rounded-xl border border-slate-300 bg-white py-2.5 pr-3.5 pl-10 text-sm text-slate-900 transition-colors placeholder:text-slate-400 hover:border-slate-400 focus:border-indigo-600 focus:ring-4 focus:ring-indigo-500/15 focus:outline-none disabled:bg-slate-50"
                    />
                  </div>
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm shadow-indigo-600/20 transition-all hover:bg-indigo-700 focus:ring-4 focus:ring-indigo-500/25 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <ArrowRight className="h-4 w-4" />
                )}
                <span>
                  {submitting
                    ? mode === 'register'
                      ? 'Creating account...'
                      : 'Signing in...'
                    : mode === 'register'
                      ? 'Create Account'
                      : 'Sign In'}
                </span>
              </button>
            </form>

            {/* Divider */}
            <div className="my-5 flex items-center gap-3">
              <div className="h-px flex-1 bg-slate-200" />
              <span className="text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
                or continue with
              </span>
              <div className="h-px flex-1 bg-slate-200" />
            </div>

            {/* Google Sign-In */}
            <div className="flex flex-col items-center">
              {signingInGoogle ? (
                <div className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2.5 text-sm font-medium text-slate-700">
                  <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
                  <span>Signing in with Google...</span>
                </div>
              ) : !isClientConfigured ? (
                <div className="w-full rounded-xl border border-amber-200 bg-amber-50 p-3 text-center text-xs text-amber-800">
                  Google Sign-In is not configured. Set{' '}
                  <code className="font-mono">VITE_GOOGLE_CLIENT_ID</code> to enable Google login.
                </div>
              ) : (
                <>
                  <div
                    ref={buttonContainerRef}
                    data-testid="google-signin-container"
                    className="flex min-h-[44px] w-full items-center justify-center"
                  />
                  {!gisReady && (
                    <p className="mt-2 text-xs text-slate-400">Loading Google Sign-In...</p>
                  )}
                </>
              )}
            </div>

            <div className="mt-6 flex items-start gap-2.5 rounded-xl border border-slate-200/70 bg-slate-50 p-3 text-xs text-slate-600">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
              <p>
                Verified Google accounts are registered automatically on first sign-in. Access
                roles are assigned securely by the backend.
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
