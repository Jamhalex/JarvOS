const qs = (sel) => document.querySelector(sel);
const qsAll = (sel) => Array.from(document.querySelectorAll(sel));

const tabs = qsAll(".nav button");
tabs.forEach((btn) => {
  btn.addEventListener("click", () => {
    tabs.forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    const tab = btn.getAttribute("data-tab");
    qsAll(".panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === tab);
    });
  });
});
tabs[0].classList.add("active");

async function api(path, options = {}) {
  const res = await fetch(path, options);
  return res.json();
}

async function refreshAudit() {
  const search = qs("#audit-search").value.toLowerCase();
  const data = await api("/audit");
  const list = data.entries || [];
  const filtered = search
    ? list.filter((entry) => JSON.stringify(entry).toLowerCase().includes(search))
    : list;
  qs("#audit-list").innerHTML = filtered
    .map((entry) => {
      const del = entry.deletable
        ? `<button data-del="${entry.entry_id}">Delete</button>`
        : "";
      return `<div class="card"><strong>${entry.what}</strong><pre>${JSON.stringify(
        entry,
        null,
        2
      )}</pre>${del}</div>`;
    })
    .join("");
  qsAll("#audit-list button[data-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Delete audit entry?")) return;
      await api(`/audit/${btn.dataset.del}`, { method: "DELETE" });
      refreshAudit();
    });
  });
}

async function refreshConsents() {
  const data = await api("/consents");
  const list = data.consents || [];
  qs("#consent-list").innerHTML = list
    .map(
      (c) =>
        `<div class="card"><strong>${c.consent_id}</strong><pre>${JSON.stringify(
          c,
          null,
          2
        )}</pre><button data-revoke="${c.consent_id}">Revoke</button></div>`
    )
    .join("");
  qsAll("#consent-list button[data-revoke]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Revoke consent?")) return;
      await api(`/consents/${btn.dataset.revoke}/revoke`, { method: "POST" });
      refreshConsents();
    });
  });
}

async function refreshItems() {
  const type = qs("#filter-type").value;
  const source = qs("#filter-source").value;
  const params = new URLSearchParams();
  if (type) params.set("type", type);
  if (source) params.set("source", source);
  const data = await api(`/data-core/items?${params.toString()}`);
  const items = data.items || [];
  qs("#items-list").innerHTML = items
    .map(
      (item) =>
        `<div class="card"><strong>${item.event_type}</strong><p>${item.record_id}</p><button data-item="${item.record_id}">View</button></div>`
    )
    .join("");
  qsAll("#items-list button[data-item]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const detail = await api(`/data-core/items/${btn.dataset.item}`);
      qs("#item-detail").textContent = JSON.stringify(detail.item, null, 2);
    });
  });
}

async function refreshDsar() {
  const data = await api("/dsar/cases");
  const cases = data.cases || [];
  qs("#dsar-list").innerHTML = cases
    .map(
      (c) =>
        `<div class="card"><strong>${c.controller}</strong><p>${c.case_id}</p><button data-case="${c.case_id}">View</button></div>`
    )
    .join("");
  qsAll("#dsar-list button[data-case]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const detail = await api(`/dsar/cases/${btn.dataset.case}`);
      qs("#dsar-detail").textContent = JSON.stringify(detail.case, null, 2);
    });
  });
}

qs("#submit-event").addEventListener("click", async () => {
  const raw = qs("#event-json").value.trim();
  if (!raw) return;
  let payload;
  try {
    payload = JSON.parse(raw);
  } catch (err) {
    qs("#submit-result").textContent = "Invalid JSON";
    return;
  }
  const result = await api("/agent/submit-event", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  qs("#submit-result").textContent = JSON.stringify(result, null, 2);
  refreshAudit();
  refreshItems();
});

qs("#refresh-items").addEventListener("click", refreshItems);
qs("#audit-search").addEventListener("input", refreshAudit);

refreshAudit();
refreshConsents();
refreshItems();
refreshDsar();
