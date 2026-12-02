import React from 'react';
import computerGif from '../../assets/computer.gif';

/**
 * ChatbotIcon component displaying computer.gif.
 * Scaled and optimized with object-contain for all screen sizes and viewports.
 */
// Reusable animated computer icon used across the chatbot launcher, header, and messages.
export const ChatbotIcon = ({ className = 'w-6 h-6', alt = 'IT Helpdesk Chatbot' }) => {
  return (
    <img
      src={computerGif}
      alt={alt}
      className={`inline-block object-contain select-none shrink-0 ${className}`}
      loading="eager"
      decoding="async"
    />
  );
};

