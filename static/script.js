const $ = (s) => document.querySelector(s);
const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
let sections = [];
let active = null;
let username = "";

async function api(url, method = "GET", data) {
  const res = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json", "X-Username": username },
    body: data && JSON.stringify(data),
  });
  const json = await res.json();
  if (!res.ok) {
    alert(json.error);
    throw new Error(json.error);
  }
  return json;
}

function el(tag, text, cls) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

async function loadSections() {
  sections = await api("/api/sections");
  if (!sections.length) {
    sections = [await api("/api/sections", "POST", { name: "Section 1" })];
  }
  if (!sections.some((s) => s.id === active)) active = sections[0].id;
  renderTabs();
  await loadExpenses();
}

function renderTabs() {
  const tabs = sections.map((s) => {
    const tab = el("div", "", "tab" + (s.id === active ? " active" : ""));
    const close = el("button", "×");
    close.title = "Delete section";
    close.onclick = async (e) => {
      e.stopPropagation();
      if (!confirm(`Delete "${s.name}" and all its expenses?`)) return;
      await api(`/api/sections/${s.id}`, "DELETE");
      await loadSections();
    };
    tab.append(el("span", s.name), close);
    // Re-rendering on a click of the active tab would break double-click
    tab.onclick = () => {
      if (s.id === active) return;
      active = s.id;
      renderTabs();
      loadExpenses();
    };
    tab.ondblclick = async () => {
      const name = prompt("Rename section", s.name)?.trim();
      if (!name) return;
      await api(`/api/sections/${s.id}`, "PUT", { name });
      await loadSections();
    };
    return tab;
  });

  const add = el("button", "+", "add");
  add.title = "New section";
  add.onclick = async () => {
    const name = prompt("Section name", `Section ${sections.length + 1}`)?.trim();
    if (!name) return;
    active = (await api("/api/sections", "POST", { name })).id;
    await loadSections();
  };
  $("#tabs").replaceChildren(...tabs, add);
}

async function loadExpenses() {
  const id = active;
  const expenses = await api(`/api/sections/${id}/expenses`);
  if (id !== active) return; // user already switched tabs

  $("#rows").replaceChildren(...expenses.map((x) => {
    const tr = document.createElement("tr");
    const del = el("button", "×");
    del.title = "Delete expense";
    del.onclick = async () => {
      await api(`/api/expenses/${x.id}`, "DELETE");
      await loadExpenses();
    };
    const action = el("td", "", "num");
    action.append(del);
    tr.append(el("td", x.name), el("td", x.date.split("-").reverse().join("-")),
              el("td", money.format(x.cost), "num"), action);
    return tr;
  }));

  const paise = expenses.reduce((sum, x) => sum + Math.round(x.cost * 100), 0);
  $("#total").textContent = money.format(paise / 100);
}

function today() {
  const d = new Date();
  return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

$("#form").onsubmit = async (e) => {
  e.preventDefault();
  const form = e.target;
  await api(`/api/sections/${active}/expenses`, "POST", Object.fromEntries(new FormData(form)));
  form.reset();
  form.date.value = today();
  form.elements.name.focus();
  await loadExpenses();
};

async function enterUsername(name) {
  username = name.trim();
  if (!username) return;
  localStorage.setItem("expense-tracker-username", username);
  $("#current-user").textContent = username;
  $("#welcome").hidden = true;
  $("#tracker").hidden = false;
  await loadSections();
}

$("#username-form").onsubmit = async (e) => {
  e.preventDefault();
  await enterUsername($("#username").value);
};

$("#switch-user").onclick = () => {
  $("#tracker").hidden = true;
  $("#welcome").hidden = false;
  $("#username").value = "";
  $("#username").focus();
};

$("#form").date.value = today();
const savedUsername = localStorage.getItem("expense-tracker-username");
if (savedUsername) {
  enterUsername(savedUsername);
} else {
  $("#username").focus();
}
