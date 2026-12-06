/**
 * Starting point for connecting the frontend to the FastAPI backend + Supabase.
 *
 * NOTE: index.html in this folder is the working prototype and stores its data in the
 * browser (localStorage). It does NOT call this file yet. To connect it, replace the
 * localStorage reads/writes in index.html with the functions below, one feature at a time
 * (events first, then tasks, subjects, absentees ...).
 *
 * Usage (add before your own script):
 *   <script src="https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2"></script>
 *   <script src="api-client.js"></script>
 */
const SUPABASE_URL = "https://qhckrrqortgydtmqdvkw.supabase.co";
const SUPABASE_ANON_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InFoY2tycnFvcnRneWR0bXFkdmt3Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTU0MTUxNDQsImV4cCI6MjExMDk5MTE0NH0.t0biVdB49LiHmJ6kQh1qrSsQPUPAq5jmh9IXhx3vt4U";   // the anon key is safe in the browser; the service key is NOT
const API_URL = "http://127.0.0.1:8000";

const sb = window.supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY);

/** Register: the database trigger creates the profile row from name + role. */
async function register(name, email, password, role) {
  const { data, error } = await sb.auth.signUp({ email, password, options: { data: { name, role } } });
  if (error) throw error;
  return data;
}

async function login(email, password) {
  const { data, error } = await sb.auth.signInWithPassword({ email, password });
  if (error) throw error;
  return data;
}

const logout = () => sb.auth.signOut();

/** Every API call sends the Supabase access token; the backend verifies it. */
async function api(path, options = {}) {
  const { data } = await sb.auth.getSession();
  const token = data.session && data.session.access_token;
  if (!token) throw new Error("Please log in first");
  const res = await fetch(API_URL + path, {
    ...options,
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token, ...(options.headers || {}) },
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const body = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) { const e = new Error((body && (body.detail.message || body.detail)) || res.statusText); e.status = res.status; e.detail = body && body.detail; throw e; }
  return body;
}

// Examples
const getMe = () => api("/me");                                           // role + profile -> choose the dashboard
const listEvents = (from, to) => api(`/events?from=${from}&to=${to}`);
const createEvent = (ev, force = false) => api(`/events?force=${force}`, { method: "POST", body: ev });
const proposePlan = (req) => api("/planner/propose", { method: "POST", body: req });
const acceptPlan = (sessions) => api("/planner/accept", { method: "POST", body: { sessions } });
const absentReport = (period, classId) => api(`/absentees/report?period=${period}` + (classId ? `&class_id=${classId}` : ""));
const askAgent = (message) => api("/chat", { method: "POST", body: { message } });
