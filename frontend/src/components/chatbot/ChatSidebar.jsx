import React from 'react';
import { Plus, Trash2, MessageSquare, Clock } from 'lucide-react';

// Collapsible conversation history drawer listing active chats with 7-day expiry notice.
export const ChatSidebar = ({
  conversations,
  activeId,
  onSelectConversation,
  onNewChat,
  onDeleteConversation,
}) => {
  return (
    <div className="w-64 bg-neutral-950 text-neutral-300 border-r border-neutral-800 flex flex-col h-full shrink-0">
      <div className="p-3 border-b border-neutral-800 flex items-center justify-between">
        <span className="text-xs font-mono uppercase tracking-wider text-neutral-400 font-semibold">
          Conversations
        </span>
        <button
          onClick={onNewChat}
          className="inline-flex items-center gap-1 px-2 py-1 bg-neutral-800 hover:bg-neutral-700 text-white text-xs rounded transition-colors"
          title="New conversation"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>New Chat</span>
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {conversations.length === 0 ? (
          <div className="p-4 text-center text-xs text-neutral-500 font-mono">
            No active chats. Start a new conversation!
          </div>
        ) : (
          conversations.map((c) => {
            const isActive = c.id === activeId;
            return (
              <div
                key={c.id}
                onClick={() => onSelectConversation(c.id)}
                className={`group flex items-center justify-between p-2 rounded text-xs cursor-pointer transition-colors ${
                  isActive
                    ? 'bg-neutral-800 text-white font-medium'
                    : 'text-neutral-400 hover:bg-neutral-900 hover:text-neutral-200'
                }`}
              >
                <div className="flex items-center gap-2 truncate min-w-0 pr-1">
                  <MessageSquare className="w-3.5 h-3.5 shrink-0 opacity-70" />
                  <span className="truncate">{c.title || 'Conversation'}</span>
                </div>

                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    if (window.confirm('Delete this conversation?')) {
                      onDeleteConversation(c.id);
                    }
                  }}
                  className="opacity-0 group-hover:opacity-100 p-1 text-neutral-500 hover:text-red-400 transition-opacity"
                  title="Delete chat"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            );
          })
        )}
      </div>

      <div className="p-3 border-t border-neutral-800 text-[10px] text-neutral-500 font-mono flex items-center gap-1.5">
        <Clock className="w-3 h-3 text-neutral-400" />
        <span>Chats auto-expire after 7 days</span>
      </div>
    </div>
  );
};
