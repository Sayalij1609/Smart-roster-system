import { ChevronRight, Menu, ShieldCheck } from 'lucide-react';

function Header({ pageMeta, pageTitle, onOpenMobileMenu }) {
  const title = pageMeta?.title || pageTitle || 'Dashboard';
  const section = pageMeta?.section;
  const groupTitle = pageMeta?.groupTitle;
  const description = pageMeta?.description;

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
          <div
            className="flex items-center gap-2.5 rounded-xl border border-blue-200/80 bg-gradient-to-r from-blue-50/90 via-sky-50/80 to-indigo-50/80 py-1.5 pr-3.5 pl-2 shadow-2xs"
            aria-label="Operations workspace badge"
          >
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-blue-600 via-blue-700 to-indigo-700 text-white shadow-2xs">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            </span>
            <div className="hidden text-left sm:block">
              <p className="text-xs font-bold leading-tight text-slate-900">
                Smart Roster Admin
              </p>
              <p className="text-[11px] leading-tight font-semibold text-blue-700">
                Operations Workspace
              </p>
            </div>
          </div>
        </div>
      </div>
    </header>
  );
}

export default Header;
