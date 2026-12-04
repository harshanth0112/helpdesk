// Owns visibility of the floating chatbot, using authentication state from the app to decide when
// to render the launcher and window.

import React, { Suspense, lazy, useState } from 'react';
import { X } from 'lucide-react';
import { ChatbotIcon } from './ChatbotIcon';

const ChatbotWindow = lazy(() => import('./ChatbotWindow').then((m) => ({ default: m.ChatbotWindow })));

// Floating launcher button rendered by DashboardLayout that toggles ChatbotWindow open/closed.
export const ChatbotWidget = ({ navigationOpen = false }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [hasOpened, setHasOpened] = useState(false);

  const handleToggle = () => {
    setIsOpen((prev) => {
      const next = !prev;
      if (next) setHasOpened(true);
      return next;
    });
  };

  return (
    <div aria-hidden={navigationOpen || undefined} className={`fixed bottom-[calc(env(safe-area-inset-bottom)+1rem)] right-3 sm:bottom-6 sm:right-6 ${navigationOpen ? 'z-30 pointer-events-none' : 'z-50'}`}>
      {/* Expanded Chatbot Window — lazy-loaded on first open and kept mounted to preserve state & avoid duplicate fetches */}
      {hasOpened && (
        <div
          className={`mb-2 sm:mb-3 transition-all duration-300 ease-in-out transform origin-bottom-right ${
            isOpen ? 'block' : 'hidden'
          }`}
          aria-hidden={!isOpen}
        >
          <Suspense fallback={<div role="status" className="bg-white p-4 text-sm">Loading chat…</div>}>
            <ChatbotWindow onClose={() => setIsOpen(false)} />
          </Suspense>
        </div>
      )}

      {/* Floating Action Button Launcher */}
      <button
        type="button"
        onClick={handleToggle}
        className="flex items-center justify-center w-12 h-12 sm:w-14 sm:h-14 rounded-full bg-white hover:bg-neutral-50 text-neutral-800 border border-neutral-200/90 shadow-lg hover:shadow-2xl transition-all duration-200 transform hover:scale-105 active:scale-95 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-cyan-500 group overflow-hidden"
        aria-label={isOpen ? 'Close IT Helpdesk Chat' : 'Open IT Helpdesk Chat'}
        title="Chat with IT Helpdesk Assistant"
      >
        {isOpen ? (
          <X className="w-5 h-5 sm:w-6 sm:h-6 text-neutral-700 group-hover:text-neutral-900 transition-colors" />
        ) : (
          <div className="relative flex items-center justify-center w-full h-full p-2 sm:p-2.5">
            <ChatbotIcon className="w-full h-full" alt="Open IT Helpdesk Chat" />
            <span className="absolute top-1 right-1 sm:top-1.5 sm:right-1.5 w-2.5 h-2.5 sm:w-3 sm:h-3 bg-emerald-500 border-2 border-white rounded-full shadow-xs animate-pulse"></span>
          </div>
        )}
      </button>
    </div>
  );
};
