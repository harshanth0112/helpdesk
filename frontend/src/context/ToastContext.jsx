// Provides transient status messages to pages and layouts.

import React, { createContext, useContext, useState } from 'react';
import { X, CheckCircle2, AlertCircle, Info, AlertTriangle } from 'lucide-react';

const ToastContext = createContext(null);

// Context provider rendering and auto-dismissing global toast notifications.
export const ToastProvider = ({ children }) => {
  const [toasts, setToasts] = useState([]);

  // Remove a toast notification by ID.
  const removeToast = (id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  };

  // Queue a toast message and schedule automatic dismissal after duration ms.
  const addToast = (message, type = 'info', duration = 4000) => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev, { id, message, type }]);

    if (duration > 0) {
      setTimeout(() => {
        removeToast(id);
      }, duration);
    }
  };

  // Convenience helpers for typed toast notifications.
  const success = (msg) => addToast(msg, 'success');
  const error = (msg) => addToast(msg, 'error');
  const warning = (msg) => addToast(msg, 'warning');
  const info = (msg) => addToast(msg, 'info');

  return (
    <ToastContext.Provider value={{ addToast, success, error, warning, info }}>
      {children}
      {/* Toast container */}
      <div className="fixed inset-x-3 top-[calc(env(safe-area-inset-top)+.75rem)] z-[60] flex flex-col gap-2 pointer-events-none sm:inset-x-auto sm:top-auto sm:bottom-5 sm:right-5 sm:max-w-sm sm:w-full">
        {toasts.map((toast) => (
          <div
            key={toast.id}
            role={toast.type === 'error' ? 'alert' : 'status'}
            className={`pointer-events-auto flex items-start gap-3 p-4 rounded-none border shadow-md bg-white text-black transition-all duration-300 animate-slide-up ${
              toast.type === 'error'
                ? 'border-red-600'
                : toast.type === 'success'
                ? 'border-black'
                : 'border-neutral-300'
            }`}
          >
            {toast.type === 'success' && <CheckCircle2 className="w-5 h-5 text-black shrink-0 mt-0.5" />}
            {toast.type === 'error' && <AlertCircle className="w-5 h-5 text-red-600 shrink-0 mt-0.5" />}
            {toast.type === 'warning' && <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />}
            {toast.type === 'info' && <Info className="w-5 h-5 text-neutral-600 shrink-0 mt-0.5" />}
            <div className="flex-1 text-sm font-medium tracking-tight leading-snug">{toast.message}</div>
            <button
              type="button"
              onClick={() => removeToast(toast.id)}
              aria-label="Dismiss notification"
              className="grid size-11 shrink-0 place-items-center text-neutral-500 hover:text-black transition-colors sm:size-auto"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
};

// Hook exposing { addToast, success, error, warning, info } to pages and components.
export const useToast = () => {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error('useToast must be used within a ToastProvider');
  }
  return context;
};
