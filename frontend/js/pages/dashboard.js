import { api, entryTypeNames, formatEntryDate } from "../shared/entry-api.js";

const list = document.getElementById("recent-entry-list");
const status = document.getElementById("recent-entry-status");
const greeting = document.getElementById("dashboard-greeting");

function updateGreeting() {
  const hour = new Date().getHours();
  const timeOfDay = hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening";
  const email = localStorage.getItem("id_email") || "";
  const name = email.split(/[@+]/, 1)[0]
    .split(/[._-]+/)
    .filter(Boolean)
    .map(part => part.charAt(0).toLocaleUpperCase() + part.slice(1))
    .join(" ");

  greeting.textContent = name ? `Good ${timeOfDay}, ${name}` : `Good ${timeOfDay}`;
}

async function loadRecentEntries() {
  try {
    const entries = await api("/api/entries");
    status.textContent = entries.length ? "" : "No entries yet.";
    list.replaceChildren();

    for (const entry of entries.slice(0, 5)) {
      const row = list.insertRow();
      const link = document.createElement("a");
      link.className = "entry-name";
      link.href = `entries.html?id=${encodeURIComponent(entry.id)}`;
      const icon = document.createElement("img");
      icon.src = "../icons/file-text.svg";
      icon.alt = "";
      link.append(icon, entry.title);
      row.insertCell().append(link);

      const tag = document.createElement("span");
      tag.className = "area-tag";
      tag.textContent = entryTypeNames[entry.entry_type];
      row.insertCell().append(tag);
      const words = (entry.content.match(/\S+/g) || []).length;
      row.insertCell().textContent = `${words} ${words === 1 ? "word" : "words"}`;
      row.insertCell().textContent = formatEntryDate(entry.updated_at, true);
    }
  } catch (error) {
    list.replaceChildren();
    status.textContent = `Could not load recent entries. ${error.message}`;
  }
}

window.addEventListener("pageshow", loadRecentEntries);
window.addEventListener("pageshow", updateGreeting);
