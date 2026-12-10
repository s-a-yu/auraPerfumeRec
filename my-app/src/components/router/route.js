import React from "react";
import { Navigate, Outlet } from "react-router-dom";
import { useAuth } from "../hooks/AuthProvider";

const PrivateRoute = () => {
  const { token, loading } = useAuth();
  if (loading) return null; // wait for Supabase to restore the session before redirecting
  if (!token) return <Navigate to="/login" />;
  return <Outlet />;
};

export default PrivateRoute;
