import React, { useEffect, useId, useRef } from 'react';
import { X } from 'lucide-react';

// Reusable centered dialog overlay used for confirmation and edit workflows.
export const Modal = ({ isOpen, onClose, title, children, maxWidth = 'max-w-md' }) => {
  const dialogRef = useRef(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!isOpen) return;
    dialog.showModal();
    return () => dialog.close();
  }, [isOpen]);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      className={`fixed inset-0 m-auto w-[calc(100%_-_2rem)] ${maxWidth} max-h-[calc(100dvh_-_2rem)] overflow-y-auto overscroll-contain rounded-xl border border-neutral-200 bg-white p-5 text-black shadow-2xl backdrop:bg-black/55 sm:p-6`}
    >
      {isOpen && (
        <>
          <div className="mb-5 flex items-center justify-between gap-3 border-b border-neutral-200 pb-4">
            <h2 id={titleId} className="text-xl font-bold tracking-tight">{title}</h2>
            <button
              onClick={onClose}
              type="button"
              aria-label="Close dialog"
              className="grid size-11 shrink-0 place-items-center rounded-md text-neutral-600 hover:bg-neutral-100 hover:text-black transition-colors"
            >
              <X className="w-5 h-5" aria-hidden="true" />
            </button>
          </div>
          <div>{children}</div>
        </>
      )}
    </dialog>
  );
};
