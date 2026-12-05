import { Menu, User } from 'lucide-react';
import { APP_TITLE } from '../routes/navigationConfig';

function Header({ pageTitle, onOpenMobileMenu }) {
  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white">
      <div className="flex h-16 items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={onOpenMobileMenu}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 hover:border-fuchsia-200 hover:bg-fuchsia-50 hover:text-fuchsia-700 lg:hidden"
            aria-label="Open navigation menu"
          >
            <Menu className="h-5 w-5" aria-hidden="true" />
          </button>

          <div className="min-w-0">
            <p className="truncate text-xs font-semibold tracking-wide text-fuchsia-700 uppercase">
              {APP_TITLE}
            </p>
            <h1 className="truncate text-lg font-semibold text-slate-900 sm:text-xl">
              {pageTitle}
            </h1>
          </div>
        </div>

        {/* User / profile placeholder */}
        <div className="flex shrink-0 items-center gap-3">
          <div
            className="flex items-center gap-2.5 rounded-full border border-fuchsia-200 bg-fuchsia-50/70 py-1.5 pr-3.5 pl-2"
            aria-label="User profile placeholder"
          >
            <span className="flex h-7 w-7 items-center justify-center rounded-full bg-fuchsia-700 text-white">
              <User className="h-4 w-4" aria-hidden="true" />
            </span>
            <div className="hidden text-left sm:block">
              <p className="text-xs font-semibold leading-tight text-slate-800">
                Admin Profile
              </p>
              <p className="text-[11px] leading-tight text-fuchsia-700">
                Phase 1 Placeholder
              </p>
            </div>
          </div>
        </div>
      </div>
    </header>
  );
}

export default Header;
