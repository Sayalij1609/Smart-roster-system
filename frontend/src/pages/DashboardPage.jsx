import { ArrowRight, CalendarCheck2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { APP_TITLE, NAVIGATION_ITEMS } from '../routes/navigationConfig';

function DashboardPage() {
  const moduleLinks = NAVIGATION_ITEMS.filter((item) => item.path !== '/');

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      {/* Welcome card */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 sm:p-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="max-w-3xl space-y-2.5">
            <span className="inline-flex items-center gap-2 rounded-full border border-fuchsia-200 bg-fuchsia-50 px-3 py-1 text-xs font-semibold text-fuchsia-800">
              <CalendarCheck2 className="h-3.5 w-3.5 text-fuchsia-700" aria-hidden="true" />
              Frontend Phase 1 Shell
            </span>

            <h2 className="text-2xl font-semibold tracking-tight text-slate-900">
              Welcome to {APP_TITLE}
            </h2>

            <p className="text-sm leading-relaxed text-slate-600 sm:text-base">
              Use the navigation menu to move between system modules. This Phase 1
              foundation establishes the responsive admin workspace, client-side routing,
              and API configuration for upcoming feature integrations.
            </p>
          </div>
        </div>
      </section>

      {/* Module directory (pure navigation only — no fabricated metrics) */}
      <section aria-label="Available modules" className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold tracking-wide text-slate-700 uppercase">
            Workspace Modules
          </h3>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {moduleLinks.map((item) => {
            const Icon = item.icon;
            return (
              <Link
                key={item.path}
                to={item.path}
                className="group flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 transition-colors hover:border-fuchsia-300 hover:bg-fuchsia-50/30"
              >
                <div className="space-y-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-fuchsia-200 bg-fuchsia-50 text-fuchsia-700">
                    <Icon className="h-5 w-5" aria-hidden="true" />
                  </div>
                  <div className="space-y-1">
                    <h4 className="text-base font-semibold text-slate-900 group-hover:text-fuchsia-800">
                      {item.label}
                    </h4>
                    <p className="text-sm leading-relaxed text-slate-600">
                      {item.description}
                    </p>
                  </div>
                </div>

                <div className="mt-4 flex items-center gap-1.5 text-xs font-semibold text-fuchsia-700">
                  <span>Open module</span>
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </div>
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}

export default DashboardPage;
