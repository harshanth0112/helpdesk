// Controlled composer used by ChatbotWindow.
// Owns draft text locally so typing does not re-render the entire message list.

import React, { memo, useRef, useEffect, useState } from 'react';
import { Send } from 'lucide-react';

// Auto-resizing message composer handling Enter-to-send and 2000-char limit.
export const ChatInput = memo(({ onSend, disabled }) => {
  const [input, setInput] = useState('');
  const textareaRef = useRef(null);

  // Auto-resize textarea vertically
  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 120)}px`;
    }
  }, [input]);

  const submitDraft = () => {
    const trimmed = input.trim();
    if (!disabled && trimmed) {
      setInput('');
      onSend(trimmed);
    }
  };

  // Submit on Enter (without Shift) so users can still insert newlines with Shift+Enter.
  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      submitDraft();
    }
  };

  return (
    <div className="p-3 bg-white border-t border-neutral-200">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submitDraft();
        }}
        className="relative flex items-end gap-2 bg-neutral-50 border border-neutral-300 rounded-lg p-1.5 focus-within:border-black focus-within:ring-1 focus-within:ring-black transition-all"
      >
        <textarea
          ref={textareaRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask a question, report an issue, or check your tickets..."
          rows={1}
          maxLength={2000}
          disabled={disabled}
          className="w-full min-w-0 bg-transparent resize-none border-0 p-1 text-base sm:text-xs text-neutral-900 placeholder:text-neutral-400 focus:outline-none focus:ring-0 leading-relaxed max-h-28"
        />

        <button
          type="submit"
          disabled={disabled || !input.trim()}
          aria-label="Send message"
          className="grid size-11 place-items-center bg-black hover:bg-neutral-800 text-white rounded transition-colors disabled:opacity-30 disabled:cursor-not-allowed shrink-0 sm:size-auto sm:p-1.5"
          title="Send message (Enter)"
        >
          <Send className="w-3.5 h-3.5" />
        </button>
      </form>

      <div className="flex items-center justify-between mt-1 px-1 text-[9px] font-mono text-neutral-400">
        <span>Enter to send, Shift+Enter for newline</span>
        <span>{input.length}/2000</span>
      </div>
    </div>
  );
});
