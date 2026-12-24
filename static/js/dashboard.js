// 1. Summary cards, budget bar and category chart
async function loadDashboard() {
  const params = new URLSearchParams({ month: $("#month").value, currency: $("#currency").value });
  const data = await api(`/api/dashboard/?${params}`);
  for (const key of ["income", "spending", "fees", "net"]) $(`#${key}`).textContent = fmt(data[key], data.currency);
  $("#transfers").textContent = `Transfers out (not counted as spending): ${fmt(data.transfers_out, data.currency)}`;
  drawBudget(data.budget);
  drawChart(data);
}

function drawBudget(b) {
  const percent = b.percent_used || 0;
  const colour = { over: "bg-red-600", at_risk: "bg-amber-500" }[b.status] || "bg-emerald-600";
  $("#bar").className = `h-full ${colour}`;
  $("#bar").style.width = `${Math.min(percent, 100)}%`;
  $("#progress").setAttribute("aria-valuenow", percent);
  if (b.status === "no_budget") {
    $("#budgetText").textContent = "No budget set";
    $("#budgetNote").textContent = "Set one under Accounts & settings.";
    return;
  }
  $("#budgetText").textContent = `${fmt(b.spent, b.currency)} of ${fmt(b.budget)} (${percent}%)`;
  const words = { on_track: "On track.", at_risk: "At this pace you will go over.", over: "Over budget." };
  $("#budgetNote").textContent = `${words[b.status]} Projected month-end: ${fmt(b.projected_month_end, b.currency)} (simple daily average).`;
}

function drawChart(data) {
  const chart = $("#chart");
  chart.replaceChildren();
  if (!data.categories.length) chart.append(el("p", "text-sm text-stone-500", "No spending in this month."));
  const largest = Number(data.categories[0]?.total || 1);
  const sum = Number(data.spending);
  data.categories.forEach((c) => {
    const row = el("div");
    const head = el("div", "flex justify-between gap-2 text-sm");
    head.append(el("span", "", `${c.icon} ${c.name}`),
      el("span", "tabular-nums", `${fmt(c.total)} · ${Math.round((c.total / sum) * 100)}%`));
    const track = el("div", "mt-1 h-2 rounded-full bg-stone-200");
    const bar = el("div", "h-2 rounded-full bg-emerald-700");
    bar.style.width = `${(c.total / largest) * 100}%`;
    track.append(bar);
    row.append(head, track);
    chart.append(row);
  });
}

// 2. AI chat
const history = [];
function bubble(text, mine) {
  const node = el("div", `w-fit max-w-[90%] whitespace-pre-wrap rounded-lg px-3 py-2 text-sm ${mine ? "ml-auto bg-emerald-800 text-white" : "bg-stone-100"}`, text);
  $("#chat").append(node);
  $("#chat").scrollTop = $("#chat").scrollHeight;
  return node;
}
let busy = false;
async function ask(question) {
  if (busy) return;
  busy = true;
  bubble(question, true);
  history.push({ role: "user", content: question });
  const reply = bubble("Thinking…", false);
  try {
    const data = await api("/api/ai/chat/", "POST", { messages: history.slice(-10) });
    reply.textContent = data.reply + (data.mode === "offline" ? "\n(built-in answer, no AI model)" : "");
    history.push({ role: "assistant", content: data.reply.slice(0, 4000) });
  } catch (error) {
    reply.textContent = error.message;
    history.pop();
  }
  busy = false;
}
$("#chatForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const question = $("#question").value.trim();
  if (question) ask(question);
  $("#question").value = "";
});
document.querySelectorAll("button.chip").forEach((node) => {
  node.addEventListener("click", () => ask(node.textContent));
});

// 3. Start with the current month and the user's currency
(async () => {
  const now = new Date();
  $("#month").value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  $("#currency").value = (await api("/api/profile/")).default_currency;
  $("#month").addEventListener("change", loadDashboard);
  $("#currency").addEventListener("change", loadDashboard);
  await loadDashboard();
})();
