import React, { useState } from 'react';
import { MessageSquare, Bot, X } from 'lucide-react';
import { ChatbotWindow } from './ChatbotWindow';

export const ChatbotWidget = () => {
  const [isOpen, setIsOpen] = useState(false);

  return (
    <div className="fixed bottom-6 right-6 z-50">
      {/* Expanded Chatbot Window */}
      {isOpen && (
        <div className="mb-3 transition-all duration-300 ease-in-out transform origin-bottom-right">
          <ChatbotWindow onClose={() => setIsOpen(false)} />
        </div>
      )}

      {/* Floating Action Button Launcher */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="flex items-center justify-center w-13 h-13 rounded-full bg-blue-600 hover:bg-blue-700 text-white shadow-xl hover:shadow-2xl transition-all duration-200 transform hover:scale-105 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500"
        aria-label={isOpen ? 'Close IT Helpdesk Chat' : 'Open IT Helpdesk Chat'}
        title="Chat with IT Helpdesk Assistant"
      >
        {isOpen ? (
          <X className="w-6 h-6" />
        ) : (
          <div className="relative">
            <Bot className="w-6 h-6" />
            <span className="absolute -top-1 -right-1 w-2.5 h-2.5 bg-emerald-400 border-2 border-blue-600 rounded-full"></span>
          </div>
        )}
      </button>
    </div>
  );
};
