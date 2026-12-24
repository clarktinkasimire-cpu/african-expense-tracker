let categories = [], preview = [];

// 1. Ask the server to parse (nothing is saved yet)
$("#parseForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const body = new FormData();
  body.append("account", $("#account").value);
  if ($("#file").files[0]) body.append("file", $("#file").files[0]);
  else body.append("text", $("#text").value);
  $("#preview").replaceChildren();
  $("#save").classList.add("hidden");
  const data = await api("/api/transactions/parse-sms/", "POST", body);
  preview = data.rows;
  $("#errors").replaceChildren(...data.errors.map((e) => el("li", "", e)));
  $("#preview").replaceChildren(...preview.map(renderCard));
  $("#save").classList.toggle("hidden", !preview.length);
  notice(`${preview.length} transaction(s) found. Check them before saving.`);
});

// 2. One editable card per parsed transaction
function field(label, input) {
  const wrap = el("label", "label", label);
  input.className = "field w-full";
  wrap.append(input);
  return wrap;
}
function input(row, key, type = "text") {
  const node = document.createElement("input");
  node.type = type;
  if (type === "number") node.step = "0.01";
  node.value = row[key];
  node.oninput = () => (row[key] = node.value);
  return node;
}
function renderCard(row) {
  const card = el("div", `card ${row.duplicate ? "opacity-60" : ""}`);
  const head = el("label", "flex items-center gap-2 font-medium");
  const tick = document.createElement("input");
  tick.type = "checkbox";
  row.selected = !row.duplicate && !row.currency_mismatch;
  tick.checked = row.selected;
  tick.disabled = row.duplicate;
  tick.onchange = () => (row.selected = tick.checked);
  head.append(tick, el("span", "", `${showDateTime(row.timestamp)} · ref ${row.reference_code || "none"}`));
  if (row.duplicate) head.append(el("span", "rounded bg-amber-200 px-2 text-xs", "Duplicate – will be skipped"));

  const type = document.createElement("select");
  type.add(new Option("Money out", "DEBIT"));
  type.add(new Option("Money in", "CREDIT"));
  type.value = row.transaction_type;
  type.onchange = () => (row.transaction_type = type.value);
  const category = document.createElement("select");
  fillSelect(category, categories, (c) => c.name, "Uncategorised");
  category.value = row.category ?? "";
  category.onchange = () => (row.category = category.value || null);

  const grid = el("div", "mt-2 grid gap-2 sm:grid-cols-5");
  grid.append(field("Merchant", input(row, "merchant_or_counterparty")), field("Amount", input(row, "amount", "number")),
    field("Fee", input(row, "fee_amount", "number")), field("Direction", type), field("Category", category));
  card.append(head, grid);
  if (row.new_balance !== null) card.append(el("p", "mt-2 text-sm", `New balance in message: ${fmt(row.new_balance)}`));
  row.warnings.forEach((w) => card.append(el("p", "mt-1 text-sm text-amber-800", `⚠ ${w}`)));
  card.append(el("p", "mt-2 break-words text-xs text-stone-500", row.raw_narration));
  return card;
}

// 3. Save the ticked rows
$("#save").onclick = async () => {
  const rows = preview.filter((r) => r.selected).map(({ selected, duplicate, warnings, currency_mismatch, ...r }) => r);
  if (!rows.length) return notice("Nothing selected.", true);
  $("#save").disabled = true;
  try {
    const result = await api("/api/transactions/import/", "POST", { rows });
    notice(`Saved ${result.created}. Skipped ${result.skipped_duplicates} duplicate(s).`);
    $("#preview").replaceChildren();
    $("#errors").replaceChildren();
    $("#parseForm").reset();
    $("#save").classList.add("hidden");
  } finally {
    $("#save").disabled = false;
  }
};

(async () => {
  const [accounts, cats] = await Promise.all([api("/api/accounts/"), api("/api/categories/")]);
  categories = cats;
  fillSelect($("#account"), accounts, (a) => `${a.name} (${a.currency})`);
  if (!accounts.length) notice("Create an account first, under Accounts & settings.", true);
})();
