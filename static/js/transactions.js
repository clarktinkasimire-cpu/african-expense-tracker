let page = 1, editing = null;
const filters = $("#filters"), form = $("#form"), dialog = $("#dialog");

async function loadRows() {
  const params = new URLSearchParams(new FormData(filters));
  params.set("page", page);
  const data = await api(`/api/transactions/?${params}`);
  $("#count").textContent = `${data.count} transactions · page ${page}`;
  $("#prev").disabled = !data.previous;
  $("#next").disabled = !data.next;
  $("#rows").replaceChildren(...data.results.map(renderRow));
}

function renderRow(t) {
  const tr = el("tr", "border-b align-top");
  const details = el("td", "cell", t.merchant_or_counterparty || "—");
  details.append(el("div", "break-all text-xs text-stone-500", t.reference_code));
  const category = t.category_name ? `${t.category_icon} ${t.category_name}` : "Uncategorised";
  const fee = Number(t.fee_amount) ? ` · fee ${fmt(t.fee_amount)}` : "";
  details.append(el("div", "text-xs text-stone-500 sm:hidden", `${showDate(t.timestamp)} · ${category} · ${t.account_name}${fee}`));
  const sign = t.transaction_type === "CREDIT" ? "+" : "−";
  const actions = el("td", "cell text-right sm:whitespace-nowrap");
  const edit = el("button", "block underline sm:mr-3 sm:inline", "Edit");
  const remove = el("button", "text-red-700 underline", "Delete");
  edit.onclick = () => openForm(t);
  remove.onclick = async () => {
    if (!confirm("Delete this transaction? The account balance will be adjusted.")) return;
    await api(`/api/transactions/${t.id}/`, "DELETE");
    if ($("#rows").children.length === 1 && page > 1) page--;
    await loadRows();
  };
  actions.append(edit, remove);
  tr.append(el("td", "cell hidden whitespace-nowrap sm:table-cell", showDate(t.timestamp)), details,
    el("td", "cell hidden sm:table-cell", category),
    el("td", "cell hidden sm:table-cell", t.account_name),
    el("td", `cell whitespace-nowrap text-right tabular-nums ${sign === "+" ? "text-emerald-700" : ""}`, `${sign} ${fmt(t.amount, t.currency)}`),
    el("td", "cell hidden text-right tabular-nums sm:table-cell", Number(t.fee_amount) ? fmt(t.fee_amount) : ""), actions);
  return tr;
}

function openForm(t) {
  editing = t || null;
  form.reset();
  $("#formError").textContent = "";
  $("#formTitle").textContent = t ? "Edit transaction" : "Add transaction";
  form.elements.timestamp.value = zoneValue(t ? new Date(t.timestamp) : new Date());
  if (t) {
    for (const name of ["account", "category", "transaction_type", "amount", "fee_amount", "merchant_or_counterparty", "reference_code"])
      form.elements[name].value = t[name] ?? "";
  }
  dialog.showModal();
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const body = Object.fromEntries(new FormData(form));
  body.category = body.category || null;
  body.fee_amount = body.fee_amount || "0";
  try {
    await api(editing ? `/api/transactions/${editing.id}/` : "/api/transactions/", editing ? "PATCH" : "POST", body);
    dialog.close();
    notice("Saved.");
    await loadRows();
  } catch (error) {
    $("#formError").textContent = error.message;
  }
});
$("#add").onclick = () => openForm();
$("#cancel").onclick = () => dialog.close();
$("#prev").onclick = () => { page--; loadRows(); };
$("#next").onclick = () => { page++; loadRows(); };
filters.addEventListener("submit", (event) => event.preventDefault());
filters.addEventListener("input", () => { page = 1; loadRows(); });

(async () => {
  const [accounts, categories] = await Promise.all([api("/api/accounts/"), api("/api/categories/")]);
  fillSelect(filters.elements.account, accounts, (a) => a.name, "All");
  fillSelect(filters.elements.category, categories, (c) => c.name, "All");
  fillSelect(form.elements.account, accounts, (a) => `${a.name} (${a.currency})`);
  fillSelect(form.elements.category, categories, (c) => c.name, "Uncategorised");
  await loadRows();
})();
