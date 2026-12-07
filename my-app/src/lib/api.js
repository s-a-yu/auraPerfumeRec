export const API_URL = (process.env.REACT_APP_API_URL || "http://localhost:8000").replace(/\/$/, "");

// Small fetch wrapper for the FastAPI backend. Pass `token` for endpoints that need a login.
export async function apiFetch(path, { token, method = "GET", body, params } = {}) {
  const url = new URL(API_URL + path);
  if (params) Object.entries(params).forEach(([k, v]) => v != null && url.searchParams.set(k, v));

  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["Authorization"] = `Bearer ${token}`;

  let res;
  try {
    res = await fetch(url, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  } catch {
    // fetch only throws when no response arrived: server down, asleep, or a crash without CORS headers.
    throw new Error("Can't reach Aura's server right now. It may be waking up; please try again in a few seconds.");
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(data?.detail || `Request failed (${res.status})`);
  return data;
}
