import { Clock } from 'lucide-react';

function PlaceholderPage({ title, description, icon: Icon }) {
  return (
    <section className="mx-auto max-w-4xl">
      <div className="rounded-xl border border-slate-200 bg-white p-6 sm:p-8">
        <div className="flex flex-col gap-5 sm:flex-row sm:items-start">
          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-fuchsia-200 bg-fuchsia-50 text-fuchsia-700">
            <Icon className="h-6 w-6" aria-hidden="true" />
          </div>

          <div className="min-w-0 flex-1 space-y-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="text-xl font-semibold text-slate-900">{title}</h2>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-fuchsia-200 bg-fuchsia-50 px-2.5 py-0.5 text-xs font-medium text-fuchsia-800">
                <Clock className="h-3.5 w-3.5 text-fuchsia-700" aria-hidden="true" />
                Upcoming Phase
              </span>
            </div>

            <p className="text-sm leading-relaxed text-slate-600">{description}</p>

            <div className="rounded-lg border border-fuchsia-100 bg-fuchsia-50/40 px-4 py-3 text-sm text-slate-700">
              This module will be implemented in a later phase and connected to the
              FastAPI roster backend endpoints once that phase is built.
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export default PlaceholderPage;
