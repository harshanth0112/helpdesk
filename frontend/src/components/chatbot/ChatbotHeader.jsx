import React from 'react';
import { Sparkles, X, RotateCcw, PanelLeftClose, PanelLeftOpen } from 'lucide-react';
import { ChatbotIcon } from './ChatbotIcon';

// Top bar for ChatbotWindow with sidebar toggle, new-chat button, and close button.
export const ChatbotHeader = ({
  onClose,
  onNewChat,
  toggleSidebar,
  sidebarOpen,
}) => {
  return (
    <div className="flex items-center justify-between px-3 sm:px-4 py-2.5 sm:py-3 bg-neutral-900 text-white border-b border-neutral-800">
      <div className="flex items-center gap-2 sm:gap-2.5 min-w-0">
        <button
          type="button"
          onClick={toggleSidebar}
          className="grid size-11 place-items-center sm:size-auto sm:p-1.5 text-neutral-400 hover:text-white hover:bg-neutral-800 rounded transition-colors shrink-0"
          title={sidebarOpen ? "Hide chat history" : "Show chat history"}
          aria-label="Toggle chat history"
        >
          {sidebarOpen ? <PanelLeftClose className="w-4 h-4" /> : <PanelLeftOpen className="w-4 h-4" />}
        </button>

        <div className="w-8 h-8 sm:w-9 sm:h-9 rounded-lg bg-white/10 p-1 flex items-center justify-center shrink-0 border border-white/10 shadow-xs">
          <ChatbotIcon className="w-full h-full" alt="IT Helpdesk Logo" />
        </div>

        <div className="min-w-0 truncate">
          <div className="flex items-center gap-1.5 flex-wrap">
            <h3 className="font-semibold text-xs sm:text-sm tracking-wide truncate">IT Helpdesk Assistant</h3>
            <span className="flex items-center gap-0.5 px-1.5 py-0.2 bg-cyan-950/80 text-cyan-300 border border-cyan-700/60 text-[9px] font-mono rounded shrink-0">
              <Sparkles className="w-2.5 h-2.5 text-cyan-400" />
              AI Support
            </span>
          </div>
          <p className="text-[10px] text-neutral-400 truncate">Smart IT Troubleshooting & Support</p>
        </div>
      </div>

      <div className="flex items-center gap-1">
        <button
          type="button"
          onClick={onNewChat}
          className="inline-flex size-11 items-center justify-center gap-1 text-xs font-mono text-neutral-300 hover:text-white hover:bg-neutral-800 rounded transition-colors sm:size-auto sm:px-2 sm:py-1"
          title="Start new conversation"
          aria-label="Start new conversation"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          <span className="hidden sm:inline">New</span>
        </button>

        <button
          type="button"
          onClick={onClose}
          className="grid size-11 place-items-center text-neutral-400 hover:text-white hover:bg-neutral-800 rounded transition-colors sm:size-auto sm:p-1.5"
          title="Close chatbot"
          aria-label="Close chatbot window"
        >
          <X className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
};
