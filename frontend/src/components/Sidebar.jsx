import { useEffect } from 'react';
import { NavLink } from 'react-router-dom';
import {
  CalendarCheck2,
  PanelLeftClose,
  PanelLeftOpen,
  X,
} from 'lucide-react';
import { NAVIGATION_ITEMS } from '../routes/navigationConfig';

function Sidebar({
  mobileOpen,
  onCloseMobile,
  collapsed,
  onToggleCollapse,
}) {
  useEffect(() => {
    if (!mobileOpen) {
      return undefined;
    }
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        onCloseMobile();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [mobileOpen, onCloseMobile]);

  const navLinkClass = ({ isActive }) =>
    [
      'group flex items-center gap-3 rounded-lg border px-3 py-2.5 text-sm font-medium transition-colors',
      collapsed ? 'lg:justify-center lg:px-2.5' : '',
      isActive
        ? 'border-fuchsia-200 bg-fuchsia-50 text-fuchsia-800'
        : 'border-transparent text-slate-600 hover:bg-fuchsia-50/60 hover:text-fuchsia-800',
    ].join(' ');

  return (
    <>
      {/* Mobile backdrop */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-950/35 lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      {/* Sidebar panel (drawer on mobile/tablet, persistent collapsible rail on desktop) */}
      <aside
        aria-label="Primary navigation"
        className={[
          'fixed inset-y-0 left-0 z-50 flex flex-col border-r border-slate-200 bg-white transition-all duration-200',
          'lg:static lg:z-auto lg:translate-x-0',
          mobileOpen ? 'translate-x-0 w-64 shadow-lg lg:shadow-none' : '-translate-x-full w-64',
          collapsed ? 'lg:w-20' : 'lg:w-64',
        ].join(' ')}
      >
        {/* Brand header inside sidebar */}
        <div
          className={[
            'flex h-16 shrink-0 items-center border-b border-slate-200 px-4',
            collapsed ? 'lg:justify-center lg:px-2' : 'justify-between',
          ].join(' ')}
        >
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-fuchsia-700 text-white">
              <CalendarCheck2 className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className={collapsed ? 'min-w-0 lg:hidden' : 'min-w-0'}>
              <p className="truncate text-sm font-semibold tracking-tight text-slate-900">
                Smart Roster
              </p>
              <p className="truncate text-xs font-medium text-fuchsia-700">
                Admin Console
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onCloseMobile}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-fuchsia-50 hover:text-fuchsia-700 lg:hidden"
            aria-label="Close navigation menu"
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        {/* Navigation links */}
        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
          {NAVIGATION_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.path}
                to={item.path}
                end={Boolean(item.end)}
                onClick={onCloseMobile}
                title={collapsed ? item.label : undefined}
                className={navLinkClass}
              >
                {({ isActive }) => (
                  <>
                    <Icon
                      className={[
                        'h-5 w-5 shrink-0',
                        isActive
                          ? 'text-fuchsia-700'
                          : 'text-slate-400 group-hover:text-fuchsia-700',
                      ].join(' ')}
                      aria-hidden="true"
                    />
                    <span
                      className={[
                        'truncate',
                        collapsed ? 'lg:hidden' : '',
                      ].join(' ')}
                    >
                      {item.label}
                    </span>
                  </>
                )}
              </NavLink>
            );
          })}
        </nav>

        {/* Footer collapse toggle on desktop */}
        <div className="hidden border-t border-slate-200 p-3 lg:block">
          <button
            type="button"
            onClick={onToggleCollapse}
            className={[
              'flex w-full items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-600 transition-colors hover:border-fuchsia-200 hover:bg-fuchsia-50 hover:text-fuchsia-800',
              collapsed ? 'justify-center px-2' : 'justify-between',
            ].join(' ')}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {!collapsed && <span>Collapse sidebar</span>}
            {collapsed ? (
              <PanelLeftOpen className="h-4 w-4 shrink-0 text-fuchsia-700" aria-hidden="true" />
            ) : (
              <PanelLeftClose className="h-4 w-4 shrink-0 text-slate-500" aria-hidden="true" />
            )}
          </button>
        </div>
      </aside>
    </>
  );
}

export default Sidebar;
