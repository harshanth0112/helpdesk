import { Link } from 'react-router-dom';
import { ArrowRight, ArrowUpRight, Check, ClipboardList, LockKeyhole, MessageSquareText } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

const dashboards = {
  employee: '/employee/dashboard',
  technician: '/technician/dashboard',
  admin: '/admin/dashboard',
};
const currentYear = new Date().getFullYear();

const steps = [
  ['01', 'Tell us what happened', 'Create a ticket with the details your IT team needs to get started.'],
  ['02', 'Follow the progress', 'See updates and keep the conversation in one place.'],
  ['03', 'Get back to work', 'Know when your issue is resolved and what was done.'],
];

export const HomePage = () => {
  const { user, loading } = useAuth();
  const accessPath = user ? dashboards[user.role] ?? '/dashboard' : loading ? '/dashboard' : '/login';
  const accessLabel = user ? 'Go to dashboard' : loading ? 'Open helpdesk' : 'Sign in to helpdesk';

  return (
    <div className="home-page min-h-dvh bg-[#f6f5f2] text-neutral-950">
      <a href="#main-content" className="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-50 focus:bg-white focus:px-4 focus:py-3">
        Skip to content
      </a>

      <header className="relative z-10 flex items-center justify-between gap-4 border-b border-neutral-200 bg-[#f6f5f2] px-5 py-4 sm:px-8 lg:px-12">
        <Link to="/" aria-label="Smart Helpdesk home" className="inline-flex min-h-11 items-center gap-3">
          <span className="grid size-10 place-items-center bg-neutral-950">
            <img src="/logo.png" alt="" width="25" height="25" className="size-6 object-contain invert" />
          </span>
          <span className="font-mono text-[11px] leading-tight font-bold tracking-[0.13em] uppercase sm:text-xs">
            Smart<br />Helpdesk
          </span>
        </Link>
        <nav aria-label="Main navigation" className="flex items-center gap-3 sm:gap-7">
          <a href="#how-it-works" className="hidden min-h-11 items-center font-mono text-xs font-semibold tracking-wide text-neutral-600 uppercase hover:text-neutral-950 sm:inline-flex">
            How it works
          </a>
          <Link to={accessPath} className="inline-flex min-h-11 items-center gap-2 border border-neutral-950 px-3 font-mono text-[11px] font-semibold tracking-wide uppercase hover:bg-neutral-950 hover:text-white sm:px-5 sm:text-xs">
            {user ? 'Dashboard' : loading ? 'Helpdesk' : 'Sign in'}
            <ArrowUpRight className="size-4" aria-hidden="true" />
          </Link>
        </nav>
      </header>

      <main id="main-content">
        <div className="grid lg:min-h-[min(720px,calc(100dvh-82px))] lg:grid-cols-[minmax(0,1.08fr)_minmax(0,.92fr)]">
          <section aria-labelledby="home-title" className="editorial-grid relative flex flex-col justify-between overflow-hidden bg-neutral-950 px-5 pt-12 pb-10 text-white sm:px-8 sm:pt-16 sm:pb-12 lg:px-12 lg:pt-20 lg:pb-14">
            <div className="relative z-10 max-w-[700px] animate-fade-in">
              <p className="mb-8 flex items-center gap-3 font-mono text-[11px] font-semibold tracking-[0.18em] text-neutral-400 uppercase">
                <span className="h-px w-7 bg-white/50" aria-hidden="true" />
                Workplace IT support
              </p>
              <h1 id="home-title" className="max-w-[11ch] text-[clamp(3.3rem,8.5vw,7.5rem)] leading-[.91] font-black tracking-[-0.07em] uppercase">
                Help is<br /><span className="text-neutral-400">on its way.</span>
              </h1>
              <p className="mt-8 max-w-md text-base leading-relaxed text-neutral-300 sm:text-lg">
                One place to raise an IT issue, follow its progress, and get the answers you need to keep moving.
              </p>
              <div className="mt-9 flex flex-col gap-3 sm:flex-row sm:items-center">
                <Link to={accessPath} className="inline-flex min-h-14 items-center justify-between gap-6 bg-white px-5 font-mono text-xs font-bold tracking-[0.08em] text-neutral-950 uppercase hover:bg-neutral-200 sm:min-w-56">
                  {accessLabel}
                  <ArrowRight className="size-5" aria-hidden="true" />
                </Link>
                {!user && !loading && (
                  <Link to="/register" className="inline-flex min-h-14 items-center justify-center border border-white/40 px-5 font-mono text-xs font-bold tracking-[0.08em] text-white uppercase hover:border-white hover:bg-white/10">
                    Create an account
                  </Link>
                )}
              </div>
            </div>
            <div className="relative z-10 mt-16 flex items-center gap-2 border-t border-white/20 pt-6 font-mono text-[11px] tracking-[0.08em] text-neutral-400 uppercase">
              <LockKeyhole className="size-4" aria-hidden="true" />
              Secure workspace for your team
            </div>
          </section>

          <section aria-labelledby="process-title" className="flex flex-col justify-center px-5 py-12 sm:px-8 sm:py-16 lg:px-[clamp(2.5rem,5vw,6rem)]">
            <div className="mx-auto w-full max-w-xl">
              <p className="font-mono text-[11px] font-bold tracking-[0.18em] text-neutral-500 uppercase">A simpler support process</p>
              <h2 id="process-title" className="mt-4 max-w-md text-[clamp(2.25rem,4vw,4rem)] leading-[1.04] font-bold tracking-[-0.055em]">
                Your request, from start to solved.
              </h2>
              <div className="mt-8 border-t border-neutral-300">
                {steps.map(([number, title, description]) => (
                  <div key={number} className="grid grid-cols-[2.5rem_1fr] gap-3 border-b border-neutral-300 py-5 sm:grid-cols-[3rem_1fr] sm:gap-5">
                    <span className="pt-1 font-mono text-xs font-bold text-neutral-500">{number}</span>
                    <div>
                      <h3 className="text-lg font-bold tracking-tight">{title}</h3>
                      <p className="mt-1 max-w-sm text-sm leading-relaxed text-neutral-600">{description}</p>
                    </div>
                  </div>
                ))}
              </div>
              <a href="#how-it-works" className="mt-7 inline-flex min-h-11 items-center gap-2 font-mono text-xs font-bold tracking-wide uppercase underline underline-offset-4 hover:text-neutral-600">
                Explore the helpdesk <ArrowRight className="size-4" aria-hidden="true" />
              </a>
            </div>
          </section>
        </div>

        <section id="how-it-works" aria-labelledby="features-title" className="border-t border-neutral-200 bg-white px-5 py-14 sm:px-8 sm:py-20 lg:px-12">
          <div className="mx-auto max-w-7xl">
            <div className="flex flex-col justify-between gap-4 border-b border-neutral-200 pb-8 sm:flex-row sm:items-end">
              <div>
                <p className="font-mono text-[11px] font-bold tracking-[0.18em] text-neutral-500 uppercase">Built for the whole team</p>
                <h2 id="features-title" className="mt-3 text-[clamp(2rem,4vw,3.5rem)] leading-tight font-bold tracking-[-0.055em]">Everything in one place.</h2>
              </div>
              <p className="max-w-sm text-sm leading-relaxed text-neutral-600">From your first request to the final update, everyone has a clear view of what happens next.</p>
            </div>
            <div className="grid gap-px bg-neutral-200 md:grid-cols-3">
              <article className="bg-white py-8 md:pr-8">
                <ClipboardList className="size-7" strokeWidth={1.6} aria-hidden="true" />
                <h3 className="mt-6 text-lg font-bold">Organized requests</h3>
                <p className="mt-2 max-w-xs text-sm leading-relaxed text-neutral-600">Submit issues with the right details and find your tickets whenever you need them.</p>
              </article>
              <article className="bg-white py-8 md:px-8">
                <MessageSquareText className="size-7" strokeWidth={1.6} aria-hidden="true" />
                <h3 className="mt-6 text-lg font-bold">Clear updates</h3>
                <p className="mt-2 max-w-xs text-sm leading-relaxed text-neutral-600">Keep track of status changes and conversations in a shared place.</p>
              </article>
              <article className="bg-white py-8 md:pl-8">
                <Check className="size-7" strokeWidth={1.6} aria-hidden="true" />
                <h3 className="mt-6 text-lg font-bold">Accountable resolution</h3>
                <p className="mt-2 max-w-xs text-sm leading-relaxed text-neutral-600">See when work is complete, with a history your team can refer back to.</p>
              </article>
            </div>
          </div>
        </section>
      </main>

      <footer className="flex flex-col justify-between gap-3 bg-neutral-950 px-5 py-7 font-mono text-[11px] tracking-wide text-neutral-400 uppercase sm:flex-row sm:px-8 lg:px-12">
        <span>© {currentYear} Smart IT Helpdesk</span>
        <span>Support, made clear.</span>
      </footer>
    </div>
  );
};
