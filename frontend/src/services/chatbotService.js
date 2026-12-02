// Thin HTTP wrapper over services/api.js for ChatbotWindow and draft confirmation.

import api from './api';

export const chatbotService = {
// Fetch active (unexpired) chat conversations for the signed-in user.
  listConversations: async () => {
    const response = await api.get('/chatbot/conversations');
    return response.data;
  },

  // Create a new conversation session with a 7-day retention window.
  createConversation: async () => {
    const response = await api.post('/chatbot/conversations');
    return response.data;
  },

  // Load full message history for a specific owned conversation.
  getConversationDetails: async (conversationId) => {
    const response = await api.get(`/chatbot/conversations/${conversationId}`);
    return response.data;
  },

  // Permanently delete an owned conversation and its messages.
  deleteConversation: async (conversationId) => {
    await api.delete(`/chatbot/conversations/${conversationId}`);
  },

  // routes/chatbot.py returns reply content, citations and any ticket draft.
  sendMessage: async (conversationId, content) => {
    const response = await api.post(`/chatbot/conversations/${conversationId}/messages`, {
      content,
    });
    return response.data;
  },

  // The confirmation route saves the draft through ticket_service.py.
  confirmTicket: async (draftData) => {
    const response = await api.post('/chatbot/tickets/confirm', draftData);
    return response.data;
  },
};
