import { api, entryTypeNames, formatEntryDate } from "../shared/entry-api.js";

const list = document.getElementById("entry-list");
const listStatus = document.getElementById("entry-list-status");
const detailStatus = document.getElementById("entry-detail-status");
const record = document.getElementById("entry-record");
const filters = document.querySelectorAll("[data-filter]");
const changeTypeButton = document.getElementById("change-entry-type");
const extractButton = document.getElementById("extract-entry");
const workspace = document.querySelector(".entries-workspace");
const divider = document.getElementById("entries-divider");
const params = new URLSearchParams(window.location.search);
const searchQuery = params.get("q")?.trim() || "";

const minListWidth = Number(divider.getAttribute("aria-valuemin"));
const maxListWidth = Number(divider.getAttribute("aria-valuemax"));
let listWidth = Number(divider.getAttribute("aria-valuenow"));

function setListWidth(percent) {
  listWidth = Math.min(maxListWidth, Math.max(minListWidth, Math.round(percent)));
  workspace.style.setProperty("--entries-list-width", `${listWidth}%`);
  divider.setAttribute("aria-valuenow", String(listWidth));
}

divider.addEventListener("pointerdown", event => {
  if (!event.isPrimary || event.button !== 0) return;
  event.preventDefault();
  divider.focus();
  divider.setPointerCapture(event.pointerId);
});

divider.addEventListener("pointermove", event => {
  if (!divider.hasPointerCapture(event.pointerId)) return;
  const bounds = workspace.getBoundingClientRect();
  const offset = event.clientX - bounds.left - divider.offsetWidth / 2;
  setListWidth(offset / bounds.width * 100);
});

divider.addEventListener("keydown", event => {
  const widths = {
    ArrowLeft: listWidth - 2,
    ArrowRight: listWidth + 2,
    Home: minListWidth,
    End: maxListWidth
  };
  if (!Object.hasOwn(widths, event.key)) return;
  event.preventDefault();
  setListWidth(widths[event.key]);
});

if (searchQuery) {
  document.querySelector(".search input").value = searchQuery;
  document.getElementById("entry-search-summary").hidden = false;
  document.getElementById("entry-search-query").textContent = `Results for “${searchQuery}”`;
}

let entries = [];
const similarityByEntry = new Map();
let filter = "";
let selectedId = null;
let selected = null;
let selectionVersion = 0;
let saving = false;

function entryPath(id) {
  return `/api/entries/${encodeURIComponent(id)}`;
}

function addText(parent, tag, value, className) {
  const part = document.createElement(tag);
  part.textContent = value;
  if (className) part.className = className;
  parent.append(part);
  return part;
}

function filteredEntries() {
  return filter ? entries.filter(entry => entry.entry_type === filter) : entries;
}

function renderList() {
  for (const button of filters) {
    const type = button.dataset.filter;
    const count = type ? entries.filter(entry => entry.entry_type === type).length : entries.length;
    button.textContent = `${entryTypeNames[type] || "All"} (${count})`;
    button.setAttribute("aria-pressed", String(type === filter));
  }

  const visible = filteredEntries();
  list.replaceChildren();
  if (searchQuery) {
    listStatus.textContent = visible.length
      ? `${visible.length} ${visible.length === 1 ? "result" : "results"}`
      : "No matching entries. 0 results.";
  } else {
    listStatus.textContent = visible.length ? "" : "No entries to show.";
  }

  for (const entry of visible) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "entry-list-card";
    card.dataset.entryId = entry.id;
    if (entry.id === selectedId) card.setAttribute("aria-current", "true");

    const mark = addText(card, "span", "", "entry-list-icon");
    mark.setAttribute("aria-hidden", "true");
    if (entry.entry_type === "recurring") {
      mark.textContent = "↻";
    } else {
      const icon = document.createElement("img");
      icon.src = "../icons/file-text.svg";
      icon.alt = "";
      mark.append(icon);
    }

    const copy = addText(card, "span", "", "entry-list-copy");
    addText(copy, "strong", entry.title);
    addText(copy, "span", entry.content.trim() || "No content", "entry-list-preview");
    const similarity = searchQuery ? similarityByEntry.get(entry.id) : undefined;
    const updated = `Updated ${formatEntryDate(entry.updated_at)}`;
    const score = Number.isFinite(similarity) ? ` · Similarity ${similarity.toFixed(3)}` : "";
    addText(copy, "span", updated + score, "entry-meta");
    addText(card, "span", entryTypeNames[entry.entry_type], "entry-type-tag");
    list.append(card);
  }
}

function renderDetail(entry) {
  record.hidden = false;
  document.getElementById("record-type").textContent = `${entryTypeNames[entry.entry_type]} entry`;
  document.getElementById("record-title").textContent = entry.title;
  const dates = [
    `Created ${formatEntryDate(entry.created_at)}`,
    `Updated ${formatEntryDate(entry.updated_at)}`
  ];
  if (entry.entry_date) dates.push(`Entry date ${formatEntryDate(entry.entry_date)}`);
  document.getElementById("record-dates").textContent = dates.join(" · ");
  document.getElementById("record-content").textContent = entry.content || "No content";
  changeTypeButton.textContent = entry.entry_type === "one_time" ? "Change to recurring" : "Change to one-time";
}

async function selectEntry(id) {
  const version = ++selectionVersion;
  selectedId = id;
  selected = null;
  record.hidden = true;
  renderList();
  const url = new URL(window.location.href);
  if (id) url.searchParams.set("id", id);
  else url.searchParams.delete("id");
  window.history.replaceState(null, "", url);
  detailStatus.textContent = id ? "Loading entry…" : searchQuery ? "" : "Select or create an entry.";
  if (!id) return;

  try {
    const entry = await api(entryPath(id));
    if (version !== selectionVersion) return;
    selected = entry;
    detailStatus.textContent = "";
    renderDetail(entry);
  } catch (error) {
    if (version === selectionVersion) detailStatus.textContent = `Could not load entry. ${error.message}`;
  }
}

function showUpdatedEntry(entry) {
  entries = entries.map(item => item.id === entry.id ? entry : item);
  if (!searchQuery) entries.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  if (filter && entry.entry_type !== filter) filter = "";
  selected = entry;
  renderList();
  renderDetail(entry);
}

async function mutate(operation, { deleting = false } = {}) {
  if (saving) return;
  saving = true;
  workspace.inert = true;
  detailStatus.textContent = "Saving…";
  try {
    const entry = await operation();
    if (deleting) {
      entries = entries.filter(item => item.id !== selectedId);
      await selectEntry(filteredEntries()[0]?.id || null);
    } else {
      showUpdatedEntry(entry);
      detailStatus.textContent = "";
    }
  } catch (error) {
    detailStatus.textContent = `Could not save changes. ${error.message}`;
  } finally {
    saving = false;
    workspace.inert = false;
  }
}


document.addEventListener("click", event => {
  for (const menu of workspace.querySelectorAll(".entries-menu[open]")) {
    if (!menu.contains(event.target)) menu.open = false;
  }
});

workspace.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  const menu = event.target.closest(".entries-menu[open]");
  if (menu) {
    menu.open = false;
    menu.querySelector("summary").focus();
  }
});

document.getElementById("edit-entry").addEventListener("click", () => {
  const editorParams = new URLSearchParams({ id: selected.id });
  if (searchQuery) editorParams.set("q", searchQuery);
  window.location.assign(`new-entry.html?${editorParams}`);
});

extractButton.addEventListener("click", async () => {
  if (!selected || saving || extractButton.disabled) return;
  const entry = selected;
  const text = entry.content.trim();
  if (!text) {
    detailStatus.textContent = "Add some content to this entry before extracting liked items.";
    return;
  }

  extractButton.disabled = true;
  extractButton.textContent = "Sharing…";
  detailStatus.textContent = "Extracting liked items…";
  try {
    await api("/api/entries/extract", {
      method: "POST",
      body: JSON.stringify({ entry_id: entry.id, entry_date: entry.entry_date, text })
    });
    detailStatus.textContent = "";
    window.location.assign("items.html");
  } catch (error) {
    detailStatus.textContent = `Could not extract liked items. ${error.message}`;
  } finally {
    extractButton.disabled = false;
    extractButton.textContent = "Share with IntelliDiary";
  }
});

changeTypeButton.addEventListener("click", () => {
  changeTypeButton.closest("details").open = false;
  const entry_type = selected.entry_type === "one_time" ? "recurring" : "one_time";
  mutate(() => api(entryPath(selected.id), { method: "PATCH", body: JSON.stringify({ entry_type }) }));
});

document.getElementById("delete-entry").addEventListener("click", event => {
  event.currentTarget.closest("details").open = false;
  if (!window.confirm("Delete this entry and all its contributions?")) return;
  mutate(() => api(entryPath(selected.id), { method: "DELETE" }), { deleting: true });
});

list.addEventListener("click", async event => {
  const card = event.target.closest("[data-entry-id]");
  if (!card) return;
  await selectEntry(card.dataset.entryId);
  if (selected?.id === card.dataset.entryId && window.matchMedia("(max-width: 1050px)").matches) {
    record.scrollIntoView({ block: "start" });
  }
});

for (const button of filters) {
  button.addEventListener("click", () => {
    filter = button.dataset.filter;
    const visible = filteredEntries();
    if (visible.some(entry => entry.id === selectedId)) renderList();
    else selectEntry(visible[0]?.id || null);
  });
}

async function loadEntries() {
  for (const button of filters) button.disabled = true;
  if (searchQuery) listStatus.textContent = "Searching entries…";
  try {
    if (searchQuery) {
      const query = new URLSearchParams({ q: searchQuery, top_k: "5" });
      const matches = await api(`/api/entries/search?${query}`);
      similarityByEntry.clear();
      for (const { entry, similarity } of matches) similarityByEntry.set(entry.id, similarity);
      entries = matches.map(match => match.entry);
    } else {
      entries = await api("/api/entries");
    }
    const id = params.get("id");
    const requestedEntry = id && (!searchQuery || entries.some(entry => entry.id === id)) ? id : null;
    await selectEntry(requestedEntry || entries[0]?.id || null);
  } catch (error) {
    listStatus.textContent = searchQuery
      ? `Could not search entries. ${error.message}`
      : `Could not load entries. ${error.message}`;
  } finally {
    for (const button of filters) button.disabled = !entries.length;
  }
}

loadEntries();
