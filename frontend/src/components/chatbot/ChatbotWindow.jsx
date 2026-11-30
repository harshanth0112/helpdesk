import React, { useState, useEffect, useRef } from 'react';
import { ChatbotHeader } from './ChatbotHeader';
import { ChatSidebar } from './ChatSidebar';
import { ChatMessage } from './ChatMessage';
import { ChatInput } from './ChatInput';
import { SuggestedQuestions } from './SuggestedQuestions';
import { TypingIndicator } from './TypingIndicator';
import { chatbotService } from '../../services/chatbotService';
import { AlertTriangle, RefreshCw } from 'lucide-react';
import { ChatbotIcon } from './ChatbotIcon';

export const ChatbotWindow = ({ onClose }) => {
  const [conversations, setConversations] = useState([]);
  const [activeConversationId, setActiveConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [error, setError] = useState(null);
  const messagesEndRef = useRef(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages, sending]);

  // Load conversation list on mount
  useEffect(() => {
    loadConversations();
  }, []);

  const loadConversations = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await chatbotService.listConversations();
      setConversations(data);
      if (data.length > 0) {
        selectConversation(data[0].id);
      } else {
        handleNewChat();
      }
    } catch (err) {
      setError('Could not load conversations. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const selectConversation = async (convId) => {
    setActiveConversationId(convId);
    setError(null);
    try {
      const details = await chatbotService.getConversationDetails(convId);
      setMessages(details.messages || []);
      // Close sidebar on mobile after selecting
      if (window.innerWidth < 640) {
        setSidebarOpen(false);
      }
    } catch (err) {
      setError('Failed to load conversation history.');
    }
  };

  const handleNewChat = async () => {
    setError(null);
    try {
      const newConv = await chatbotService.createConversation();
      setConversations((prev) => [newConv, ...prev]);
      setActiveConversationId(newConv.id);
      setMessages([]);
      if (window.innerWidth < 640) {
        setSidebarOpen(false);
      }
    } catch (err) {
      setError('Failed to create a new conversation.');
    }
  };

  const handleDeleteConversation = async (convId) => {
    try {
      await chatbotService.deleteConversation(convId);
      const remaining = conversations.filter((c) => c.id !== convId);
      setConversations(remaining);
      if (activeConversationId === convId) {
        if (remaining.length > 0) {
          selectConversation(remaining[0].id);
        } else {
          handleNewChat();
        }
      }
    } catch (err) {
      setError('Failed to delete conversation.');
    }
  };

  const handleSendMessage = async (textToSend) => {
    const content = textToSend || input;
    if (!content.trim() || sending) return;

    let targetConvId = activeConversationId;
    if (!targetConvId) {
      try {
        const newConv = await chatbotService.createConversation();
        setConversations((prev) => [newConv, ...prev]);
        targetConvId = newConv.id;
        setActiveConversationId(targetConvId);
      } catch (err) {
        setError('Failed to initiate conversation.');
        return;
      }
    }

    // Add optimistic user message to UI
    const tempUserMsg = {
      id: Date.now(),
      role: 'user',
      content: content.trim(),
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, tempUserMsg]);
    setInput('');
    setSending(true);
    setError(null);

    try {
      const response = await chatbotService.sendMessage(targetConvId, content.trim());
      setMessages((prev) => [
        ...prev,
        {
          id: response.id,
          role: 'assistant',
          content: response.content,
          ticket_draft: response.ticket_draft,
          sources: response.sources,
          created_at: response.created_at,
        },
      ]);
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to deliver message. Please retry.');
    } finally {
      setSending(false);
    }
  };

  const handleConfirmTicket = async (draftData) => {
    return await chatbotService.confirmTicket(draftData);
  };

  return (
    <div className="flex flex-col h-[560px] max-h-[85vh] w-[95vw] sm:w-[480px] bg-neutral-100 rounded-lg shadow-2xl border border-neutral-300 overflow-hidden text-neutral-900 font-sans z-50">
      {/* Header */}
      <ChatbotHeader
        onClose={onClose}
        onNewChat={handleNewChat}
        toggleSidebar={() => setSidebarOpen(!sidebarOpen)}
        sidebarOpen={sidebarOpen}
      />

      <div className="flex flex-1 overflow-hidden relative">
        {/* Sidebar History Pane */}
        {sidebarOpen && (
          <div className="absolute inset-y-0 left-0 z-20 sm:static sm:z-auto">
            <ChatSidebar
              conversations={conversations}
              activeId={activeConversationId}
              onSelectConversation={selectConversation}
              onNewChat={handleNewChat}
              onDeleteConversation={handleDeleteConversation}
            />
          </div>
        )}

        {/* Chat Content Pane */}
        <div className="flex-1 flex flex-col bg-white overflow-hidden">
          {/* Welcome Screen & Suggested questions when no messages */}
          {messages.length === 0 && !loading && (
            <div className="overflow-y-auto flex-1">
              <div className="p-4 sm:p-5 text-center space-y-2 bg-gradient-to-b from-cyan-50/40 to-white border-b border-neutral-200">
                <div className="w-14 h-14 sm:w-16 sm:h-16 mx-auto rounded-2xl bg-white border border-neutral-200 p-2 flex items-center justify-center shadow-md">
                  <ChatbotIcon className="w-full h-full" alt="IT Helpdesk Logo" />
                </div>
                <h4 className="font-bold text-sm sm:text-base text-neutral-900">IT Helpdesk Assistant</h4>
                <p className="text-xs text-neutral-600 max-w-sm mx-auto leading-relaxed">
                  Hello! I'm your IT Helpdesk Assistant. I can help troubleshoot technical problems,
                  explain your support tickets, and create a support request when needed. What can I help you with today?
                </p>
              </div>

              <SuggestedQuestions onSelectQuestion={(q) => handleSendMessage(q)} />
            </div>
          )}

          {/* Active Messages List */}
          {messages.length > 0 && (
            <div className="flex-1 overflow-y-auto p-4 space-y-2 bg-neutral-50/40">
              {messages.map((msg) => (
                <ChatMessage
                  key={msg.id}
                  message={msg}
                  onConfirmTicket={handleConfirmTicket}
                />
              ))}

              {sending && <TypingIndicator />}
              <div ref={messagesEndRef} />
            </div>
          )}

          {/* Error Banner */}
          {error && (
            <div className="p-2.5 bg-red-50 border-t border-red-200 text-red-800 text-xs flex items-center justify-between">
              <div className="flex items-center gap-1.5 truncate">
                <AlertTriangle className="w-3.5 h-3.5 text-red-600 shrink-0" />
                <span className="truncate">{error}</span>
              </div>
              <button
                onClick={() => setError(null)}
                className="text-[10px] font-mono underline hover:text-red-900 shrink-0 ml-2"
              >
                Dismiss
              </button>
            </div>
          )}

          {/* Text Input */}
          <ChatInput
            input={input}
            setInput={setInput}
            onSend={() => handleSendMessage()}
            disabled={sending}
          />
        </div>
      </div>
    </div>
  );
};
