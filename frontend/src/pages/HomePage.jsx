import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BookOpen,
  CalendarCheck2,
  CalendarClock,
  CalendarPlus,
  CheckCircle2,
  ClipboardCheck,
  Compass,
  Database,
  Download,
  HeartHandshake,
  LayoutDashboard,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Users,
} from 'lucide-react';
import AlgorithmFlowDiagram from '../components/home/AlgorithmFlowDiagram';
import BeginnerGuideSection from '../components/home/BeginnerGuideSection';
import SystemGuideSections from '../components/home/SystemGuideSections';
import { APP_TITLE } from '../routes/navigationConfig';
import { listRosters } from '../services/rosterService';

const CURRENT_YEAR = new Date().getFullYear();

const WORKFLOW_PHASES = [
  {
    id: 'setup',
    badge: 'Phase 1',
    title: 'Organization & Team Setup',
    subtitle: 'Set up client brands, service queues, team members, and staffing rules.',
    steps: [
      {
        number: 1,
        title: 'Add Brands, Pods & Processes',
        detail:
          'Define client accounts, employee team pods, and operational service queues. Add new brands, pods, or queues anytime.',
        to: '/masters?tab=brands',
        cta: 'Open Master Setup',
        icon: Database,
      },
      {
        number: 2,
        title: 'Set Process Staffing Rules',
        detail:
          'Select operating weekdays (Sun–Sat), effective date windows, and minimum daily headcount targets for each queue.',
        to: '/masters?tab=process-rules',
        cta: 'Configure Staffing Rules',
        icon: ShieldCheck,
      },
      {
        number: 3,
        title: 'Create Employees & Assignments',
        detail:
          'Maintain active employees and connect each teammate to the Brand and Process queues they are trained to work.',
        to: '/masters?tab=assignments',
        cta: 'Manage Assignments',
        icon: Users,
      },
      {
        number: 4,
        title: 'Set Weekly Offs, Holidays & Preferences',
        detail:
          'Configure repeating weekly rest schedules, public holiday calendars, and individual employee scheduling preferences.',
        to: '/employees?tab=availability',
        cta: 'Set Availability',
        icon: CalendarClock,
      },
    ],
  },
  {
    id: 'generate',
    badge: 'Phase 2',
    title: 'Create & Auto-Generate a Monthly Roster',
    subtitle: 'Build a fair, balanced schedule for the entire month in seconds.',
    steps: [
      {
        number: 1,
        title: 'Create a Draft Roster',
        detail:
          'Open Roster Management, click "Create Draft Roster", pick the target Month and Year, and create a new editable schedule.',
        to: '/roster-management',
        cta: 'Go to Roster Management',
        icon: CalendarPlus,
      },
      {
        number: 2,
        title: 'Compare Strategies (Optional)',
        detail:
          'Simulate Baseline Fairness, Fair Rotating Weekly Offs, and Preference-Weighted plans side-by-side before committing.',
        to: '/roster-management',
        cta: 'Compare Plans',
        icon: Compass,
      },
      {
        number: 3,
        title: 'Preview & Configure Generator',
        detail:
          'Click "Auto-Generate Roster" on an empty Draft, pick your weekly-off strategy, toggle preference weights, and optionally set default shift times.',
        to: '/roster-management',
        cta: 'Open Auto-Generator',
        icon: Sparkles,
      },
      {
        number: 4,
        title: 'Generate & Save Monthly Shifts',
        detail:
          'Commit all calculated Working assignments safely in one action with complete audit trail snapshots.',
        to: '/roster-management',
        cta: 'Review Entries',
        icon: CheckCircle2,
      },
    ],
  },
  {
    id: 'validate',
    badge: 'Phase 3',
    title: 'Validate, Approve & Distribute',
    subtitle: 'Verify quality, obtain lead sign-offs, and export final team schedules.',
    steps: [
      {
        number: 1,
        title: 'Fine-Tune Shifts & Backups',
        detail:
          'Inspect coverage gaps with "Find Backups", check workload balance in "Equity Report", or add shifts manually with ranked candidates.',
        to: '/roster-management',
        cta: 'Manage Shifts',
        icon: RefreshCw,
      },
      {
        number: 2,
        title: 'Validate & Read Plain-Language AI Advice',
        detail:
          'Run Daily or Monthly Validation and inspect easy-to-understand explanations with recommended replacement staff.',
        to: '/roster-validation',
        cta: 'Open Validation',
        icon: ShieldCheck,
      },
      {
        number: 3,
        title: 'Pod Lead -> Ops Manager Approval',
        detail:
          'Route Draft rosters through Pod Lead and Operations Manager sign-off before publishing live to your team.',
        to: '/roster-management',
        cta: 'Approval Workflow',
        icon: ClipboardCheck,
      },
      {
        number: 4,
        title: 'Export CSV, Excel or Google Sheets',
        detail:
          'Download formatted schedules for operations and payroll teams, and inspect historical changes in Audit History.',
        to: '/audit-history',
        cta: 'View Audit Trail',
        icon: Download,
      },
    ],
  },
];

const CAPABILITY_HIGHLIGHTS = [
  {
    title: 'Fair Workload Distribution',
    description:
      'Balances monthly shifts, consecutive working streaks, weekend rest rotation, and cross-trained queue coverage.',
    badge: 'Scheduling',
    style: 'border-blue-200 bg-blue-50 text-blue-700',
  },
  {
    title: 'Preference-Aware Planning',
    description:
      'Honors preferred processes, rest days, and streak preferences whenever daily minimum headcount allows.',
    badge: 'Workforce Care',
    style: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  },
  {
    title: 'Automated Leave Handling',
    description:
      'Approved leaves, comp-offs, and availability changes automatically flag impacted shifts and surface ranked backups.',
    badge: 'Automation',
    style: 'border-sky-200 bg-sky-50 text-sky-700',
  },
  {
    title: 'Plain-Language AI Insights',
    description:
      'Explains schedule coverage, balance, and rule conflicts in clear everyday language with actionable next steps.',
    badge: 'AI Insights',
    style: 'border-indigo-200 bg-indigo-50 text-indigo-700',
  },
];

function HomePage() {
  const [selectedPhaseId, setSelectedPhaseId] = useState('generate');
  const [workspaceStats, setWorkspaceStats] = useState(null);

  useEffect(() => {
    document.title = `Home & System Guide | ${APP_TITLE}`;
  }, []);

  useEffect(() => {
    let ignore = false;
    const controller = new AbortController();

    listRosters({ page: 1, page_size: 200 }, { signal: controller.signal })
      .then((res) => {
        if (ignore) {
          return;
        }
        const list = res?.rosters || [];
        const drafts = list.filter((r) => r.roster_status === 'Draft').length;
        const publishedOrFinal = list.filter(
          (r) => r.roster_status === 'Published' || r.roster_status === 'Finalised'
        ).length;
        setWorkspaceStats({
          total: list.length,
          drafts,
          publishedOrFinal,
          latestRosterId: list[0]?.roster_id || null,
        });
      })
      .catch(() => {
        // Non-blocking snapshot; keep page clean if backend is offline
      });

    return () => {
      ignore = true;
      controller.abort();
    };
  }, []);

  const currentPhase =
    WORKFLOW_PHASES.find((phase) => phase.id === selectedPhaseId) ||
    WORKFLOW_PHASES[0];

  return (
    <div className="min-h-screen bg-[#F4F7FB] text-slate-900">
      {/* Standalone Top Header Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/95 shadow-[0_1px_3px_0_rgba(15,23,42,0.04)] backdrop-blur-md">
        <div className="h-0.5 w-full bg-gradient-to-r from-blue-600 via-sky-500 to-indigo-600" />
        <div className="mx-auto flex h-[68px] max-w-[1360px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-600 via-indigo-600 to-cyan-500 text-white shadow-xs">
              <CalendarCheck2 className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <p className="font-display text-sm font-bold tracking-tight text-slate-900 sm:text-base">
                Smart Roster
              </p>
              <p className="text-[11px] font-semibold text-blue-600">
                Workforce Scheduling Platform
              </p>
            </div>
          </div>

          <nav
            aria-label="Home page sections"
            className="hidden items-center gap-1 rounded-xl border border-slate-200 bg-slate-50/90 p-1 lg:flex"
          >
            <a
              href="#overview"
              className="rounded-lg px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-white hover:text-blue-700"
            >
              Overview
            </a>
            <a
              href="#first-time-guide"
              className="rounded-lg px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-white hover:text-blue-700"
            >
              First-Time Guide
            </a>
            <a
              href="#how-to-generate"
              className="rounded-lg px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-white hover:text-blue-700"
            >
              How to Generate
            </a>
            <a
              href="#capabilities"
              className="rounded-lg px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-white hover:text-blue-700"
            >
              Capabilities
            </a>
            <a
              href="#lifecycle"
              className="rounded-lg px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-white hover:text-blue-700"
            >
              Lifecycle
            </a>
            <a
              href="#algorithm-flow"
              className="rounded-lg px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-white hover:text-blue-700"
            >
              Algorithm Flow
            </a>
          </nav>

          <div className="flex items-center gap-2.5">
            <Link
              to="/roster-management"
              className="hidden h-9 items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 text-xs font-semibold text-slate-700 transition hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 sm:inline-flex"
            >
              <Sparkles className="h-3.5 w-3.5 text-blue-600" />
              <span>Roster Management</span>
            </Link>
            <Link
              to="/dashboard"
              className="inline-flex h-9 items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-xs font-bold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 sm:text-sm"
            >
              <LayoutDashboard className="h-4 w-4" />
              <span>Open Dashboard</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1360px] space-y-7 px-4 py-7 sm:px-6 lg:px-8 lg:py-9">
        {/* Hero Showcase */}
        <section
          id="overview"
          className="scroll-mt-20 relative overflow-hidden rounded-2xl border border-slate-200/90 bg-gradient-to-br from-[#0B162C] via-[#132957] to-[#1D4ED8] p-6 text-white shadow-lg sm:p-8 lg:p-9"
        >
          <div className="relative z-10 flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
            <div className="max-w-2xl space-y-3.5">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-sky-300/30 bg-sky-400/15 px-3 py-1 text-[11px] font-bold tracking-wide text-sky-200 uppercase">
                <BookOpen className="h-3.5 w-3.5" />
                Workforce Scheduling Guide &amp; Platform Overview
              </span>
              <h1 className="font-display text-2xl font-bold tracking-tight text-white sm:text-[32px] sm:leading-[1.2]">
                Fair, Conflict-Free Monthly Rosters — Automated &amp; Easy to Manage
              </h1>
              <p className="text-sm leading-relaxed text-slate-200 sm:text-[15.5px]">
                Smart Roster unifies team profiles, service queue minimums, weekly rest schedules, leaves, and staff preferences into balanced monthly work plans—complete with plain-language AI insights, two-tier approvals, and spreadsheet exports.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <Link
                  to="/dashboard"
                  className="inline-flex h-10 items-center gap-2 rounded-xl bg-white px-5 text-sm font-bold text-blue-950 shadow-sm transition hover:bg-sky-50"
                >
                  <LayoutDashboard className="h-4 w-4 text-blue-600" />
                  <span>Open Dashboard</span>
                  <ArrowRight className="h-4 w-4" />
                </Link>
                <Link
                  to="/roster-management"
                  className="inline-flex h-10 items-center gap-2 rounded-xl border border-white/25 bg-white/10 px-4 text-sm font-semibold text-white backdrop-blur-xs transition hover:bg-white/20"
                >
                  <Sparkles className="h-4 w-4 text-sky-200" />
                  <span>Create &amp; Generate Roster</span>
                </Link>
                <Link
                  to="/roster-validation"
                  className="inline-flex h-10 items-center gap-2 rounded-xl border border-emerald-300/35 bg-emerald-500/20 px-4 text-sm font-semibold text-emerald-100 transition hover:bg-emerald-500/30"
                >
                  <ShieldCheck className="h-4 w-4 text-emerald-300" />
                  <span>Validate &amp; AI Diagnose</span>
                </Link>
              </div>
            </div>

            {/* Clean Live Workspace Summary */}
            <div className="grid shrink-0 grid-cols-2 gap-3 rounded-2xl border border-white/15 bg-white/10 p-4 backdrop-blur-xs sm:min-w-[280px]">
              <div className="rounded-xl bg-white/10 p-3.5">
                <span className="block text-[11px] font-bold uppercase tracking-wider text-sky-200">
                  Total Rosters
                </span>
                <span className="mt-1 block text-xl font-bold text-white tabular-nums">
                  {workspaceStats ? workspaceStats.total : '—'}
                </span>
              </div>
              <div className="rounded-xl bg-white/10 p-3.5">
                <span className="block text-[11px] font-bold uppercase tracking-wider text-amber-200">
                  Open Drafts
                </span>
                <span className="mt-1 block text-xl font-bold text-white tabular-nums">
                  {workspaceStats ? workspaceStats.drafts : '—'}
                </span>
              </div>
              <div className="rounded-xl bg-white/10 p-3.5">
                <span className="block text-[11px] font-bold uppercase tracking-wider text-emerald-200">
                  Published / Final
                </span>
                <span className="mt-1 block text-xl font-bold text-white tabular-nums">
                  {workspaceStats ? workspaceStats.publishedOrFinal : '—'}
                </span>
              </div>
              <div className="rounded-xl bg-white/10 p-3.5">
                <span className="block text-[11px] font-bold uppercase tracking-wider text-indigo-200">
                  AI Advisor
                </span>
                <span className="mt-1 block text-sm font-bold text-white">
                  Active
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* 4 Core Pillars */}
        <section className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
          {CAPABILITY_HIGHLIGHTS.map((card) => (
            <div
              key={card.title}
              className="rounded-2xl border border-slate-200/90 bg-white p-5 shadow-xs transition hover:border-blue-200 hover:shadow-sm"
            >
              <span
                className={`inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${card.style}`}
              >
                {card.badge}
              </span>
              <h2 className="mt-3 text-base font-bold text-slate-900">
                {card.title}
              </h2>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-600 sm:text-[13px]">
                {card.description}
              </p>
            </div>
          ))}
        </section>

        {/* First-Time Beginner Guide: Where to Add Data, Click & Understand */}
        <BeginnerGuideSection />

        {/* Step-by-Step User Handbook */}
        <section
          id="how-to-generate"
          className="scroll-mt-20 space-y-5 rounded-2xl border border-slate-200/90 bg-white p-5 shadow-xs sm:p-6"
        >
          <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
            <div>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-blue-700 uppercase">
                <HeartHandshake className="h-3.5 w-3.5 text-blue-600" />
                Step-by-Step Guide
              </span>
              <h2 className="mt-2 font-display text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">
                How to Create &amp; Generate Monthly Rosters
              </h2>
              <p className="mt-1 max-w-2xl text-sm text-slate-600">
                Follow these 3 stages from team configuration through one-click monthly scheduling, validation, approvals, and export.
              </p>
            </div>

            <div className="flex flex-wrap gap-2">
              {WORKFLOW_PHASES.map((phase) => {
                const active = phase.id === currentPhase.id;
                return (
                  <button
                    key={phase.id}
                    type="button"
                    onClick={() => setSelectedPhaseId(phase.id)}
                    className={`cursor-pointer rounded-xl border px-3.5 py-1.5 text-xs font-semibold transition ${
                      active
                        ? 'border-blue-600 bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-2xs'
                        : 'border-slate-200 bg-slate-50 text-slate-700 hover:border-blue-200 hover:bg-blue-50'
                    }`}
                  >
                    {phase.badge}:{' '}
                    {phase.id === 'setup'
                      ? 'Team Setup'
                      : phase.id === 'generate'
                        ? 'Create & Generate'
                        : 'Validate & Publish'}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:p-5">
            <div className="mb-4">
              <h3 className="text-base font-bold text-slate-900">
                {currentPhase.badge} — {currentPhase.title}
              </h3>
              <p className="mt-0.5 text-xs text-slate-600 sm:text-[13px]">
                {currentPhase.subtitle}
              </p>
            </div>

            <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
              {currentPhase.steps.map((step) => {
                const StepIcon = step.icon;
                return (
                  <div
                    key={`${currentPhase.id}-${step.number}`}
                    className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4 shadow-2xs transition hover:border-blue-200"
                  >
                    <div>
                      <div className="flex items-start justify-between gap-2.5">
                        <div className="flex items-center gap-2.5">
                          <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-gradient-to-r from-blue-600 to-indigo-600 text-xs font-bold text-white">
                            {step.number}
                          </span>
                          <h4 className="text-sm font-bold text-slate-900">
                            {step.title}
                          </h4>
                        </div>
                        <StepIcon className="h-4.5 w-4.5 shrink-0 text-blue-600" />
                      </div>
                      <p className="mt-2.5 text-xs leading-relaxed text-slate-600 sm:text-[13px]">
                        {step.detail}
                      </p>
                    </div>

                    <div className="mt-3 border-t border-slate-100 pt-2.5">
                      <Link
                        to={step.to}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-blue-700 hover:text-indigo-700 hover:underline"
                      >
                        <span>{step.cta}</span>
                        <ArrowRight className="h-3.5 w-3.5" />
                      </Link>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="rounded-xl border border-indigo-200 bg-gradient-to-r from-indigo-50/75 via-blue-50/55 to-sky-50/55 p-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-0.5">
                <p className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-indigo-900">
                  <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
                  Plain-Language AI Roster Summary
                </p>
                <p className="text-xs leading-relaxed text-slate-700 sm:text-[13px]">
                  Click <strong>AI Explain Roster</strong> on the Dashboard or <strong>AI Analysis</strong> in Roster Management anytime to view coverage health, workload fairness, gaps, and clear next actions.
                </p>
              </div>
              <Link
                to={
                  workspaceStats?.latestRosterId
                    ? `/roster-management?roster_id=${workspaceStats.latestRosterId}`
                    : '/roster-management'
                }
                className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-xs font-semibold text-white shadow-xs hover:from-blue-700 hover:to-indigo-700"
              >
                <span>Open Latest Roster</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>
        </section>

        {/* Workspace Capabilities, Lifecycle & Exports */}
        <SystemGuideSections />

        {/* Interactive Scheduling & Generation Algorithm Flow */}
        <AlgorithmFlowDiagram />

        {/* Call-to-Action Card */}
        <section className="flex flex-col items-start justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs sm:flex-row sm:items-center sm:p-6">
          <div>
            <h2 className="font-display text-base font-bold text-slate-900 sm:text-lg">
              Ready to plan or review this month&apos;s schedules?
            </h2>
            <p className="mt-0.5 text-xs text-slate-600 sm:text-sm">
              Launch the Operations Dashboard for live staffing analytics or open Roster Management to generate a monthly schedule.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              to="/roster-management"
              className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-blue-200 bg-blue-50 px-4 text-xs font-semibold text-blue-800 transition hover:bg-blue-100 sm:text-sm"
            >
              <span>Manage &amp; Generate</span>
            </Link>
            <Link
              to="/dashboard"
              className="inline-flex h-9 items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-xs font-bold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 sm:text-sm"
            >
              <LayoutDashboard className="h-4 w-4" />
              <span>Open Dashboard</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </section>
      </main>

      {/* Enterprise Site Footer */}
      <footer className="mt-8 border-t border-slate-800 bg-gradient-to-b from-[#0B162C] to-[#0F1E3E] text-slate-300">
        <div className="mx-auto max-w-[1360px] px-4 py-10 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 gap-8 md:grid-cols-2 lg:grid-cols-12">
            {/* Brand Summary */}
            <div className="space-y-3 lg:col-span-4">
              <div className="flex items-center gap-3">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 via-indigo-500 to-cyan-400 text-white shadow-sm">
                  <CalendarCheck2 className="h-5 w-5" aria-hidden="true" />
                </div>
                <div>
                  <p className="font-display text-base font-bold tracking-tight text-white">
                    Smart Roster
                  </p>
                  <p className="text-[11px] font-semibold tracking-wider text-sky-300 uppercase">
                    Workforce Scheduling Platform
                  </p>
                </div>
              </div>
              <p className="max-w-sm text-xs leading-relaxed text-slate-300 sm:text-[13px]">
                Automated monthly workforce planning, rule-checked shift validation, two-tier approvals, and fair weekly-off management for operations teams.
              </p>
              <div className="pt-1">
                <Link
                  to="/dashboard"
                  className="inline-flex h-9 items-center gap-2 rounded-xl bg-white/10 px-4 text-xs font-semibold text-white ring-1 ring-white/20 transition hover:bg-white/20"
                >
                  <LayoutDashboard className="h-3.5 w-3.5 text-sky-300" />
                  <span>Launch Dashboard</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>

            {/* Operations Links */}
            <div className="space-y-3 lg:col-span-3">
              <h3 className="text-xs font-bold tracking-wider text-sky-300 uppercase">
                Operations
              </h3>
              <ul className="space-y-2 text-xs sm:text-[13px]">
                <li>
                  <Link to="/dashboard" className="transition hover:text-white">
                    Operations Dashboard
                  </Link>
                </li>
                <li>
                  <Link to="/roster-management" className="transition hover:text-white">
                    Roster Management &amp; Generation
                  </Link>
                </li>
                <li>
                  <Link to="/roster-validation" className="transition hover:text-white">
                    Validation &amp; AI Diagnostics
                  </Link>
                </li>
                <li>
                  <Link to="/audit-history" className="transition hover:text-white">
                    Audit History
                  </Link>
                </li>
              </ul>
            </div>

            {/* Workforce & Master Setup */}
            <div className="space-y-3 lg:col-span-3">
              <h3 className="text-xs font-bold tracking-wider text-emerald-300 uppercase">
                Workforce &amp; Setup
              </h3>
              <ul className="space-y-2 text-xs sm:text-[13px]">
                <li>
                  <Link to="/employees?tab=directory" className="transition hover:text-white">
                    Employees Directory
                  </Link>
                </li>
                <li>
                  <Link to="/employees?tab=availability" className="transition hover:text-white">
                    Availability &amp; Weekly Offs
                  </Link>
                </li>
                <li>
                  <Link to="/employees?tab=leaves" className="transition hover:text-white">
                    Leaves &amp; Comp-Offs
                  </Link>
                </li>
                <li>
                  <Link to="/masters?tab=process-rules" className="transition hover:text-white">
                    Master Data &amp; Staffing Rules
                  </Link>
                </li>
              </ul>
            </div>

            {/* Guide Anchors */}
            <div className="space-y-3 lg:col-span-2">
              <h3 className="text-xs font-bold tracking-wider text-amber-300 uppercase">
                Documentation
              </h3>
              <ul className="space-y-2 text-xs sm:text-[13px]">
                <li>
                  <a href="#overview" className="transition hover:text-white">
                    Overview
                  </a>
                </li>
                <li>
                  <a href="#first-time-guide" className="transition hover:text-white">
                    First-Time Guide
                  </a>
                </li>
                <li>
                  <a href="#how-to-generate" className="transition hover:text-white">
                    How to Generate
                  </a>
                </li>
                <li>
                  <a href="#capabilities" className="transition hover:text-white">
                    Capabilities
                  </a>
                </li>
                <li>
                  <a href="#lifecycle" className="transition hover:text-white">
                    Lifecycle &amp; Rules
                  </a>
                </li>
                <li>
                  <a href="#algorithm-flow" className="transition hover:text-white">
                    Algorithm Flow
                  </a>
                </li>
              </ul>
            </div>
          </div>

          <div className="mt-8 flex flex-col items-start justify-between gap-3 border-t border-slate-800/90 pt-6 text-xs text-slate-400 sm:flex-row sm:items-center">
            <p>&copy; {CURRENT_YEAR} Smart Roster Management System. All rights reserved.</p>
            <p className="text-slate-400">
              Built for fair scheduling, operational compliance, and transparent team planning.
            </p>
          </div>
        </div>
      </footer>
    </div>
  );
}

export default HomePage;
