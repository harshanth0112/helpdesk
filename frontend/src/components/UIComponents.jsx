import React from 'react';
import { Inbox, AlertTriangle, ArrowLeft } from 'lucide-react';
import { Link } from 'react-router-dom';

/**
 * PageHeader: Consistent editorial SaaS header with role breadcrumbs, title, subtitle & action controls
 */
export const PageHeader = ({ category, title, description, actions, backLink, backLabel }) => {
  return (
    <header className="flex flex-col lg:flex-row lg:items-end justify-between gap-6 pb-7 border-b border-black/15">
      <div className="min-w-0 max-w-3xl">
        {backLink && (
          <div className="mb-2">
            <Link
              to={backLink}
              className="inline-flex items-center gap-1.5 text-xs font-mono uppercase text-neutral-500 hover:text-black transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>{backLabel || 'Back'}</span>
            </Link>
          </div>
        )}
        {category && (
          <span className="text-[10px] font-mono font-semibold uppercase tracking-[0.2em] text-neutral-500 block">
            {category}
          </span>
        )}
        <h1 className="workspace-title break-words text-black">
          {title}
        </h1>
        {description && (
          <p className="text-sm text-neutral-600 mt-3 max-w-2xl leading-relaxed">
            {description}
          </p>
        )}
      </div>
      {actions && <div className="flex w-full flex-wrap items-center gap-2 lg:w-auto lg:shrink-0">{actions}</div>}
    </header>
  );
};

/**
 * StatCard: Professional enterprise metric cards
 */
export const StatCard = ({ label, value, subtext, icon: Icon }) => {
  return (
    <div className="workspace-panel min-h-28 p-4 sm:min-h-36 sm:p-5 md:p-6">
      <div className="flex items-start justify-between mb-3 sm:mb-5">
        <span className="text-[11px] font-mono uppercase tracking-wider text-neutral-500">
          {label}
        </span>
        {Icon && <span className="grid h-8 w-8 place-items-center border border-black/10 bg-neutral-50"><Icon className="w-4 h-4 text-neutral-500" /></span>}
      </div>
      <div className="text-3xl sm:text-4xl md:text-5xl font-black tabular-nums tracking-[-0.06em] text-black">
        {value}
      </div>
      {subtext && (
        <p className="text-[11px] font-mono text-neutral-500 mt-2">
          {subtext}
        </p>
      )}
    </div>
  );
};

/**
 * TableSkeleton: Loading skeletons for tabular data
 */
export const TableSkeleton = ({ rows = 5, cols = 5 }) => {
  return (
    <div className="workspace-panel overflow-hidden animate-pulse" role="status">
      <span className="sr-only">Loading records…</span>
      <div className="h-10 bg-neutral-100 border-b border-neutral-200" />
      <div className="divide-y divide-neutral-200">
        {Array.from({ length: rows }).map((_, rIdx) => (
          <div key={rIdx} className="p-4 flex items-center gap-4">
            {Array.from({ length: cols }).map((_, cIdx) => (
              <div
                key={cIdx}
                className="h-4 bg-neutral-200 rounded-none flex-1"
                style={{ maxWidth: cIdx === 0 ? '80px' : cIdx === 1 ? '220px' : '100px' }}
              />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
};

/**
 * EmptyState: Standardized empty container
 */
export const EmptyState = ({ title = 'No records found', message, action, icon: Icon = Inbox }) => {
  return (
    <div className="flex flex-col items-center justify-center p-6 sm:p-12 text-center border border-dashed border-neutral-300 rounded-xl bg-neutral-50/50 my-4">
      <Icon className="w-8 h-8 text-neutral-400 mb-2" />
      <h3 className="text-sm font-bold uppercase font-mono text-black">{title}</h3>
      {message && <p className="text-xs text-neutral-600 mt-1 max-w-sm mb-4 leading-normal">{message}</p>}
      {action}
    </div>
  );
};

/**
 * ErrorState: Error boundary / API failure presentation
 */
export const ErrorState = ({ title = 'Unable to Load Content', message, onRetry }) => {
  return (
    <div className="flex flex-col items-center justify-center p-6 sm:p-12 text-center border border-red-200 rounded-xl bg-red-50/30 my-4" role="alert">
      <AlertTriangle className="w-8 h-8 text-red-600 mb-2" />
      <h3 className="text-sm font-bold uppercase font-mono text-red-950">{title}</h3>
      <p className="text-xs text-red-800 mt-1 max-w-sm mb-4 leading-normal">
        {message || 'An unexpected server error occurred while retrieving this record.'}
      </p>
      {onRetry && (
        <button
          onClick={onRetry}
          className="px-4 py-2 bg-black text-white text-xs font-mono uppercase tracking-wider hover:bg-neutral-800 transition-colors"
        >
          Retry Request
        </button>
      )}
    </div>
  );
};
