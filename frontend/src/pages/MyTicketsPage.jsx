// Ticket list route owns search, filter, sorting and pagination state.

import React, { useState, useEffect, useCallback } from 'react';
import { Link } from 'react-router-dom';
import api from '../services/api';
import { useAuth } from '../context/AuthContext';
import { TicketTable } from '../components/TicketTable';
import { Pagination } from '../components/TableControls';
import { PageHeader, TableSkeleton, EmptyState, ErrorState } from '../components/UIComponents';
import { PlusCircle, Search } from 'lucide-react';

// Searchable, filterable, sortable, and paginated ticket directory page.
export const MyTicketsPage = () => {
  const [tickets, setTickets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [errorState, setErrorState] = useState(false);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState('');
  const [activeSearch, setActiveSearch] = useState('');
  const [retry, setRetry] = useState(0);
  const [status, setStatus] = useState('');
  const [priority, setPriority] = useState('');
  const [scopeFilter, setScopeFilter] = useState('all'); // 'all' | 'mine' | 'assigned_to_me'
  const [sortBy, setSortBy] = useState('created_at');
  const [sortOrder, setSortOrder] = useState('desc');

  const { user } = useAuth();
  const userId = user?.id;

  // Send the table query state to routes/tickets.py.
  const fetchTickets = useCallback(async (signal) => {
    setLoading(true);
    setErrorState(false);
    try {
      const params = {
        page,
        page_size: 10,
        search: activeSearch || undefined,
        status: status || undefined,
        priority: priority || undefined,
        requester_id: scopeFilter === 'mine' ? userId : undefined,
        assigned_to: scopeFilter === 'assigned_to_me' ? userId : undefined,
        sort_by: sortBy,
        sort_order: sortOrder,
      };
      const res = await api.get('/tickets', { params, signal });
      if (signal.aborted) return;
      setTickets(res.data.items);
      setTotalPages(res.data.total_pages);
      setTotal(res.data.total);
    } catch {
      if (!signal.aborted) setErrorState(true);
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [activeSearch, page, priority, scopeFilter, sortBy, sortOrder, status, userId]);

  useEffect(() => {
    const controller = new AbortController();
    fetchTickets(controller.signal);
    return () => controller.abort();
  }, [fetchTickets, retry]);

  const hasFilters = Boolean(activeSearch || status || priority || scopeFilter !== 'all');

  const resetFilters = () => {
    setSearch('');
    setActiveSearch('');
    setStatus('');
    setPriority('');
    setScopeFilter('all');
    setPage(1);
  };

  // Commit the input as the API search term and reset the page so the search begins with its
  // first results.
  const handleSearchSubmit = (e) => {
    e.preventDefault();
    setPage(1);
    setActiveSearch(search.trim());
  };

  // Toggle asc/desc when clicking the active sort column, or switch to a new column.
  const handleSort = (field) => {
    if (sortBy === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSortBy(field);
      setSortOrder('asc');
    }
    setPage(1);
  };

  return (
    <div className="space-y-6 animate-fade-in font-sans">
      {/* Page Header */}
      <PageHeader
        category="Support Workspace"
        title="Tickets"
        description="Search by ticket number or subject, then narrow the list by status, priority, or assignment."
        actions={
          <Link
            to="/employee/create-ticket"
            className="inline-flex items-center gap-2 px-4 py-2.5 bg-black text-white hover:bg-neutral-800 text-xs font-mono uppercase tracking-wider font-semibold transition-colors shrink-0"
          >
            <PlusCircle className="w-4 h-4" />
            <span>Create Ticket</span>
          </Link>
        }
      />

      {/* Filter and Search Bar */}
      <div className="workspace-panel p-4 flex flex-col gap-4 xl:flex-row xl:items-center">
        <form onSubmit={handleSearchSubmit} className="flex min-w-0 flex-1 gap-2">
          <div className="relative flex-1 max-sm:min-w-0">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
            <input
              type="search"
              aria-label="Search by ticket ID or subject"
              name="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by ticket ID or subject..."
              className="w-full pl-9 pr-3 py-1.5 text-xs border border-neutral-300 focus:border-black focus:outline-none bg-white rounded-none"
            />
          </div>
          <button
            type="submit"
            className="px-4 py-1.5 bg-neutral-900 text-white text-xs font-mono uppercase hover:bg-black transition-colors"
          >
            Search
          </button>
        </form>

        <div className="flex flex-wrap items-center gap-2 [&>select]:w-full sm:[&>select]:w-auto">
          <select
            aria-label="Ticket scope"
            value={scopeFilter}
            onChange={(e) => {
              setScopeFilter(e.target.value);
              setPage(1);
            }}
            className="px-3 py-1.5 border border-neutral-300 text-xs font-mono uppercase bg-white rounded-none focus:outline-none focus:border-black"
          >
            <option value="all">All Tickets</option>
            <option value="mine">Created By Me</option>
            {(user?.role === 'technician' || user?.role === 'admin') && (
              <option value="assigned_to_me">Assigned to Me</option>
            )}
          </select>

          <select
            aria-label="Ticket status"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
            className="px-3 py-1.5 border border-neutral-300 text-xs font-mono uppercase bg-white rounded-none focus:outline-none focus:border-black"
          >
            <option value="">All Statuses</option>
            <option value="open">Open</option>
            <option value="assigned">Assigned</option>
            <option value="in_progress">In Progress</option>
            <option value="pending">Pending</option>
            <option value="resolved">Resolved</option>
            <option value="closed">Closed</option>
          </select>

          <select
            aria-label="Ticket priority"
            value={priority}
            onChange={(e) => {
              setPriority(e.target.value);
              setPage(1);
            }}
            className="px-3 py-1.5 border border-neutral-300 text-xs font-mono uppercase bg-white rounded-none focus:outline-none focus:border-black"
          >
            <option value="">All Priorities</option>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="critical">Critical</option>
          </select>
        </div>
      </div>

      {/* Table Content */}
      {loading ? (
        <TableSkeleton rows={8} cols={6} />
      ) : errorState ? (
        <ErrorState onRetry={() => setRetry((attempt) => attempt + 1)} />
      ) : tickets.length === 0 ? (
        <EmptyState
          title="No Tickets Found"
          message={
            hasFilters
              ? 'Try a different search or clear the filters.'
              : 'Tickets visible to your account will appear here.'
          }
          action={
            hasFilters ? (
              <button type="button" onClick={resetFilters} className="min-h-11 rounded bg-black px-4 text-sm font-semibold text-white hover:bg-neutral-800">
                Clear Filters
              </button>
            ) : <Link
              to="/employee/create-ticket"
              className="px-4 py-2 bg-black text-white text-xs font-mono uppercase hover:bg-neutral-800"
            >
              Submit First Ticket
            </Link>
          }
        />
      ) : (
        <div className="space-y-3">
          <TicketTable
            tickets={tickets}
            onSort={handleSort}
            sortBy={sortBy}
            sortOrder={sortOrder}
            currentUserId={user?.id}
          />
          <Pagination
            page={page}
            totalPages={totalPages}
            total={total}
            pageSize={10}
            onPageChange={(p) => setPage(p)}
          />
        </div>
      )}
    </div>
  );
};
