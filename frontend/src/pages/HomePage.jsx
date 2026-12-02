import { Link } from 'react-router-dom';
import { LockKeyhole } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

const currentYear = new Date().getFullYear();
const dashboards = {
  employee: '/employee/dashboard',
  technician: '/technician/dashboard',
  admin: '/admin/dashboard',
};

// Public landing page introducing the Smart Helpdesk platform with links to /login and /register.
export const HomePage = () => {
  const { user, loading } = useAuth();
  const accessPath = user ? dashboards[user.role] ?? '/dashboard' : loading ? '/dashboard' : '/login';
  const accessLabel = user ? 'Open Dashboard' : loading ? 'Open Helpdesk' : 'Sign in to Helpdesk';

  return (
    <div className="relative isolate flex min-h-dvh flex-col bg-white text-neutral-950">
      <div
        aria-hidden="true"
        className="editorial-grid pointer-events-none absolute inset-y-0 left-0 -z-10 hidden w-1/2 bg-neutral-950 lg:block"
      />
      <header className="grid sm:grid-cols-[1fr_auto] lg:grid-cols-2">
        <div className="flex items-center gap-3 bg-neutral-950 px-6 pt-7 text-white sm:px-10 lg:bg-transparent lg:px-12 lg:pt-12 xl:px-16 xl:pt-16">
          <img src="/logo.png" alt="" width="28" height="28" className="size-7 shrink-0 object-contain invert" />
          <span className="font-mono text-xs font-bold tracking-[0.16em] uppercase">Smart Helpdesk</span>
        </div>
        <div className="hidden items-center justify-end sm:flex sm:bg-neutral-950 sm:pt-7 sm:pr-10 lg:bg-transparent lg:px-12 lg:pt-8 xl:px-16">
          <Link
            to={accessPath}
            className="inline-flex min-h-11 items-center border border-white/30 px-4 font-mono text-xs font-semibold tracking-wider text-white uppercase transition-colors hover:bg-white/10 focus-visible:outline-white lg:border-neutral-200 lg:text-neutral-950 lg:hover:bg-neutral-100 lg:focus-visible:outline-neutral-950"
          >
            {user ? 'Dashboard' : loading ? 'Helpdesk' : 'Sign in'}
          </Link>
        </div>
      </header>

      <main className="grid flex-1 grid-rows-[auto_1fr] lg:grid-cols-2 lg:grid-rows-1">
        <section
          aria-labelledby="helpdesk-title"
          className="relative isolate bg-neutral-950 px-6 pt-10 pb-12 text-white sm:px-10 sm:pt-14 sm:pb-16 lg:bg-transparent lg:px-12 lg:pt-14 xl:px-16"
        >
          <div aria-hidden="true" className="editorial-grid pointer-events-none absolute inset-0 -z-10 lg:hidden" />
          <div className="max-w-xl">
            <h1
              id="helpdesk-title"
              className="text-[clamp(2.5rem,5.7vw,4.5rem)] leading-none font-black tracking-[-0.055em] uppercase lg:text-[clamp(2.75rem,4.55vw,5rem)]"
            >
              IT Support,<br />
              Simplified.
            </h1>
            <p className="mt-6 inline-flex items-center gap-2.5 text-sm text-neutral-300 sm:mt-7">
              <LockKeyhole className="size-4 shrink-0" aria-hidden="true" />
              Authorized users only
            </p>
          </div>
        </section>

        <div className="grid place-items-center px-6 py-10 sm:px-10 lg:px-12 xl:px-16">
          <div className="w-full max-w-[26rem] border-y border-neutral-200 py-6 sm:py-8">
            <Link
              to={accessPath}
              className="inline-flex min-h-13 w-full items-center justify-center bg-black px-5 py-3 text-center font-mono text-sm font-semibold tracking-wider text-white uppercase transition-colors hover:bg-neutral-800 active:bg-neutral-700"
            >
              {accessLabel}
            </Link>
          </div>
        </div>
      </main>

      <footer className="grid lg:grid-cols-2">
        <div className="bg-neutral-950 px-6 text-neutral-300 sm:px-10 lg:bg-transparent lg:px-12 xl:px-16">
          <div className="border-t border-white/15 py-5 font-mono text-xs sm:py-6 lg:py-8 xl:pb-12">
            © {currentYear} Smart IT Helpdesk
          </div>
        </div>
      </footer>
    </div>
  );
};
