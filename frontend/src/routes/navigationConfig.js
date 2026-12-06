import {
  Award,
  Briefcase,
  Building2,
  CalendarClock,
  CalendarDays,
  CalendarOff,
  CalendarRange,
  ClipboardList,
  Database,
  GitBranch,
  HeartHandshake,
  History,
  Layers,
  LayoutDashboard,
  Settings2,
  ShieldCheck,
  Users,
} from 'lucide-react';

export const APP_TITLE = 'Smart Roster Management System';

export const NAVIGATION_SECTIONS = [
  {
    id: 'operations',
    label: 'Operations',
    items: [
      {
        id: 'dashboard',
        path: '/',
        label: 'Dashboard',
        title: 'Operations Dashboard',
        description:
          'Monitor monthly roster coverage, required staffing, and process breakdowns.',
        icon: LayoutDashboard,
        end: true,
      },
      {
        id: 'roster-planning',
        label: 'Roster Planning',
        title: 'Roster Planning',
        description:
          'Manage monthly schedules, validation runs, and change audit history.',
        icon: CalendarRange,
        children: [
          {
            id: 'roster-management',
            to: '/roster-management',
            pathname: '/roster-management',
            label: 'Roster Management',
            title: 'Roster Management',
            description:
              'Create Draft rosters, inspect previews, and edit schedule entries.',
            icon: ClipboardList,
          },
          {
            id: 'roster-validation',
            to: '/roster-validation',
            pathname: '/roster-validation',
            label: 'Roster Validation',
            title: 'Roster Validation',
            description:
              'Execute daily & monthly eligibility validation and inspect conflicts.',
            icon: ShieldCheck,
          },
          {
            id: 'audit-history',
            to: '/audit-history',
            pathname: '/audit-history',
            label: 'Audit History',
            title: 'Audit History',
            description:
              'Review historical CREATE, UPDATE, and DELETE roster entry snapshots.',
            icon: History,
          },
        ],
      },
    ],
  },
  {
    id: 'workforce',
    label: 'Workforce',
    items: [
      {
        id: 'workforce-module',
        label: 'Employees & Time Off',
        title: 'Workforce & Availability',
        description:
          'Manage employee directory records, availability rules, leaves, and comp-offs.',
        icon: Users,
        basePath: '/employees',
        defaultTo: '/employees?tab=directory',
        children: [
          {
            id: 'emp-directory',
            to: '/employees?tab=directory',
            pathname: '/employees',
            tab: 'directory',
            defaultTab: true,
            label: 'Employees Directory',
            title: 'Employees Directory',
            description:
              'Maintain employee profiles, pod memberships, and active status.',
            icon: Users,
          },
          {
            id: 'emp-availability',
            to: '/employees?tab=availability',
            pathname: '/employees',
            tab: 'availability',
            label: 'Availability & Weekly Offs',
            title: 'Availability & Weekly Offs',
            description:
              'Configure recurring Available vs Weekly Off rules across weekdays.',
            icon: CalendarClock,
          },
          {
            id: 'emp-preferences',
            to: '/employees?tab=preferences',
            pathname: '/employees',
            tab: 'preferences',
            label: 'Preferences',
            title: 'Scheduling Preferences',
            description:
              'Set preferred processes, rest days, and consecutive streak targets.',
            icon: HeartHandshake,
          },
          {
            id: 'emp-leaves',
            to: '/employees?tab=leaves',
            pathname: '/employees',
            tab: 'leaves',
            label: 'Leave Management',
            title: 'Leave Management',
            description:
              'Track employee leave windows and approval status exclusions.',
            icon: CalendarOff,
          },
          {
            id: 'emp-comp-offs',
            to: '/employees?tab=comp-offs',
            pathname: '/employees',
            tab: 'comp-offs',
            label: 'Comp-Offs',
            title: 'Comp-Off Management',
            description:
              'Manage earned compensatory offs and approved off-date exclusions.',
            icon: Award,
          },
        ],
      },
    ],
  },
  {
    id: 'configuration',
    label: 'Configuration',
    items: [
      {
        id: 'masters-module',
        label: 'Master & Setup',
        title: 'Master & Operational Setup',
        description:
          'Configure brands, processes, pods, assignments, holiday calendars, and staffing rules.',
        icon: Database,
        basePath: '/masters',
        defaultTo: '/masters?tab=brands',
        children: [
          {
            id: 'master-brands',
            to: '/masters?tab=brands',
            pathname: '/masters',
            tab: 'brands',
            defaultTab: true,
            label: 'Brands',
            title: 'Brands Master',
            description:
              'Manage client brands linked to operational processes and holiday calendars.',
            icon: Building2,
          },
          {
            id: 'master-processes',
            to: '/masters?tab=processes',
            pathname: '/masters',
            tab: 'processes',
            label: 'Processes',
            title: 'Processes Master',
            description:
              'Configure service queues and operational processes per brand.',
            icon: GitBranch,
          },
          {
            id: 'master-pods',
            to: '/masters?tab=pods',
            pathname: '/masters',
            tab: 'pods',
            label: 'Pods',
            title: 'Pods Master',
            description:
              'Organize employees into operational team pods.',
            icon: Layers,
          },
          {
            id: 'master-assignments',
            to: '/masters?tab=assignments',
            pathname: '/masters',
            tab: 'assignments',
            label: 'Employee Assignments',
            title: 'Employee Assignments',
            description:
              'Link employees to client brands and processes across effective dates.',
            icon: Briefcase,
          },
          {
            id: 'master-holidays',
            to: '/masters?tab=holidays',
            pathname: '/masters',
            tab: 'holidays',
            label: 'Public Holidays',
            title: 'Public Holidays & Calendars',
            description:
              'Maintain holiday calendars, dates, and effective brand assignments.',
            icon: CalendarDays,
          },
          {
            id: 'master-process-rules',
            to: '/masters?tab=process-rules',
            pathname: '/masters',
            tab: 'process-rules',
            label: 'Staffing Rules',
            title: 'Process Staffing Rules',
            description:
              'Define operational weekdays and minimum staffing targets per process.',
            icon: Settings2,
          },
        ],
      },
    ],
  },
];

export const NAVIGATION_ITEMS = NAVIGATION_SECTIONS.flatMap((section) =>
  section.items.flatMap((item) => (item.children ? item.children : [item]))
);

export function isSubNavItemActive(subItem, pathname, search = '') {
  if (pathname !== subItem.pathname) {
    return false;
  }
  if (!subItem.tab) {
    return true;
  }
  const currentTab = new URLSearchParams(search).get('tab');
  if (!currentTab) {
    return Boolean(subItem.defaultTab);
  }
  return currentTab === subItem.tab;
}

export function getPageMetaByLocation(pathname, search = '') {
  for (const section of NAVIGATION_SECTIONS) {
    for (const item of section.items) {
      if (item.children) {
        const matchedChild = item.children.find((child) =>
          isSubNavItemActive(child, pathname, search)
        );
        if (matchedChild) {
          return {
            section: section.label,
            groupTitle: item.label,
            title: matchedChild.title,
            description: matchedChild.description,
          };
        }
      } else if (item.end ? pathname === item.path : pathname.startsWith(item.path)) {
        return {
          section: section.label,
          groupTitle: null,
          title: item.title,
          description: item.description,
        };
      }
    }
  }

  const root = NAVIGATION_SECTIONS[0].items[0];
  return {
    section: NAVIGATION_SECTIONS[0].label,
    groupTitle: null,
    title: root.title,
    description: root.description,
  };
}

export function getPageMetaByPath(pathname) {
  return getPageMetaByLocation(pathname, '');
}
