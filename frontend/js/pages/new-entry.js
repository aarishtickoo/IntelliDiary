import { initVoiceInput } from "../shared/voice.js";

const writing = document.getElementById("entry-text");
const wordCount = document.getElementById("entry-word-count");
const saveButton = document.getElementById("save-and-extract");
const extractStatus = document.getElementById("extract-status");
const extractCards = document.getElementById("extract-cards");
const rawDetails = document.getElementById("raw-json-details");
const rawResponse = document.getElementById("extract-raw");
const entryDate = new Date().toISOString().slice(0, 10);

async function api(path, options) {
  const token = localStorage.getItem("id_token");
  if (!token) {
    window.location.replace("/static/html/authentication.html");
    throw new Error("Sign in to continue.");
  }

  const headers = { Authorization: `Bearer ${token}` };
  if (!(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const response = await fetch(path, { ...options, headers });
  const data = await response.json().catch(() => null);

  if (!response.ok) {
    throw new Error(data?.detail || (data ? JSON.stringify(data) : `Request failed (${response.status}).`));
  }
  return data;
}

function updateWordCount() {
  const count = (writing.value.match(/\S+/g) || []).length;
  wordCount.textContent = `${count} ${count === 1 ? "word" : "words"}`;
}

function addText(parent, tag, text, className) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.textContent = text;
  parent.append(element);
  return element;
}

function renderExtraction(data) {
  rawResponse.textContent = JSON.stringify(data, null, 2);
  rawDetails.hidden = false;

  const items = data.extracted?.items || [];
  if (!items.length) {
    addText(extractCards, "p", "No liked items stood out in this note.", "entry-result-meta");
    return;
  }

  for (const item of items) {
    const card = addText(extractCards, "article", "", "entry-result");
    addText(card, "h2", item.name);
    const badges = addText(card, "p", "", "entry-result-badges");
    addText(badges, "span", item.category);
    addText(badges, "span", data.persistence?.[item.canonical_name] || "saved");
    if (item.needs_review) addText(badges, "span", "Needs review", "entry-result-review");
    addText(card, "p", item.liked_summary);
    if (item.quote) addText(card, "blockquote", `“${item.quote}”`);

    const tags = (item.sub_tags || []).map(tag => `#${tag}`);
    const meta = item.visit_date ? [`Date: ${item.visit_date}`, ...tags] : tags;
    if (meta.length) addText(card, "p", meta.join(" · "), "entry-result-meta");
  }
}

async function extractEntry() {
  if (saveButton.disabled) return;

  const text = writing.value.trim();
  if (!text) {
    writing.focus();
    return;
  }

  saveButton.disabled = true;
  extractStatus.classList.remove("entry-error");
  extractStatus.textContent = "Reading note...";
  extractCards.replaceChildren();
  rawDetails.hidden = true;
  rawDetails.open = false;
  rawResponse.textContent = "";

  try {
    const data = await api("/api/entries/extract", {
      method: "POST",
      body: JSON.stringify({
        entry_id: `note-${Date.now()}`,
        entry_date: entryDate || null,
        text
      })
    });
    renderExtraction(data);
    extractStatus.textContent = "Saved";
  } catch (error) {
    extractStatus.classList.add("entry-error");
    extractStatus.textContent = error.message;
  } finally {
    saveButton.disabled = false;
  }
}

writing.addEventListener("input", updateWordCount);
window.addEventListener("pageshow", updateWordCount);
saveButton.addEventListener("click", extractEntry);
updateWordCount();
initVoiceInput({ writing, api });
