// Shared helpers. User data is only ever inserted with textContent (no innerHTML), which prevents XSS.
function csrfToken() {
  const match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

// 1. Call the API. Sends the CSRF token and turns errors into readable messages.
async function api(url, method = "GET", body) {
  const options = { method, headers: { "X-CSRFToken": csrfToken() } };
  if (body instanceof FormData) options.body = body;
  else if (body) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(url, options);
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(errorText(data) || `Request failed (${response.status})`);
  return data;
}

function errorText(data) {
  if (typeof data === "string") return data;
  if (Array.isArray(data)) return data.map(errorText).filter(Boolean).join(" ");
  return Object.entries(data || {})
    .map(([key, value]) => {
      const text = errorText(value);
      return text && (key === "detail" || !isNaN(key) ? text : `${key}: ${text}`);
    })
    .filter(Boolean).join(" ");
}

// 2. Small DOM helpers
const $ = (selector) => document.querySelector(selector);
function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}
function notice(message, isError = false) {
  const box = $("#notice");
  box.textContent = message;
  box.className = `mb-4 rounded-lg border px-4 py-3 text-sm ${isError ? "border-red-300 bg-red-50 text-red-800" : "border-emerald-300 bg-emerald-50 text-emerald-900"}`;
}
function fmt(amount, currency = "") {
  const number = Number(amount).toLocaleString("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return currency ? `${currency} ${number}` : number;
}
// Dates are shown and typed in the app's time zone (TIME_ZONE in .env), not the browser's
const appZone = document.body.dataset.tz;
const showDate = (iso) => new Date(iso).toLocaleDateString("en-GB", { timeZone: appZone });
const showDateTime = (iso) => new Date(iso).toLocaleString("en-GB", { timeZone: appZone });
// "YYYY-MM-DDTHH:MM" for datetime-local inputs; the server reads it in the same zone
const zoneValue = (date) => date.toLocaleString("sv-SE", { timeZone: appZone }).slice(0, 16).replace(" ", "T");
function fillSelect(select, items, label, blank) {
  select.replaceChildren();
  if (blank !== undefined) select.add(new Option(blank, ""));
  items.forEach((item) => select.add(new Option(label(item), item.id)));
}
window.addEventListener("unhandledrejection", (event) => notice(event.reason.message, true));
