import api from './api';

export const chatbotService = {
  // List all active conversations
  listConversations: async () => {
    const response = await api.get('/chatbot/conversations');
    return response.data;
  },

  // Create a new conversation
  createConversation: async () => {
    const response = await api.post('/chatbot/conversations');
    return response.data;
  },

  // Get specific conversation details with messages
  getConversationDetails: async (conversationId) => {
    const response = await api.get(`/chatbot/conversations/${conversationId}`);
    return response.data;
  },

  // Delete a conversation
  deleteConversation: async (conversationId) => {
    await api.delete(`/chatbot/conversations/${conversationId}`);
  },

  // Send a message to the assistant
  sendMessage: async (conversationId, content) => {
    const response = await api.post(`/chatbot/conversations/${conversationId}/messages`, {
      content,
    });
    return response.data;
  },

  // Confirm and submit ticket creation
  confirmTicket: async (draftData) => {
    const response = await api.post('/chatbot/tickets/confirm', draftData);
    return response.data;
  },
};
