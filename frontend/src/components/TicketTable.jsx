import React from 'react';
import { Link } from 'react-router-dom';
import { StatusBadge, PriorityBadge } from './Badges';
import { Eye, ArrowUpDown, ArrowUp, ArrowDown, User, Wrench } from 'lucide-react';

// Sortable ticket directory table shared by DashboardPage and MyTicketsPage.
export const TicketTable = ({ tickets, onSort, sortBy = 'created_at', sortOrder = 'desc', currentUserId }) => {
  // Render directional arrow icon reflecting the active sort column and direction.
  const renderSortIcon = (field) => {
    if (sortBy !== field) {
      return <ArrowUpDown className="w-3 h-3 text-neutral-400" />;
    }
    return sortOrder === 'asc' ? (
      <ArrowUp className="w-3 h-3 text-black" />
    ) : (
      <ArrowDown className="w-3 h-3 text-black" />
    );
  };

  const renderSortableHeading = (field, label) => (
    <th
      scope="col"
      className="px-3.5 py-2 font-semibold"
      aria-sort={onSort && sortBy === field ? (sortOrder === 'asc' ? 'ascending' : 'descending') : undefined}
    >
      {onSort ? (
        <button
          type="button"
          onClick={() => onSort(field)}
          className="inline-flex min-h-10 items-center gap-2 rounded px-1 text-left hover:bg-neutral-200 hover:text-black"
        >
          {label}
          <span aria-hidden="true">{renderSortIcon(field)}</span>
        </button>
      ) : label}
    </th>
  );

  return (
    <>
    <div className="space-y-3 md:hidden">
      {onSort && (
        <div className="flex items-center justify-between gap-3 text-xs font-mono uppercase text-neutral-600">
          <label htmlFor="mobile-ticket-sort">Sort tickets</label>
          <div className="flex items-center gap-2">
            <select id="mobile-ticket-sort" value={sortBy} onChange={(event) => onSort(event.target.value)} className="min-h-11 max-w-40 border border-neutral-300 bg-white px-2 text-xs">
              <option value="created_at">Created</option>
              <option value="updated_at">Updated</option>
              <option value="ticket_number">Ticket ID</option>
              <option value="title">Subject</option>
              <option value="status">Status</option>
              <option value="priority">Priority</option>
            </select>
            <button type="button" onClick={() => onSort(sortBy)} aria-label={sortOrder === 'asc' ? 'Sort descending' : 'Sort ascending'} className="grid size-11 place-items-center border border-neutral-300 bg-white">
              {sortOrder === 'asc' ? <ArrowUp className="size-4" /> : <ArrowDown className="size-4" />}
            </button>
          </div>
        </div>
      )}
      {tickets.map((t) => (
        <article key={t.id} className="workspace-panel min-w-0 p-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0 flex-1">
              <p className="font-mono text-[11px] font-semibold text-neutral-500">{t.ticket_number}</p>
              <h3 className="mt-1 break-words text-base font-bold leading-snug">
                <Link to={`/tickets/${t.id}`} className="hover:underline">{t.title}</Link>
              </h3>
              <p className="mt-1 text-xs text-neutral-600">{t.category?.name || 'General Service'}</p>
            </div>
            <Link to={`/tickets/${t.id}`} aria-label={`View ticket ${t.ticket_number}`} className="grid size-11 shrink-0 place-items-center border border-neutral-300" >
              <Eye className="size-4" aria-hidden="true" />
            </Link>
          </div>
          <div className="mt-4 flex flex-wrap gap-2"><StatusBadge status={t.status} /><PriorityBadge priority={t.priority} /></div>
          <dl className="mt-4 grid grid-cols-2 gap-x-3 gap-y-2 border-t border-neutral-200 pt-3 text-[11px]">
            <div><dt className="font-mono uppercase text-neutral-500">Requester</dt><dd className="mt-0.5 text-neutral-800">User #{t.requester_id}</dd></div>
            <div><dt className="font-mono uppercase text-neutral-500">Technician</dt><dd className="mt-0.5 text-neutral-800">{t.assigned_to ? (t.assigned_to === currentUserId ? 'You' : `Tech #${t.assigned_to}`) : 'Unassigned'}</dd></div>
            <div><dt className="font-mono uppercase text-neutral-500">Created</dt><dd className="mt-0.5 text-neutral-800">{new Date(t.created_at).toLocaleDateString()}</dd></div>
            <div><dt className="font-mono uppercase text-neutral-500">Updated</dt><dd className="mt-0.5 text-neutral-800">{new Date(t.updated_at).toLocaleDateString()}</dd></div>
          </dl>
        </article>
      ))}
    </div>
    <div className="workspace-panel hidden overflow-x-auto md:block" role="region" aria-label="Ticket list" tabIndex={0}>
      <table className="workspace-table w-full text-left border-collapse">
        <thead>
          <tr className="bg-neutral-50 border-b border-neutral-200 font-mono uppercase tracking-wider text-neutral-600">
            {renderSortableHeading('ticket_number', 'Ticket ID')}
            {renderSortableHeading('title', 'Subject & Category')}
            <th scope="col" className="p-3.5 font-semibold">Requester</th>
            <th scope="col" className="p-3.5 font-semibold">Technician</th>
            {renderSortableHeading('status', 'Status')}
            {renderSortableHeading('priority', 'Priority')}
            {renderSortableHeading('created_at', 'Created')}
            <th scope="col" className="p-3.5 font-semibold text-right">Action</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-neutral-200">
          {tickets.map((t) => {
            const isAssignedToUser = currentUserId && t.assigned_to === currentUserId;
            return (
              <tr
                key={t.id}
                className={`hover:bg-neutral-50/80 transition-colors ${
                  isAssignedToUser ? 'bg-amber-50/20' : ''
                }`}
              >
                <td className="p-3.5 font-mono text-neutral-700 font-semibold whitespace-nowrap">
                  {t.ticket_number}
                </td>
                <td className="p-3.5 max-w-xs">
                  <Link to={`/tickets/${t.id}`} className="block min-w-36 break-words font-semibold text-black hover:underline">
                    {t.title}
                  </Link>
                  <div className="text-[11px] font-mono text-neutral-500 uppercase">
                    {t.category?.name || 'General Service'}
                  </div>
                </td>
                <td className="p-3.5 whitespace-nowrap font-mono text-neutral-600">
                  <span className="flex items-center gap-1">
                    <User className="w-3 h-3 text-neutral-400" />
                    <span>#{t.requester_id}</span>
                  </span>
                </td>
                <td className="p-3.5 whitespace-nowrap font-mono">
                  {t.assigned_to ? (
                    <span
                      className={`inline-flex items-center gap-1 px-1.5 py-0.5 text-[11px] border ${
                        isAssignedToUser
                          ? 'bg-amber-100 border-amber-300 text-amber-950 font-bold'
                          : 'bg-neutral-100 border-neutral-200 text-neutral-700'
                      }`}
                    >
                      <Wrench className="w-3 h-3 shrink-0" />
                      <span>{isAssignedToUser ? 'You' : `Tech #${t.assigned_to}`}</span>
                    </span>
                  ) : (
                    <span className="text-neutral-400 text-[11px] uppercase">Unassigned</span>
                  )}
                </td>
                <td className="p-3.5 whitespace-nowrap">
                  <StatusBadge status={t.status} />
                </td>
                <td className="p-3.5 whitespace-nowrap">
                  <PriorityBadge priority={t.priority} />
                </td>
                <td className="p-3.5 font-mono text-neutral-500 whitespace-nowrap text-[11px]">
                  {new Date(t.created_at).toLocaleDateString()}
                </td>
                <td className="p-3.5 text-right whitespace-nowrap">
                  <Link
                    to={`/tickets/${t.id}`}
                    aria-label={`View ticket ${t.ticket_number}`}
                    className="inline-flex items-center min-h-10 gap-1 rounded px-2.5 py-1 text-xs font-mono uppercase tracking-wider border border-neutral-300 text-neutral-700 hover:bg-black hover:text-white hover:border-black transition-colors focus:outline-none focus:ring-1 focus:ring-black"
                  >
                    <Eye className="w-3 h-3" />
                    <span>View</span>
                  </Link>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
    </>
  );
};
