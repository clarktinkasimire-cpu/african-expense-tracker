// 1. Profile
const profileForm = $("#profile");
profileForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  await api("/api/profile/", "PATCH", Object.fromEntries(new FormData(profileForm)));
  notice("Profile saved.");
});

// 2. Accounts and categories share the same list + form behaviour
function manage(url, list, form, describe, canChange) {
  async function load() {
    const items = await api(url);
    list.replaceChildren(...items.map((item) => {
      const li = el("li", "flex items-center justify-between gap-2 py-2 text-sm");
      li.append(el("span", "", describe(item)));
      if (!canChange(item)) return li;
      const actions = el("span", "whitespace-nowrap");
      const edit = el("button", "mr-3 underline", "Edit");
      const remove = el("button", "text-red-700 underline", "Delete");
      edit.onclick = () => {
        for (const [key, value] of Object.entries(item)) if (form.elements[key]) form.elements[key].value = value;
      };
      remove.onclick = async () => {
        const extra = url.includes("accounts") ? " ALL its transactions will be deleted too." : "";
        if (!confirm(`Delete "${item.name}"?${extra}`)) return;
        await api(`${url}${item.id}/`, "DELETE");
        form.reset();
        form.elements.id.value = "";
        await load();
      };
      actions.append(edit, remove);
      li.append(actions);
      return li;
    }));
  }
  form.addEventListener("reset", () => (form.elements.id.value = ""));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const { id, ...body } = Object.fromEntries(new FormData(form));
    await api(id ? `${url}${id}/` : url, id ? "PATCH" : "POST", body);
    form.reset();
    notice("Saved.");
    await load();
  });
  load();
}

manage("/api/accounts/", $("#accounts"), $("#accountForm"),
  (a) => `${a.name}: ${fmt(a.current_balance, a.currency)}`, () => true);
manage("/api/categories/", $("#categories"), $("#categoryForm"),
  (c) => `${c.icon} ${c.name} (${c.type.toLowerCase()})`, (c) => !c.is_default);

(async () => {
  const profile = await api("/api/profile/");
  for (const [key, value] of Object.entries(profile)) profileForm.elements[key].value = value;
})();
