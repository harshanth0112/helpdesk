// Shared Axios client for browser requests to FastAPI.

import axios from 'axios';

// Resolve the backend /api/v1 base URL from Vite env vars or local default.
const getBaseUrl = () => {
  // Accept either a complete API URL or a server root from deployment config.
  if (import.meta.env.VITE_API_URL) return import.meta.env.VITE_API_URL;
  if (import.meta.env.VITE_API_BASE_URL) return `${import.meta.env.VITE_API_BASE_URL}/api/v1`;
  return 'http://127.0.0.1:8000/api/v1';
};

const api = axios.create({
  baseURL: getBaseUrl(),
  headers: {
    'Content-Type': 'application/json',
  },
});

// Share one refresh request among concurrent API calls that receive 401, so
// a burst of expired requests does not rotate the same refresh token repeatedly.
let refreshPromise = null;

api.interceptors.request.use(
  (config) => {
    const token = sessionStorage.getItem('access_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// For a 401, call routes/auth.py to rotate the refresh token and replay the
// request once. Exclude login and refresh to avoid a retry loop.
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    if (error.response?.status === 401 && !originalRequest._retry && !originalRequest.url?.includes('/auth/login') && !originalRequest.url?.includes('/auth/refresh')) {
      originalRequest._retry = true;
      const refreshToken = sessionStorage.getItem('refresh_token');
      if (refreshToken) {
        try {
          if (!refreshPromise) {
            refreshPromise = axios
              .post(`${api.defaults.baseURL}/auth/refresh`, {
                refresh_token: refreshToken,
              })
              .then((res) => {
                const { access_token, refresh_token: newRefreshToken } = res.data;
                sessionStorage.setItem('access_token', access_token);
                if (newRefreshToken) {
                  sessionStorage.setItem('refresh_token', newRefreshToken);
                }
                return access_token;
              })
              .finally(() => {
                refreshPromise = null;
              });
          }

          const accessToken = await refreshPromise;
          originalRequest.headers = originalRequest.headers || {};
          originalRequest.headers.Authorization = `Bearer ${accessToken}`;
          return api(originalRequest);
        } catch (refreshErr) {
          sessionStorage.removeItem('access_token');
          sessionStorage.removeItem('refresh_token');
          window.location.href = '/login';
          return Promise.reject(refreshErr);
        }
      }
    }
    return Promise.reject(error);
  }
);

export default api;
