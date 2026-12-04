// Admin route consumes paginated audit logs from routes/admin.py.

import React, { useState, useEffect, useRef } from 'react';
import api from '../services/api';
import { useToast } from '../context/ToastContext';
import { LoadingState } from '../components/TableControls';
import { ChevronLeft, ChevronRight } from 'lucide-react';

// Admin security ledger page displaying paginated, filterable immutable audit_logs.
export const AuditLogsPage = () => {
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  const [pageSize] = useState(15);
  const [totalPages, setTotalPages] = useState(1);
  const [total, setTotal] = useState(0);
  const [actionFilter, setActionFilter] = useState('');
  const [entityFilter, setEntityFilter] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [appliedFilters, setAppliedFilters] = useState({});

  const { error } = useToast();
  const errorRef = useRef(error);
  useEffect(() => { errorRef.current = error; }, [error]);

  // Only applied filters trigger a request; cancel obsolete pages and filter results.
  useEffect(() => {
    const controller = new AbortController();
    const fetchAuditLogs = async () => {
    try {
      setLoading(true);
      const params = {
        page,
        page_size: pageSize,
        ...appliedFilters,
      };

      const res = await api.get('/admin/audit-logs', { params, signal: controller.signal });
      if (controller.signal.aborted) return;
      if (res.data && res.data.items) {
        setLogs(res.data.items);
        setTotal(res.data.total);
        setTotalPages(res.data.total_pages);
      } else {
        setLogs(Array.isArray(res.data) ? res.data : []);
      }
    } catch {
      if (!controller.signal.aborted) errorRef.current('Failed to load system audit logs.');
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
    };
    fetchAuditLogs();
    return () => controller.abort();
  }, [page, pageSize, appliedFilters]);

  // Apply current filter inputs from page 1 and reload audit logs.
  const handleApplyFilters = (e) => {
    e.preventDefault();
    setPage(1);
    setAppliedFilters({
      ...(actionFilter && { action: actionFilter }),
      ...(entityFilter && { entity_type: entityFilter }),
      ...(startDate && { start_date: new Date(startDate).toISOString() }),
      ...(endDate && { end_date: new Date(endDate).toISOString() }),
    });
  };

  // Clear all action, entity, and date filters and reset pagination to page 1.
  const handleResetFilters = () => {
    setActionFilter('');
    setEntityFilter('');
    setStartDate('');
    setEndDate('');
    setPage(1);
    setAppliedFilters({});
  };

  return (
    <div className="space-y-6 animate-fade-in font-sans">
      <div className="border-b border-neutral-200 pb-5">
        <span className="text-xs font-mono uppercase tracking-widest text-neutral-500">Security & Governance</span>
        <h1 className="workspace-title">Audit Logs & Access History</h1>
        <p className="text-xs text-neutral-600 mt-1">
          Review sign-ins, account changes, ticket updates, and role assignments.
        </p>
      </div>

      {/* Filter Bar */}
      <div className="workspace-panel p-4">
        <form onSubmit={handleApplyFilters} className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-[repeat(4,minmax(0,1fr))_auto] gap-3 text-xs">
          <div>
            <label htmlFor="audit-logs-action" className="block font-mono uppercase text-neutral-600 mb-1 text-[10px]">Action</label>
            <input
              id="audit-logs-action"
              name="action"
              type="text"
              placeholder="e.g. login_success, status_change"
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              className="w-full px-2.5 py-1.5 border border-neutral-300 rounded-none font-mono text-xs focus:outline-none focus:border-black"
            />
          </div>
          <div>
            <label htmlFor="audit-logs-entity-type" className="block font-mono uppercase text-neutral-600 mb-1 text-[10px]">Entity Type</label>
            <select
              id="audit-logs-entity-type"
              name="entity-type"
              value={entityFilter}
              onChange={(e) => setEntityFilter(e.target.value)}
              className="w-full px-2.5 py-1.5 border border-neutral-300 rounded-none font-mono text-xs bg-white focus:outline-none focus:border-black"
            >
              <option value="">All Entities</option>
              <option value="ticket">Ticket</option>
              <option value="user">User</option>
              <option value="auth">Auth</option>
            </select>
          </div>
          <div>
            <label htmlFor="audit-logs-from-date" className="block font-mono uppercase text-neutral-600 mb-1 text-[10px]">From Date</label>
            <input
              id="audit-logs-from-date"
              name="from-date"
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="w-full px-2.5 py-1.5 border border-neutral-300 rounded-none font-mono text-xs focus:outline-none focus:border-black"
            />
          </div>
          <div>
            <label htmlFor="audit-logs-to-date" className="block font-mono uppercase text-neutral-600 mb-1 text-[10px]">To Date</label>
            <input
              id="audit-logs-to-date"
              name="to-date"
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="w-full px-2.5 py-1.5 border border-neutral-300 rounded-none font-mono text-xs focus:outline-none focus:border-black"
            />
          </div>
          <div className="flex items-end gap-2">
            <button
              type="submit"
              className="flex-1 py-2 px-3 bg-black text-white hover:bg-neutral-800 font-mono uppercase tracking-wider text-[11px] font-semibold transition-colors"
            >
              Filter
            </button>
            <button
              type="button"
              onClick={handleResetFilters}
              className="py-2 px-3 border border-neutral-300 hover:bg-neutral-100 font-mono uppercase tracking-wider text-[11px] transition-colors"
            >
              Reset
            </button>
          </div>
        </form>
      </div>

      {loading ? (
        <LoadingState message="Retrieving immutable audit records..." />
      ) : (
        <div className="space-y-4">
          <div className="workspace-panel overflow-x-auto" role="region" aria-label="Audit logs table, scroll horizontally for more columns" tabIndex={0}>
            <table className="workspace-table w-full text-left text-xs border-collapse font-mono">
              <thead>
                <tr className="bg-neutral-50 border-b border-neutral-200 uppercase tracking-wider text-neutral-600">
                  <th className="p-3">ID</th>
                  <th className="p-3">Action</th>
                  <th className="p-3">Entity</th>
                  <th className="p-3">Actor</th>
                  <th className="p-3">Diff / State</th>
                  <th className="p-3">IP / Client</th>
                  <th className="p-3 text-right">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-200">
                {logs.length === 0 ? (
                  <tr>
                    <td colSpan="7" className="p-6 text-center text-neutral-400 uppercase tracking-wider">
                      No matching audit records found.
                    </td>
                  </tr>
                ) : (
                  logs.map((log) => (
                    <tr key={log.id} className="hover:bg-neutral-50/70 transition-colors">
                      <td className="p-3 text-neutral-400">#{log.id}</td>
                      <td className="p-3 uppercase font-semibold text-neutral-900">
                        <span className="inline-block px-1.5 py-0.5 bg-neutral-100 border border-neutral-200 text-[10px]">
                          {log.action}
                        </span>
                      </td>
                      <td className="p-3 text-neutral-700">
                        {log.entity_type} {log.entity_id || log.ticket_id ? `#${log.entity_id || log.ticket_id}` : '—'}
                      </td>
                      <td className="p-3 text-neutral-800">
                        {log.actor_id ? `User #${log.actor_id}` : 'System / Unauth'}
                      </td>
                      <td className="p-3 max-w-xs truncate text-neutral-600">
                        {log.new_values ? (
                          <span title={JSON.stringify(log.new_values, null, 2)}>
                            {JSON.stringify(log.new_values)}
                          </span>
                        ) : '—'}
                      </td>
                      <td className="p-3 text-neutral-500 text-[11px] truncate max-w-[140px]" title={log.user_agent || ''}>
                        {log.ip_address || '—'}
                      </td>
                      <td className="p-3 text-right text-neutral-500 whitespace-nowrap">
                        {new Date(log.created_at).toLocaleString()}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          {/* Pagination Controls */}
          <div className="flex items-center justify-between border-t border-neutral-200 pt-3 text-xs font-mono">
            <span className="text-neutral-500">
              Showing {logs.length} of {total} records (Page {page} of {totalPages})
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                aria-label="Previous audit log page"
                disabled={page <= 1}
                onClick={() => setPage(page - 1)}
                className="p-1.5 border border-neutral-300 disabled:opacity-40 disabled:cursor-not-allowed hover:bg-neutral-100"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                type="button"
                aria-label="Next audit log page"
                disabled={page >= totalPages}
                onClick={() => setPage(page + 1)}
                className="p-1.5 border border-neutral-300 disabled:opacity-40 disabled:cursor-not-allowed hover:bg-neutral-100"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
