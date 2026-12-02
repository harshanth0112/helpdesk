// Renders user and assistant turns as text.

import React from 'react';
import { User, BookOpen } from 'lucide-react';
import { TicketDraftCard } from './TicketDraftCard';
import { ChatbotIcon } from './ChatbotIcon';

// Render provider output as text. Source badges use the page numbers from the API.
export const ChatMessage = ({ message, onConfirmTicket }) => {
  const isUser = message.role === 'user';

  const formatTime = (ts) => {
    if (!ts) return '';
    try {
      const date = new Date(ts);
      return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    } catch {
      return '';
    }
  };

  return (
    <div className={`flex gap-2 sm:gap-2.5 my-3 ${isUser ? 'justify-end' : 'justify-start'}`}>
      {!isUser && (
        <div className="w-6 h-6 sm:w-7 sm:h-7 rounded-full bg-white border border-neutral-200 p-0.5 shadow-xs flex items-center justify-center shrink-0 mt-0.5">
          <ChatbotIcon className="w-full h-full" alt="AI Assistant" />
        </div>
      )}

      <div className={`max-w-[85%] space-y-1.5 ${isUser ? 'items-end' : 'items-start'}`}>
        <div
          className={`p-3 rounded-2xl text-xs leading-relaxed whitespace-pre-wrap ${isUser
            ? 'bg-neutral-900 text-white rounded-tr-sm shadow-sm'
            : 'bg-white text-neutral-800 border border-neutral-200 rounded-tl-sm shadow-sm'
            }`}
        >
          {message.content}
        </div>

        {/* Render interactive confirmation card when the AI prepares a ticket draft via prepare_ticket_draft */}
        {message.ticket_draft && (
          <TicketDraftCard draft={message.ticket_draft} onConfirmTicket={onConfirmTicket} />
        )}

        {/* Display Knowledge Base page citations returned by Hybrid RAG */}
        {!isUser && message.sources && message.sources.length > 0 && (
          <div className="flex flex-wrap gap-1.5 pt-1">
            {message.sources.map((src, i) => (
              <span
                key={i}
                className="inline-flex items-center gap-1 px-2 py-0.5 bg-neutral-100 text-neutral-600 text-[10px] font-mono rounded border border-neutral-200"
                title={`Knowledge Base page ${src.pages?.join(', ')}`}
              >
                <BookOpen className="w-2.5 h-2.5 text-blue-600" />
                <span>{src.title}</span>
              </span>
            ))}
          </div>
        )}

        <div className={`text-[10px] font-mono text-neutral-400 px-1 ${isUser ? 'text-right' : 'text-left'}`}>
          {formatTime(message.created_at)}
        </div>
      </div>

      {isUser && (
        <div className="w-6 h-6 rounded-none bg-neutral-800 text-white flex items-center justify-center shrink-0 mt-0.5">
          <User className="w-3.5 h-3.5" />
        </div>
      )}
    </div>
  );
};
