import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  Bell,
  CheckCheck,
  ChevronRight,
  Home,
  Info,
  LogOut,
  Menu,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import {
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from '../services/rosterService';

function Header({ pageMeta, pageTitle, onOpenMobileMenu }) {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const title = pageMeta?.title || pageTitle || 'Dashboard';
  const section = pageMeta?.section;
  const groupTitle = pageMeta?.groupTitle;
  const description = pageMeta?.description;

  const [bellOpen, setBellOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [notifications, setNotifications] = useState([]);
  const [loadingNotifs, setLoadingNotifs] = useState(false);
  const popoverRef = useRef(null);

  const loadNotifications = useCallback(async () => {
    setLoadingNotifs(true);
    try {
      const data = await listNotifications({ limit: 20 });
      setUnreadCount(Number(data?.unread_count ?? 0));
      setNotifications(data?.items || []);
    } catch {
      // ignore transient polling failure in header
    } finally {
      setLoadingNotifs(false);
    }
  }, []);

  useEffect(() => {
    let ignore = false;
    const fetchInitial = () => {
      listNotifications({ limit: 20 })
        .then((data) => {
          if (!ignore) {
            setUnreadCount(Number(data?.unread_count ?? 0));
            setNotifications(data?.items || []);
          }
        })
        .catch(() => {
          // ignore transient polling failure in header
        });
    };
    fetchInitial();
    const timer = window.setInterval(fetchInitial, 45000);
    return () => {
      ignore = true;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    if (!bellOpen) {
      return undefined;
    }
    const handleClickOutside = (event) => {
      if (popoverRef.current && !popoverRef.current.contains(event.target)) {
        setBellOpen(false);
      }
    };
    const handleEsc = (event) => {
      if (event.key === 'Escape') {
        setBellOpen(false);
      }
    };
    window.addEventListener('mousedown', handleClickOutside);
    window.addEventListener('keydown', handleEsc);
    return () => {
      window.removeEventListener('mousedown', handleClickOutside);
      window.removeEventListener('keydown', handleEsc);
    };
  }, [bellOpen]);

  const handleMarkRead = async (id) => {
    try {
      await markNotificationRead(id);
      await loadNotifications();
    } catch {
      // ignore
    }
  };

  const handleMarkAll = async () => {
    try {
      await markAllNotificationsRead();
      await loadNotifications();
    } catch {
      // ignore
    }
  };

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/95 backdrop-blur-md shadow-[0_1px_3px_0_rgba(15,23,42,0.04)]">
      <div className="h-0.5 w-full bg-gradient-to-r from-blue-600 via-sky-500 to-indigo-600" />
      <div className="mx-auto flex h-[68px] max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <div className="flex min-w-0 items-center gap-3.5">
          <button
            type="button"
            onClick={onOpenMobileMenu}
            className="inline-flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 transition hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 lg:hidden"
            aria-label="Open navigation menu"
          >
            <Menu className="h-5 w-5" aria-hidden="true" />
          </button>

          <div className="min-w-0">
            {section ? (
              <div className="flex items-center gap-1 text-[11px] font-bold tracking-wider uppercase">
                <span className="text-blue-600">{section}</span>
                {groupTitle ? (
                  <>
                    <ChevronRight
                      className="h-3 w-3 text-sky-400"
                      aria-hidden="true"
                    />
                    <span className="truncate text-indigo-600">{groupTitle}</span>
                  </>
                ) : null}
              </div>
            ) : null}

            <div className="flex items-baseline gap-3">
              <h1 className="truncate bg-gradient-to-r from-slate-900 via-blue-900 to-indigo-800 bg-clip-text text-lg font-bold tracking-tight text-transparent sm:text-xl">
                {title}
              </h1>
              {description ? (
                <p className="hidden truncate text-xs font-medium text-slate-500 xl:block">
                  {description}
                </p>
              ) : null}
            </div>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-3">
          <Link
            to="/"
            title="Return to Home & System Guide"
            className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-700 transition hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
          >
            <Home className="h-3.5 w-3.5 text-blue-600" aria-hidden="true" />
            <span className="hidden sm:inline">Home Guide</span>
          </Link>

          <div className="relative" ref={popoverRef}>
            <button
              type="button"
              onClick={() => {
                const next = !bellOpen;
                setBellOpen(next);
                if (next) {
                  loadNotifications();
                }
              }}
              aria-label="Published roster notifications"
              className="relative inline-flex h-9 w-9 cursor-pointer items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 transition hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
            >
              <Bell className="h-4.5 w-4.5" aria-hidden="true" />
              {unreadCount > 0 ? (
                <span className="absolute -top-1.5 -right-1.5 inline-flex min-w-[18px] items-center justify-center rounded-full bg-rose-600 px-1 text-[10px] font-bold text-white shadow-2xs tabular-nums">
                  {unreadCount > 99 ? '99+' : unreadCount}
                </span>
              ) : null}
            </button>

            {bellOpen ? (
              <div
                role="region"
                aria-label="Notification feed"
                className="absolute right-0 z-50 mt-2 w-80 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl sm:w-96"
              >
                <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50/80 px-4 py-3">
                  <div>
                    <p className="text-xs font-bold text-slate-900">
                      Roster Notifications ({unreadCount} unread)
                    </p>
                    <p className="text-[11px] text-slate-500">
                      Published schedule changes, conflicts &amp; approvals
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={loadNotifications}
                      disabled={loadingNotifs}
                      title="Refresh notifications"
                      className="inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 hover:bg-slate-100"
                    >
                      <RefreshCw
                        className={`h-3.5 w-3.5 ${loadingNotifs ? 'animate-spin' : ''}`}
                      />
                    </button>
                    {unreadCount > 0 ? (
                      <button
                        type="button"
                        onClick={handleMarkAll}
                        className="inline-flex h-7 cursor-pointer items-center gap-1 rounded-lg border border-blue-200 bg-blue-50 px-2 text-[11px] font-semibold text-blue-700 hover:bg-blue-100"
                      >
                        <CheckCheck className="h-3 w-3" />
                        Read all
                      </button>
                    ) : null}
                  </div>
                </div>

                <div className="max-h-80 divide-y divide-slate-100 overflow-y-auto">
                  {notifications.length === 0 ? (
                    <div className="px-4 py-8 text-center text-xs text-slate-500">
                      No roster notifications yet. Alerts appear here whenever published rosters change or approval decisions are logged.
                    </div>
                  ) : (
                    notifications.map((n) => {
                      const SevIcon =
                        n.severity === 'critical'
                          ? ShieldAlert
                          : n.severity === 'warning'
                            ? AlertTriangle
                            : Info;
                      const sevColor =
                        n.severity === 'critical'
                          ? 'text-rose-600'
                          : n.severity === 'warning'
                            ? 'text-amber-600'
                            : 'text-blue-600';
                      return (
                        <div
                          key={n.notification_id}
                          className={`px-4 py-3 text-xs transition ${
                            n.is_read ? 'bg-white' : 'bg-blue-50/40'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex items-start gap-2">
                              <SevIcon className={`mt-0.5 h-4 w-4 shrink-0 ${sevColor}`} />
                              <div>
                                <p className="font-semibold text-slate-900">{n.title}</p>
                                <p className="mt-0.5 leading-relaxed text-slate-600">
                                  {n.message}
                                </p>
                                <div className="mt-1.5 flex items-center gap-2 text-[11px] text-slate-400">
                                  {n.roster_id ? (
                                    <Link
                                      to="/roster-management"
                                      onClick={() => setBellOpen(false)}
                                      className="font-semibold text-blue-600 hover:underline"
                                    >
                                      View Roster #{n.roster_id}
                                    </Link>
                                  ) : null}
                                  {!n.is_read ? (
                                    <button
                                      type="button"
                                      onClick={() => handleMarkRead(n.notification_id)}
                                      className="cursor-pointer font-semibold text-slate-600 hover:text-blue-700"
                                    >
                                      Mark read
                                    </button>
                                  ) : null}
                                </div>
                              </div>
                            </div>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            ) : null}
          </div>

          <div
            className="flex items-center gap-2.5 rounded-xl border border-blue-200/80 bg-gradient-to-r from-blue-50/90 via-sky-50/80 to-indigo-50/80 py-1.5 pr-3 pl-2 shadow-2xs"
            aria-label="Operations workspace badge"
          >
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-blue-600 via-blue-700 to-indigo-700 text-white shadow-2xs">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            </span>
            <div className="hidden text-left sm:block">
              <p className="text-xs font-bold leading-tight text-slate-900">
                {user?.full_name || 'Operations Manager'}
              </p>
              <p className="text-[11px] leading-tight font-semibold text-blue-700">
                @{user?.username || 'ops_manager'}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={async () => {
              await signOut();
              navigate('/login', { replace: true });
            }}
            title="Sign out of Operations Manager session"
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-700 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700"
          >
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden md:inline">Sign Out</span>
          </button>
        </div>
      </div>
    </header>
  );
}

export default Header;
