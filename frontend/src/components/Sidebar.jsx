import { useEffect, useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  CalendarCheck2,
  ChevronDown,
  PanelLeftClose,
  PanelLeftOpen,
  Sparkles,
  X,
} from 'lucide-react';
import {
  isSubNavItemActive,
  NAVIGATION_SECTIONS,
} from '../routes/navigationConfig';

const SECTION_ACCENTS = {
  operations: {
    heading: 'text-sky-400',
    iconIdle: 'text-sky-400/80 group-hover:text-sky-300',
    iconActive: 'text-white',
    dot: 'bg-sky-300',
    activePill:
      'border-blue-400/40 bg-gradient-to-r from-blue-600 via-blue-600 to-indigo-600 text-white shadow-md shadow-blue-950/50',
    groupActive:
      'border-sky-400/30 bg-blue-500/15 font-semibold text-white',
    treeLine: 'border-sky-500/35',
    subActive:
      'bg-gradient-to-r from-blue-600 to-indigo-600 font-semibold text-white shadow-sm shadow-blue-950/40 ring-1 ring-sky-400/35',
    subIdle:
      'font-medium text-slate-300 hover:bg-slate-800/80 hover:text-sky-200',
    subIconIdle: 'text-sky-400/75 group-hover:text-sky-300',
  },
  workforce: {
    heading: 'text-emerald-400',
    iconIdle: 'text-emerald-400/80 group-hover:text-emerald-300',
    iconActive: 'text-white',
    dot: 'bg-emerald-300',
    activePill:
      'border-emerald-400/40 bg-gradient-to-r from-teal-600 to-emerald-600 text-white shadow-md shadow-teal-950/50',
    groupActive:
      'border-emerald-400/30 bg-emerald-500/15 font-semibold text-white',
    treeLine: 'border-emerald-500/35',
    subActive:
      'bg-gradient-to-r from-blue-600 to-teal-600 font-semibold text-white shadow-sm shadow-blue-950/40 ring-1 ring-emerald-400/35',
    subIdle:
      'font-medium text-slate-300 hover:bg-slate-800/80 hover:text-emerald-200',
    subIconIdle: 'text-emerald-400/75 group-hover:text-emerald-300',
  },
  configuration: {
    heading: 'text-amber-300',
    iconIdle: 'text-amber-300/80 group-hover:text-amber-200',
    iconActive: 'text-white',
    dot: 'bg-amber-300',
    activePill:
      'border-blue-400/40 bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-md shadow-blue-950/50',
    groupActive:
      'border-amber-400/30 bg-indigo-500/15 font-semibold text-white',
    treeLine: 'border-indigo-400/35',
    subActive:
      'bg-gradient-to-r from-blue-600 to-indigo-600 font-semibold text-white shadow-sm shadow-blue-950/40 ring-1 ring-amber-300/35',
    subIdle:
      'font-medium text-slate-300 hover:bg-slate-800/80 hover:text-amber-200',
    subIconIdle: 'text-amber-300/75 group-hover:text-amber-200',
  },
};

function Sidebar({
  mobileOpen,
  onCloseMobile,
  collapsed,
  onToggleCollapse,
}) {
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const [manualToggles, setManualToggles] = useState({});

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

  const toggleGroup = (groupId, currentExpanded) => {
    setManualToggles((prev) => ({
      ...prev,
      [groupId]: !currentExpanded,
    }));
  };

  return (
    <>
      {/* Mobile backdrop */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-950/40 backdrop-blur-[1px] lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      {/* Sidebar panel */}
      <aside
        aria-label="Primary navigation"
        className={[
          'fixed inset-y-0 left-0 z-50 flex flex-col border-r border-slate-800/90 bg-gradient-to-b from-slate-950 via-[#0B162C] to-[#0F1E3E] text-slate-200 shadow-lg transition-all duration-200',
          'lg:sticky lg:top-0 lg:z-auto lg:h-screen lg:translate-x-0 lg:shadow-none',
          mobileOpen
            ? 'w-[272px] translate-x-0 shadow-2xl lg:shadow-none'
            : 'w-[272px] -translate-x-full',
          collapsed ? 'lg:w-20' : 'lg:w-[272px]',
        ].join(' ')}
      >
        {/* Brand header inside sidebar */}
        <div
          className={[
            'flex h-[70px] shrink-0 items-center border-b border-slate-800/80 px-4',
            collapsed ? 'lg:justify-center lg:px-2' : 'justify-between',
          ].join(' ')}
        >
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 via-indigo-500 to-cyan-400 text-white shadow-md shadow-blue-600/30 ring-1 ring-white/20">
              <CalendarCheck2 className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className={collapsed ? 'min-w-0 lg:hidden' : 'min-w-0'}>
              <p className="truncate font-display text-sm font-bold tracking-tight text-white">
                Smart Roster
              </p>
              <p className="truncate bg-gradient-to-r from-sky-300 via-blue-300 to-emerald-300 bg-clip-text text-[11px] font-bold tracking-wider text-transparent uppercase">
                Operations Suite
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onCloseMobile}
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 transition hover:bg-slate-800 hover:text-sky-300 lg:hidden"
            aria-label="Close navigation menu"
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        {/* Navigation Sections & Sub-modules */}
        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
          {NAVIGATION_SECTIONS.map((section) => {
            const accent =
              SECTION_ACCENTS[section.id] || SECTION_ACCENTS.operations;

            return (
              <div key={section.id} className="space-y-1.5">
                {collapsed ? (
                  <div
                    className="mx-auto my-1 hidden h-px w-8 bg-slate-800 lg:block"
                    aria-hidden="true"
                  />
                ) : null}

                <p
                  className={[
                    'px-2.5 text-[10px] font-extrabold tracking-[0.14em] uppercase',
                    accent.heading,
                    collapsed ? 'lg:hidden' : '',
                  ].join(' ')}
                >
                  {section.label}
                </p>

                <div className="space-y-1">
                  {section.items.map((item) => {
                    const Icon = item.icon;

                    if (!item.children) {
                      return (
                        <NavLink
                          key={item.id}
                          to={item.path}
                          end={Boolean(item.end)}
                          onClick={onCloseMobile}
                          title={collapsed ? item.label : undefined}
                          className={({ isActive }) =>
                            [
                              'group flex items-center gap-3 rounded-xl border px-3 py-2.5 text-sm font-medium transition-all',
                              collapsed ? 'lg:justify-center lg:px-2.5' : '',
                              isActive
                                ? accent.activePill
                                : 'border-transparent text-slate-300 hover:bg-slate-800/75 hover:text-white',
                            ].join(' ')
                          }
                        >
                          {({ isActive }) => (
                            <>
                              <Icon
                                className={[
                                  'h-4.5 w-4.5 shrink-0 transition-colors',
                                  isActive ? accent.iconActive : accent.iconIdle,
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
                    }

                    const hasActiveChild = item.children.some((child) =>
                      isSubNavItemActive(child, pathname, search)
                    );
                    const isExpanded =
                      item.id in manualToggles
                        ? manualToggles[item.id]
                        : hasActiveChild || item.id === 'roster-planning';

                    return (
                      <div key={item.id} className="space-y-1">
                        <button
                          type="button"
                          onClick={() => {
                            if (collapsed) {
                              const target =
                                item.defaultTo || item.children[0].to;
                              navigate(target);
                              onCloseMobile();
                            } else {
                              toggleGroup(item.id, isExpanded);
                            }
                          }}
                          aria-expanded={!collapsed ? isExpanded : undefined}
                          title={collapsed ? item.label : undefined}
                          className={[
                            'group flex w-full cursor-pointer items-center justify-between gap-2.5 rounded-xl border px-3 py-2.5 text-sm font-medium transition-all',
                            collapsed ? 'lg:justify-center lg:px-2.5' : '',
                            hasActiveChild
                              ? accent.groupActive
                              : 'border-transparent text-slate-300 hover:bg-slate-800/75 hover:text-white',
                          ].join(' ')}
                        >
                          <div className="flex min-w-0 items-center gap-3">
                            <Icon
                              className={[
                                'h-4.5 w-4.5 shrink-0 transition-colors',
                                hasActiveChild
                                  ? accent.iconActive
                                  : accent.iconIdle,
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
                          </div>

                          <ChevronDown
                            className={[
                              'h-4 w-4 shrink-0 text-slate-400 transition-transform duration-200',
                              isExpanded ? 'rotate-180 text-sky-300' : '',
                              collapsed ? 'lg:hidden' : '',
                            ].join(' ')}
                            aria-hidden="true"
                          />
                        </button>

                        {isExpanded && (
                          <div
                            className={[
                              'ml-4 space-y-0.5 border-l-2 pl-3',
                              accent.treeLine,
                              collapsed ? 'lg:hidden' : '',
                            ].join(' ')}
                          >
                            {item.children.map((sub) => {
                              const SubIcon = sub.icon;
                              const active = isSubNavItemActive(
                                sub,
                                pathname,
                                search
                              );
                              return (
                                <NavLink
                                  key={sub.id}
                                  to={sub.to}
                                  onClick={onCloseMobile}
                                  className={[
                                    'group flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-[13px] transition-all',
                                    active ? accent.subActive : accent.subIdle,
                                  ].join(' ')}
                                >
                                  <div className="flex min-w-0 items-center gap-2.5">
                                    <SubIcon
                                      className={[
                                        'h-3.5 w-3.5 shrink-0 transition-colors',
                                        active
                                          ? 'text-white'
                                          : accent.subIconIdle,
                                      ].join(' ')}
                                      aria-hidden="true"
                                    />
                                    <span className="truncate">{sub.label}</span>
                                  </div>
                                  {active ? (
                                    <span
                                      className={`h-1.5 w-1.5 shrink-0 rounded-full ${accent.dot}`}
                                      aria-hidden="true"
                                    />
                                  ) : null}
                                </NavLink>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>

        {/* Footer workspace indicator & collapse toggle */}
        <div className="space-y-2 border-t border-slate-800/80 bg-slate-950/60 p-3">
          {!collapsed && (
            <div className="hidden items-center gap-2 rounded-lg border border-blue-500/25 bg-blue-500/10 px-3 py-2 text-xs text-sky-200 lg:flex">
              <Sparkles
                className="h-3.5 w-3.5 shrink-0 text-sky-400"
                aria-hidden="true"
              />
              <span className="truncate font-semibold">
                All 16 Modules Active
              </span>
            </div>
          )}

          <button
            type="button"
            onClick={onToggleCollapse}
            className={[
              'hidden w-full cursor-pointer items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/80 px-3 py-2 text-xs font-semibold text-slate-300 transition-colors hover:border-blue-500/40 hover:bg-slate-800 hover:text-sky-200 lg:flex',
              collapsed ? 'justify-center px-2' : 'justify-between',
            ].join(' ')}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {!collapsed && <span>Collapse sidebar</span>}
            {collapsed ? (
              <PanelLeftOpen
                className="h-4 w-4 shrink-0 text-sky-400"
                aria-hidden="true"
              />
            ) : (
              <PanelLeftClose
                className="h-4 w-4 shrink-0 text-slate-400"
                aria-hidden="true"
              />
            )}
          </button>
        </div>
      </aside>
    </>
  );
}

export default Sidebar;
