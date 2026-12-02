import React from 'react';
import { ChatbotIcon } from './ChatbotIcon';

// Animated three-dot indicator shown while waiting for the assistant's API response.
export const TypingIndicator = () => {
  return (
    <div className="flex items-start gap-2 sm:gap-2.5 my-2">
      <div className="w-6 h-6 sm:w-7 sm:h-7 rounded-full bg-white border border-neutral-200 p-0.5 shadow-xs flex items-center justify-center shrink-0">
        <ChatbotIcon className="w-full h-full" alt="AI Typing" />
      </div>
      <div className="bg-white border border-neutral-200 px-3 sm:px-3.5 py-2 sm:py-2.5 rounded-2xl rounded-tl-sm shadow-sm flex items-center gap-1.5">
        <span className="w-1.5 h-1.5 bg-neutral-400 rounded-full animate-bounce [animation-delay:-0.3s]"></span>
        <span className="w-1.5 h-1.5 bg-neutral-400 rounded-full animate-bounce [animation-delay:-0.15s]"></span>
        <span className="w-1.5 h-1.5 bg-neutral-400 rounded-full animate-bounce"></span>
      </div>
    </div>
  );
};
