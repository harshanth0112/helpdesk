// Provides current user and session actions to pages and route guards.

import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import api from '../services/api';
import { chatbotService } from '../services/chatbotService';

const AuthContext = createContext(null);

let inFlightMeRequest = null;

// Context provider managing authenticated user state, token storage, login, and logout.
export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  // Restore the profile through routes/auth.py before the route guard decides where to navigate.
  const fetchCurrentUser = useCallback(async () => {
    const token = sessionStorage.getItem('access_token');
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      if (!inFlightMeRequest) {
        inFlightMeRequest = api.get('/auth/me').finally(() => {
          inFlightMeRequest = null;
        });
      }
      const res = await inFlightMeRequest;
      setUser(res.data);
    } catch {
      // The token is no longer usable; clear both tokens to avoid stale sessions.
      sessionStorage.removeItem('access_token');
      sessionStorage.removeItem('refresh_token');
      chatbotService.clearCache();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchCurrentUser();
  }, [fetchCurrentUser]);

  // Exchange credentials at /auth/login, store tokens in sessionStorage, and load /auth/me.
  const login = async (email, password) => {
    chatbotService.clearCache();
    const res = await api.post('/auth/login', { email, password });
    const { access_token, refresh_token } = res.data;
    sessionStorage.setItem('access_token', access_token);
    sessionStorage.setItem('refresh_token', refresh_token);
    // Fetch the profile after login so the route guard sees the same user shape as on reload.
    const meRes = await api.get('/auth/me');
    setUser(meRes.data);
    return meRes.data;
  };

  const clearSession = () => {
    sessionStorage.removeItem('access_token');
    sessionStorage.removeItem('refresh_token');
    chatbotService.clearCache();
    setUser(null);
  };

  // Clear local sign-in state even if server revocation fails.
  const logout = async () => {
    const refreshToken = sessionStorage.getItem('refresh_token');
    try {
      if (refreshToken) {
        await api.post('/auth/logout', { refresh_token: refreshToken });
      }
    } catch {
      // Ignore network errors on logout
    } finally {
      clearSession();
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, clearSession, refreshUser: fetchCurrentUser }}>
      {children}
    </AuthContext.Provider>
  );
};

// Hook exposing { user, loading, login, logout, refreshUser } to any child component.
export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
