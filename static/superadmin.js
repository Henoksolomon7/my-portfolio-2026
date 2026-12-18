const $ = s => document.querySelector(s);
const SECTIONS = { overview: "Overview", users: "Creators" };
const filters = { q: "", status: "", page: 1 };
let view = "overview", timer;

const h = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };
const date = s => (s ? new Date(s).toLocaleDateString() : "Never");
const toast = text => { $("#toast").textContent = text; clearTimeout(timer); timer = setTimeout(() => ($("#toast").textContent = ""), 4000); };

async function api(url, method = "GET", body) {
  const res = await fetch(url, { method, headers: { "X-Admin": "1", ...(body && { "Content-Type": "application/json" }) }, body: body && JSON.stringify(body) });
  if (res.status === 401) location.href = "/auth/login";
  if (!res.ok) throw new Error(res.status);
  return res.json();
}

function askDelete(user) {
  $("#cTitle").textContent = `Delete ${user.name || user.username}?`;
  $("#cText").textContent = "This permanently removes the account, portfolio, inquiries and uploaded files. It cannot be undone.";
  $("#cInput").value = ""; $("#cOk").disabled = true;
  $("#cInput").oninput = e => ($("#cOk").disabled = e.target.value !== user.username);
  $("#confirm").onclose = async () => {
    if ($("#confirm").returnValue !== "ok") return;
    try { await api(`/api/sa/users/${user.id}`, "DELETE", { confirm: user.username }); toast("Account deleted."); show(); }
    catch { toast("Could not delete the account."); }
  };
  $("#confirm").returnValue = ""; $("#confirm").showModal();
}

function userRow(u) {
  const actions = h("div", { className: "row-actions" });
  if (u.hasPortfolio) actions.append(h("a", { className: "button", href: `/portfolio/${u.username}`, target: "_blank", textContent: "View" }));
  if (u.role === "creator") {
    actions.append(h("button", { textContent: u.active ? "Suspend" : "Activate", onclick: async () => {
      try { await api(`/api/sa/users/${u.id}/status`, "POST", { active: !u.active }); toast(u.active ? "Account suspended." : "Account activated."); show(); }
      catch { toast("Could not change the status."); } } }),
      h("button", { className: "danger", textContent: "Delete", onclick: () => askDelete(u) }));
  }
  const badge = (text, cls) => h("span", { className: `badge ${cls}`, textContent: text });
  return h("tr", {},
    h("td", {}, u.name || "(no name)", h("small", { textContent: `${u.email} | @${u.username}` })),
    h("td", {}, u.role === "super_admin" ? badge("Super Admin", "live") : badge(u.active ? "Active" : "Suspended", u.active ? "ok" : "bad"), u.verified ? "" : badge("Unverified", "")),
    h("td", {}, u.hasPortfolio ? badge(u.published ? "Published" : "Private", u.published ? "live" : "") : "None yet"),
    h("td", { textContent: `${u.storageMB} MB` }), h("td", { textContent: date(u.joined) }), h("td", { textContent: date(u.lastLogin) }), h("td", {}, actions));
}

const table = users => h("div", { className: "scroll" }, h("table", {},
  h("thead", {}, h("tr", {}, ...["Creator", "Status", "Portfolio", "Storage", "Joined", "Last sign-in", ""].map(t => h("th", { textContent: t })))),
  h("tbody", {}, ...(users.length ? users.map(userRow) : [h("tr", {}, h("td", { colSpan: 7, textContent: "No accounts match." }))]))));

async function overview() {
  const [s, list] = await Promise.all([api("/api/sa/stats"), api("/api/sa/users")]);
  const stat = (n, label) => h("div", { className: "stat" }, h("b", { textContent: n }), label);
  return h("div", {}, h("div", { className: "stats" }, stat(s.creators, "Creators"), stat(s.active, "Active"), stat(s.suspended, "Suspended"),
    stat(s.new7, "New this week"), stat(s.published, "Published portfolios"), stat(`${s.storageMB} MB`, "Storage used"), stat(s.inquiries, "Inquiries")),
    h("h2", { textContent: "Latest sign-ups" }), table(list.users.slice(0, 5)));
}

async function users() {
  const data = await api(`/api/sa/users?${new URLSearchParams(filters)}`);
  const search = h("input", { type: "search", placeholder: "Search name, email or username", ariaLabel: "Search", value: filters.q });
  search.oninput = () => { clearTimeout(timer); timer = setTimeout(() => { filters.q = search.value; filters.page = 1; show(search); }, 300); };
  const status = h("select", { ariaLabel: "Filter" }, ...[["", "All accounts"], ["active", "Active"], ["suspended", "Suspended"], ["published", "Published portfolios"], ["admins", "Super Admins"]]
    .map(([v, t]) => h("option", { value: v, textContent: t, selected: v === filters.status })));
  status.onchange = () => { filters.status = status.value; filters.page = 1; show(); };
  const pages = Math.max(1, Math.ceil(data.total / data.perPage));
  const pager = h("div", { className: "pager" },
    h("button", { textContent: "Previous", disabled: filters.page <= 1, onclick: () => { filters.page--; show(); } }),
    `Page ${filters.page} of ${pages} (${data.total} accounts)`,
    h("button", { textContent: "Next", disabled: filters.page >= pages, onclick: () => { filters.page++; show(); } }));
  return h("div", {}, h("div", { className: "toolbar" }, search, status), table(data.users), pager);
}

async function show(focus) {
  $("#title").textContent = SECTIONS[view];
  $("#nav").replaceChildren(...Object.entries(SECTIONS).map(([id, label]) => h("button", { ariaCurrent: id === view ? "page" : null, textContent: label, onclick: () => { view = id; show(); } })));
  try {
    $("#view").replaceChildren(await (view === "overview" ? overview() : users()));
    if (focus) { const input = $("#view input"); input.focus(); input.setSelectionRange(input.value.length, input.value.length); }
  } catch { $("#view").replaceChildren(h("p", { textContent: "Could not load data. Refresh the page." })); }
}
show();
