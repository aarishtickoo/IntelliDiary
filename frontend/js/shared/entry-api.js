export async function api(path, options = {}) {
  const token = localStorage.getItem("id_token");
  if (!token) {
    window.location.replace("/frontend/html/authentication.html");
    throw new Error("Sign in to continue.");
  }

  const headers = { Authorization: `Bearer ${token}` };
  if (!(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const response = await fetch(path, { ...options, headers });
  if (response.status === 204) return null;

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const message = Array.isArray(detail)
      ? detail.map(error => error.msg).join(" ")
      : detail || `Request failed (${response.status}).`;
    throw new Error(message);
  }
  return data;
}

export const entryTypeNames = { one_time: "One-time", recurring: "Recurring" };

export function formatEntryDate(value, includeTime = false) {
  if (!value) return "";
  const dateOnly = value.length === 10;
  const timestamp = dateOnly || /(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? value : `${value}Z`;
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    ...(includeTime && !dateOnly ? { timeStyle: "short" } : {}),
    ...(dateOnly ? { timeZone: "UTC" } : {})
  }).format(date);
}
