import React from 'react';
import { Bot, Sparkles, X, RotateCcw, PanelLeftClose, PanelLeftOpen } from 'lucide-react';

export const ChatbotHeader = ({
  onClose,
  onNewChat,
  toggleSidebar,
  sidebarOpen,
}) => {
  return (
    <div className="flex items-center justify-between px-4 py-3 bg-neutral-900 text-white border-b border-neutral-800">
      <div className="flex items-center gap-2.5">
        <button
          onClick={toggleSidebar}
          className="p-1.5 text-neutral-400 hover:text-white hover:bg-neutral-800 rounded transition-colors"
          title={sidebarOpen ? "Hide chat history" : "Show chat history"}
          aria-label="Toggle chat history"
        >
          {sidebarOpen ? <PanelLeftClose className="w-4 h-4" /> : <PanelLeftOpen className="w-4 h-4" />}
        </button>

        <div className="w-7 h-7 rounded-none bg-blue-600 flex items-center justify-center text-white shrink-0">
          <Bot className="w-4 h-4" />
        </div>

        <div>
          <div className="flex items-center gap-1.5">
            <h3 className="font-semibold text-xs tracking-wide">IT Helpdesk Assistant</h3>
            <span className="flex items-center gap-0.5 px-1.5 py-0.2 bg-blue-900/60 text-blue-300 border border-blue-700/50 text-[9px] font-mono rounded">
              <Sparkles className="w-2.5 h-2.5" />
              Gemini
            </span>
          </div>
          <p className="text-[10px] text-neutral-400">Smart IT Troubleshooting & Support</p>
        </div>
      </div>

      <div className="flex items-center gap-1">
        <button
          onClick={onNewChat}
          className="inline-flex items-center gap-1 px-2 py-1 text-xs font-mono text-neutral-300 hover:text-white hover:bg-neutral-800 rounded transition-colors"
          title="Start new conversation"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          <span className="hidden sm:inline">New</span>
        </button>

        <button
          onClick={onClose}
          className="p-1.5 text-neutral-400 hover:text-white hover:bg-neutral-800 rounded transition-colors"
          title="Close chatbot"
          aria-label="Close chatbot window"
        >
          <X className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
};
