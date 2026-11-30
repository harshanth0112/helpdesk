import React from 'react';
import { Bot } from 'lucide-react';

export const TypingIndicator = () => {
  return (
    <div className="flex items-start gap-2.5 my-2">
      <div className="w-6 h-6 rounded-none bg-blue-600 text-white flex items-center justify-center shrink-0 text-xs">
        <Bot className="w-3.5 h-3.5" />
      </div>
      <div className="bg-white border border-neutral-200 px-3.5 py-2.5 rounded-2xl rounded-tl-sm shadow-sm flex items-center gap-1.5">
        <span className="w-1.5 h-1.5 bg-neutral-400 rounded-full animate-bounce [animation-delay:-0.3s]"></span>
        <span className="w-1.5 h-1.5 bg-neutral-400 rounded-full animate-bounce [animation-delay:-0.15s]"></span>
        <span className="w-1.5 h-1.5 bg-neutral-400 rounded-full animate-bounce"></span>
      </div>
    </div>
  );
};
