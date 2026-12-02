// App uses this guard to wait for AuthContext, redirect guests and apply role-based navigation.

import React from 'react';
import { Navigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { LoadingState } from '../components/TableControls';

// Wait for the initial profile check before redirecting.
export const ProtectedRoute = ({ children, allowedRoles }) => {
  const { user, loading } = useAuth();

  // Step 1: Wait while AuthContext checks sessionStorage and /auth/me
  if (loading) {
    return <LoadingState message="Authenticating session..." />;
  }

  // Step 2: Redirect unauthenticated visitors to /login
  if (!user) {
    return <Navigate to="/login" replace />;
  }

  // Step 3: Enforce role-based access (redirect to the user's own dashboard if unauthorized)
  if (allowedRoles && !allowedRoles.includes(user.role)) {
    if (user.role === 'admin') return <Navigate to="/admin/dashboard" replace />;
    if (user.role === 'technician') return <Navigate to="/technician/dashboard" replace />;
    return <Navigate to="/employee/dashboard" replace />;
  }

  return children;
};
