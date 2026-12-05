import {
  CalendarRange,
  Database,
  History,
  LayoutDashboard,
  ShieldCheck,
  Users,
} from 'lucide-react';

export const APP_TITLE = 'Smart Roster Management System';

export const NAVIGATION_ITEMS = [
  {
    path: '/',
    label: 'Dashboard',
    title: 'Dashboard',
    description: 'Overview and quick navigation for Smart Roster Management System modules.',
    icon: LayoutDashboard,
    end: true,
  },
  {
    path: '/roster-management',
    label: 'Roster Management',
    title: 'Roster Management',
    description: 'Create, review, update, and manage monthly schedules and roster entries.',
    icon: CalendarRange,
  },
  {
    path: '/roster-validation',
    label: 'Roster Validation',
    title: 'Roster Validation',
    description: 'Run daily and monthly eligibility checks and review schedule conflicts.',
    icon: ShieldCheck,
  },
  {
    path: '/employees',
    label: 'Employees',
    title: 'Employees',
    description: 'Manage employee profiles, availability rules, leaves, and process assignments.',
    icon: Users,
  },
  {
    path: '/masters',
    label: 'Masters',
    title: 'Masters',
    description: 'Configure brands, operational processes, staffing targets, and holiday calendars.',
    icon: Database,
  },
  {
    path: '/audit-history',
    label: 'Audit History',
    title: 'Audit History',
    description: 'Inspect CREATE, UPDATE, and DELETE change logs across roster versions.',
    icon: History,
  },
];

export function getPageMetaByPath(pathname) {
  return (
    NAVIGATION_ITEMS.find((item) =>
      item.end ? pathname === item.path : pathname.startsWith(item.path)
    ) || NAVIGATION_ITEMS[0]
  );
}
