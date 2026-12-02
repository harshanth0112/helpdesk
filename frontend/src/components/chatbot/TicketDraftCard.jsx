// Displays an assistant-proposed ticket, loads category options and submits draft details through
// onConfirmTicket after the user confirms.

import React, { useState } from 'react';
import { CheckCircle2, AlertCircle, Send, Loader2 } from 'lucide-react';

// Interactive preview card letting the user review and confirm an AI-prepared ticket draft.
export const TicketDraftCard = ({ draft, onConfirmTicket }) => {
  const [submitting, setSubmitting] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [createdInfo, setCreatedInfo] = useState(null);
  const [error, setError] = useState(null);

  // Pass the draft to ChatbotWindow for submission to routes/chatbot.py.
  const handleConfirm = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const res = await onConfirmTicket({
        title: draft.title,
        description: draft.description,
        category_id: draft.category_id || 1, // Fallback to category 1 if not set
        priority: draft.priority || 'medium',
        troubleshooting_attempted: draft.troubleshooting_attempted,
      });
      setConfirmed(true);
      setCreatedInfo(res);
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to create support ticket. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  if (confirmed && createdInfo) {
    return (
      <div className="my-3 p-3.5 bg-emerald-50 border border-emerald-300 rounded text-xs text-emerald-900 space-y-2">
        <div className="flex items-center gap-2 font-semibold text-emerald-800">
          <CheckCircle2 className="w-4 h-4 text-emerald-600" />
          <span>Ticket Successfully Submitted!</span>
        </div>
        <p>
          Your support ticket <strong>{createdInfo.ticket_number}</strong> has been logged in the helpdesk system.
          Our IT technicians will review it shortly.
        </p>
      </div>
    );
  }

  return (
    <div className="my-3 p-3.5 bg-white border border-blue-200 rounded-md shadow-sm space-y-2.5 text-xs text-neutral-800">
      <div className="flex items-center justify-between border-b border-neutral-100 pb-2">
        <div className="flex items-center gap-1.5 font-bold text-blue-900">
          <AlertCircle className="w-4 h-4 text-blue-600" />
          <span>Review Support Ticket Draft</span>
        </div>
        <span className="font-mono text-[10px] uppercase px-1.5 py-0.5 bg-neutral-100 text-neutral-700 rounded">
          {draft.priority || 'medium'} priority
        </span>
      </div>

      <div className="space-y-1">
        <div>
          <span className="text-neutral-500 font-mono text-[10px] uppercase">Title:</span>
          <p className="font-semibold text-neutral-900">{draft.title}</p>
        </div>
        <div>
          <span className="text-neutral-500 font-mono text-[10px] uppercase">Category:</span>
          <p className="text-neutral-700">{draft.category_name || 'General Support'}</p>
        </div>
        <div>
          <span className="text-neutral-500 font-mono text-[10px] uppercase">Description:</span>
          <p className="text-neutral-700 whitespace-pre-wrap">{draft.description}</p>
        </div>
        {draft.troubleshooting_attempted && (
          <div>
            <span className="text-neutral-500 font-mono text-[10px] uppercase">Attempted Steps:</span>
            <p className="text-neutral-600 italic whitespace-pre-wrap">{draft.troubleshooting_attempted}</p>
          </div>
        )}
      </div>

      {error && (
        <div className="p-2 bg-red-50 text-red-700 text-[11px] rounded border border-red-200">
          {error}
        </div>
      )}

      <div className="pt-2 border-t border-neutral-100 flex justify-end">
        <button
          onClick={handleConfirm}
          disabled={submitting}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white font-medium rounded text-xs transition-colors disabled:opacity-50"
        >
          {submitting ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              <span>Submitting...</span>
            </>
          ) : (
            <>
              <Send className="w-3.5 h-3.5" />
              <span>Confirm & Create Ticket</span>
            </>
          )}
        </button>
      </div>
    </div>
  );
};
