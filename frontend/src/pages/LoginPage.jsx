import { useEffect, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CalendarCheck2,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Lock,
  ShieldCheck,
  UserCheck,
} from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { APP_TITLE } from '../routes/navigationConfig';
import { API_BASE_URL } from '../services/api';
import { fetchDemoCredentials } from '../services/authService';
import { parseRosterApiError } from '../services/rosterService';

function LoginPage() {
  const { isAuthenticated, isChecking, signIn } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);
  const [demoCreds, setDemoCreds] = useState(null);
  const [demoCredsError, setDemoCredsError] = useState(false);
  const [credRetryCount, setCredRetryCount] = useState(0);

  const targetDestination =
    location.state?.from?.pathname
      ? `${location.state.from.pathname}${location.state.from.search || ''}`
      : '/dashboard';

  useEffect(() => {
    document.title = `Operations Manager Login | ${APP_TITLE}`;
  }, []);

  useEffect(() => {
    let ignore = false;
    const controller = new AbortController();

    fetchDemoCredentials({ signal: controller.signal })
      .then((res) => {
        if (!ignore) {
          setDemoCreds(res);
          setDemoCredsError(false);
        }
      })
      .catch((err) => {
        if (!ignore && err?.code !== 'ERR_CANCELED') {
          setDemoCredsError(true);
        }
      });

    return () => {
      ignore = true;
      controller.abort();
    };
  }, [credRetryCount]);

  if (isChecking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F4F7FB] p-4">
        <div className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-white px-6 py-5 text-sm font-medium text-slate-700 shadow-sm">
          <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
          <span>Verifying Operations Manager session...</span>
        </div>
      </div>
    );
  }

  if (isAuthenticated) {
    return <Navigate to={targetDestination} replace />;
  }

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (submitting) {
      return;
    }
    const trimmedUser = username.trim();
    if (!trimmedUser || !password) {
      setErrorMsg('Please enter both Username and Password.');
      return;
    }

    setErrorMsg(null);
    setSubmitting(true);
    try {
      await signIn({ username: trimmedUser, password });
      navigate(targetDestination, { replace: true });
    } catch (error) {
      const parsed = parseRosterApiError(error, {
        fallbackMessages: {
          401: 'Invalid Operations Manager username or password.',
          422: 'Please provide valid username and password values.',
        },
      });
      setErrorMsg(parsed.message);
      setSubmitting(false);
    }
  };

  const handleFillDemoCredentials = () => {
    if (!demoCreds) {
      return;
    }
    setUsername(demoCreds.username || '');
    setPassword(demoCreds.password || '');
    setErrorMsg(null);
  };

  return (
    <div className="flex min-h-screen flex-col bg-[#F4F7FB] text-slate-900">
      <div className="h-1 w-full bg-gradient-to-r from-blue-600 via-sky-500 to-indigo-600" />

      <div className="mx-auto flex w-full max-w-[1100px] flex-1 flex-col justify-center px-4 py-8 sm:px-6">
        <div className="mb-6 flex items-center justify-between">
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 shadow-2xs transition hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Back to Home Guide</span>
          </Link>
        </div>

        <div className="grid grid-cols-1 overflow-hidden rounded-3xl border border-slate-200/90 bg-white shadow-xl lg:grid-cols-12">
          {/* Left Panel: Info + Fixed Backend Demo Credentials */}
          <div className="flex flex-col justify-between bg-gradient-to-br from-[#0B162C] via-[#132957] to-[#1D4ED8] p-7 text-white lg:col-span-5 lg:p-8">
            <div className="space-y-4">
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white/15 text-white ring-1 ring-white/25">
                  <CalendarCheck2 className="h-5 w-5" aria-hidden="true" />
                </div>
                <div>
                  <p className="font-display text-base font-bold tracking-tight text-white">
                    Smart Roster
                  </p>
                  <p className="text-[11px] font-semibold tracking-wider text-sky-200 uppercase">
                    Operations Portal
                  </p>
                </div>
              </div>

              <div className="space-y-2 pt-2">
                <span className="inline-flex items-center gap-1.5 rounded-full border border-sky-300/35 bg-sky-400/15 px-3 py-0.5 text-[11px] font-bold tracking-wide text-sky-200 uppercase">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Operations Manager Access
                </span>
                <h1 className="font-display text-2xl font-bold leading-snug text-white">
                  Sign in to Open the Operations Dashboard
                </h1>
                <p className="text-sm leading-relaxed text-slate-200">
                  Dashboard analytics, monthly roster generation, shift approvals, and workforce management are protected for the authorized Operations Manager role.
                </p>
              </div>
            </div>

            {/* Displayed Credentials Box */}
            <div className="mt-6 rounded-2xl border border-white/20 bg-white/10 p-4 backdrop-blur-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 text-xs font-bold tracking-wide text-sky-200 uppercase">
                  <KeyRound className="h-3.5 w-3.5" />
                  Operations Manager Credentials
                </span>
                {demoCreds ? (
                  <button
                    type="button"
                    onClick={handleFillDemoCredentials}
                    className="cursor-pointer rounded-lg border border-sky-200/40 bg-white/15 px-2.5 py-1 text-[11px] font-bold text-white transition hover:bg-white/25"
                  >
                    Fill Credentials
                  </button>
                ) : null}
              </div>

              {demoCreds ? (
                <div className="mt-3 space-y-2 text-xs">
                  <div className="flex items-center justify-between rounded-lg bg-slate-950/35 px-3 py-2">
                    <span className="text-slate-300">Role</span>
                    <span className="font-semibold text-emerald-300">
                      {demoCreds.role}
                    </span>
                  </div>
                  <div className="flex items-center justify-between rounded-lg bg-slate-950/35 px-3 py-2">
                    <span className="text-slate-300">Username</span>
                    <code className="font-mono font-bold text-white">
                      {demoCreds.username}
                    </code>
                  </div>
                  <div className="flex items-center justify-between rounded-lg bg-slate-950/35 px-3 py-2">
                    <span className="text-slate-300">Password</span>
                    <code className="font-mono font-bold text-sky-200">
                      {demoCreds.password}
                    </code>
                  </div>
                </div>
              ) : demoCredsError ? (
                <div className="mt-2.5 space-y-2.5">
                  <p className="text-xs leading-relaxed text-amber-200">
                    Unable to load credentials from backend API (
                    <code className="font-mono text-amber-100">
                      {API_BASE_URL}
                    </code>
                    ). Confirm{' '}
                    {API_BASE_URL.includes('127.0.0.1') ||
                    API_BASE_URL.includes('localhost')
                      ? 'VITE_API_BASE_URL is set on Vercel and the local backend is running'
                      : 'the Render backend has finished waking up (~50s on free tier) and CORS_ORIGINS includes this frontend URL'}
                    .
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      setDemoCredsError(false);
                      setCredRetryCount((prev) => prev + 1);
                    }}
                    className="cursor-pointer rounded-lg border border-amber-200/40 bg-white/15 px-3 py-1.5 text-[11px] font-bold text-white transition hover:bg-white/25"
                  >
                    Retry Backend Connection
                  </button>
                </div>
              ) : (
                <div className="mt-3 flex items-center gap-2 text-xs text-slate-200">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  <span>Loading configured credentials...</span>
                </div>
              )}
            </div>
          </div>

          {/* Right Panel: Sign-In Form */}
          <div className="p-7 sm:p-10 lg:col-span-7">
            <div className="mx-auto max-w-md space-y-6">
              <div>
                <div className="inline-flex h-11 w-11 items-center justify-center rounded-2xl border border-blue-200 bg-blue-50 text-blue-600">
                  <UserCheck className="h-5 w-5" />
                </div>
                <h2 className="mt-4 font-display text-2xl font-bold text-slate-900">
                  Operations Manager Sign In
                </h2>
                <p className="mt-1 text-sm text-slate-600">
                  Enter the fixed backend Operations Manager username and password shown alongside to continue.
                </p>
              </div>

              {errorMsg ? (
                <div
                  role="alert"
                  className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                  <p>{errorMsg}</p>
                </div>
              ) : null}

              <form onSubmit={handleSubmit} className="space-y-4" noValidate>
                <div className="space-y-1.5">
                  <label
                    htmlFor="ops-login-username"
                    className="block text-xs font-bold tracking-wide text-slate-700 uppercase"
                  >
                    Username
                  </label>
                  <input
                    id="ops-login-username"
                    type="text"
                    autoComplete="username"
                    placeholder="Enter Operations Manager username"
                    value={username}
                    onChange={(event) => {
                      setUsername(event.target.value);
                      setErrorMsg(null);
                    }}
                    disabled={submitting}
                    className="h-11 w-full rounded-xl border border-slate-300 bg-white px-3.5 text-sm text-slate-900 shadow-2xs transition outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50"
                  />
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor="ops-login-password"
                    className="block text-xs font-bold tracking-wide text-slate-700 uppercase"
                  >
                    Password
                  </label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      id="ops-login-password"
                      type={showPassword ? 'text' : 'password'}
                      autoComplete="current-password"
                      placeholder="Enter password"
                      value={password}
                      onChange={(event) => {
                        setPassword(event.target.value);
                        setErrorMsg(null);
                      }}
                      disabled={submitting}
                      className="h-11 w-full rounded-xl border border-slate-300 bg-white pr-11 pl-10 text-sm text-slate-900 shadow-2xs transition outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((prev) => !prev)}
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                      className="absolute top-1/2 right-2.5 inline-flex h-8 w-8 -translate-y-1/2 cursor-pointer items-center justify-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                    >
                      {showPassword ? (
                        <EyeOff className="h-4 w-4" />
                      ) : (
                        <Eye className="h-4 w-4" />
                      )}
                    </button>
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex h-11 w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-5 text-sm font-bold text-white shadow-sm transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      <span>Signing In...</span>
                    </>
                  ) : (
                    <>
                      <span>Sign In &amp; Open Dashboard</span>
                      <ArrowRight className="h-4 w-4" />
                    </>
                  )}
                </button>
              </form>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default LoginPage;
