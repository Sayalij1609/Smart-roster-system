import { useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import Header from '../components/Header';
import Sidebar from '../components/Sidebar';
import { APP_TITLE, getPageMetaByLocation } from '../routes/navigationConfig';

function DashboardLayout() {
  const { pathname, search } = useLocation();
  const [mobileMenuPath, setMobileMenuPath] = useState(null);
  const [collapsed, setCollapsed] = useState(false);

  const mobileOpen = mobileMenuPath === pathname;
  const pageMeta = getPageMetaByLocation(pathname, search);

  useEffect(() => {
    document.title = `${pageMeta.title} | ${APP_TITLE}`;
  }, [pageMeta.title]);

  return (
    <div className="flex min-h-screen bg-[#F4F7FB] text-slate-900">
      <Sidebar
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileMenuPath(null)}
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((prev) => !prev)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <Header
          pageMeta={pageMeta}
          onOpenMobileMenu={() => setMobileMenuPath(pathname)}
        />

        <main className="mx-auto w-full max-w-[1440px] flex-1 p-4 sm:p-6 lg:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export default DashboardLayout;
