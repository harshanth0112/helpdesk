import React from 'react';
import { Sparkles, HelpCircle, Wifi, ShieldAlert, Monitor, LifeBuoy, FileText } from 'lucide-react';

// Quick-start IT prompt buttons shown on an empty conversation's welcome screen.
export const SuggestedQuestions = ({ onSelectQuestion }) => {
  const suggestions = [
    { text: 'My laptop is not connecting to Wi-Fi.', icon: Wifi },
    { text: 'I cannot log in to my account.', icon: ShieldAlert },
    { text: 'My VPN is not working.', icon: HelpCircle },
    { text: 'My computer is running slowly.', icon: Monitor },
    { text: 'Check my ticket status.', icon: FileText },
    { text: 'Help me create a support ticket.', icon: LifeBuoy },
  ];

  return (
    <div className="p-4 space-y-3 bg-neutral-50/70 border-b border-neutral-200">
      <div className="flex items-center gap-1.5 text-xs font-semibold text-neutral-700">
        <Sparkles className="w-3.5 h-3.5 text-blue-600" />
        <span>Common IT Questions & Actions</span>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        {suggestions.map((item, idx) => {
          const Icon = item.icon;
          return (
            <button
              key={idx}
              onClick={() => onSelectQuestion(item.text)}
              className="flex items-center gap-2 p-2.5 bg-white hover:bg-neutral-100 text-left text-xs text-neutral-800 border border-neutral-200 rounded shadow-sm hover:border-neutral-300 transition-all group"
            >
              <Icon className="w-3.5 h-3.5 text-neutral-500 group-hover:text-blue-600 shrink-0" />
              <span className="truncate">{item.text}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
};
