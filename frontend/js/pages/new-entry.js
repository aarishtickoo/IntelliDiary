import { initVoiceInput } from "../shared/voice.js";
import { api, entryTypeNames } from "../shared/entry-api.js";

const writing = document.getElementById("entry-text");
const wordCount = document.getElementById("entry-word-count");
const extractButton = document.getElementById("save-and-extract");
const persistButton = document.getElementById("save-entry");
const persistStatus = document.getElementById("save-entry-status");
const titleInput = document.querySelector(".entry-title");
const entryDate = new Date().toISOString().slice(0, 10);
const params = new URLSearchParams(window.location.search);
const requestedType = params.get("entry_type");
const editId = params.get("id");
const searchQuery = editId ? params.get("q") : null;
const editPath = editId ? `/api/entries/${encodeURIComponent(editId)}` : null;
const editType = document.getElementById("edit-entry-type");
const editDate = document.getElementById("edit-entry-date");
const dateControl = editDate.closest("label");
const areaPicker = document.querySelector(".entry-area");
const entryOptions = document.getElementById("entry-edit-options");
const entryType = requestedType === "recurring" ? "recurring" : "one_time";
let originalEntry;

if (!editPath) {
  editType.value = entryType;
  editDate.value = entryDate;
  entryOptions.hidden = false;
  const updateSaveLabel = () => {
    if (originalEntry) return;
    persistButton.textContent = editType.value === "one_time" && !requestedType
      ? "Save entry"
      : `Save ${entryTypeNames[editType.value].toLowerCase()} entry`;
  };
  editType.addEventListener("change", updateSaveLabel);
  updateSaveLabel();
}

function updateWordCount() {
  const count = (writing.value.match(/\S+/g) || []).length;
  wordCount.textContent = `${count} ${count === 1 ? "word" : "words"}`;
}

function entryDetailsUrl(entryId) {
  const destination = new URLSearchParams({ id: entryId });
  if (searchQuery) destination.set("q", searchQuery);
  return `entries.html?${destination}`;
}

async function loadEntryForEditing() {
  const microphone = document.getElementById("record-voice");
  const cancel = document.getElementById("cancel-entry-edit");
  document.title = "Edit Entry · IntelliDiary";
  document.querySelector(".entry-canvas").setAttribute("aria-label", "Edit journal entry");
  document.querySelector(".sidebar-new-entry summary").removeAttribute("aria-current");
  document.querySelector('.sidebar-nav a[href="entries.html"]').setAttribute("aria-current", "page");
  persistButton.textContent = "Save changes";
  cancel.href = entryDetailsUrl(editId);
  cancel.hidden = false;
  persistButton.disabled = extractButton.disabled = microphone.disabled = true;
  titleInput.readOnly = writing.readOnly = true;
  persistStatus.textContent = "Loading entry…";

  try {
    originalEntry = await api(editPath);
    titleInput.value = originalEntry.title;
    writing.value = originalEntry.content;
    editType.value = originalEntry.entry_type;
    editDate.value = originalEntry.entry_date || "";
    entryOptions.hidden = false;
    persistButton.disabled = extractButton.disabled = microphone.disabled = false;
    titleInput.readOnly = writing.readOnly = false;
    persistStatus.textContent = "";
    updateWordCount();
  } catch (error) {
    persistStatus.classList.add("entry-error");
    persistStatus.textContent = `Could not load entry. ${error.message}`;
  }
}

async function saveEntry({ extract = false } = {}) {
  if (persistButton.disabled || extractButton.disabled) return;
  const title = titleInput.value.trim();
  const content = writing.value;
  persistStatus.classList.remove("entry-error");

  if (!title) {
    persistStatus.textContent = "Enter a title to save this entry.";
    titleInput.focus();
    return;
  }
  if (extract && !content.trim()) {
    persistStatus.textContent = "Write something before saving and extracting.";
    writing.focus();
    return;
  }

  persistButton.disabled = extractButton.disabled = true;
  persistStatus.textContent = "Saving entry…";
  let savedEntry;

  try {
    const values = { title, content, entry_type: editType.value, entry_date: editDate.value || null };
    if (originalEntry && titleInput.value === originalEntry.title) values.title = originalEntry.title;
    const payload = originalEntry
      ? Object.fromEntries(Object.entries(values).filter(([field, value]) => value !== originalEntry[field]))
      : values;
    const path = originalEntry ? `/api/entries/${encodeURIComponent(originalEntry.id)}` : "/api/entries";
    savedEntry = await api(path, {
      method: originalEntry ? "PATCH" : "POST",
      body: JSON.stringify(payload)
    });
    originalEntry = savedEntry;

    if (extract) {
      persistStatus.textContent = "Entry saved. Extracting liked items…";
      await api("/api/entries/extract", {
        method: "POST",
        body: JSON.stringify({
          entry_id: savedEntry.id,
          entry_date: savedEntry.entry_date,
          text: savedEntry.content.trim()
        })
      });
    }

    window.location.replace(entryDetailsUrl(savedEntry.id));
  } catch (error) {
    persistStatus.classList.add("entry-error");
    if (savedEntry) {
      persistStatus.textContent = `Entry saved, but extraction failed. ${error.message}`;
      const url = new URL(window.location.href);
      url.searchParams.set("id", savedEntry.id);
      window.history.replaceState(null, "", url);
      const back = document.getElementById("cancel-entry-edit");
      back.href = entryDetailsUrl(savedEntry.id);
      back.textContent = "View entry";
      back.hidden = false;
      persistButton.textContent = "Save changes";
    } else {
      persistStatus.textContent = `Could not save entry. ${error.message}`;
    }
    persistButton.disabled = extractButton.disabled = false;
  }
}

writing.addEventListener("input", updateWordCount);
document.addEventListener("click", event => {
  if (areaPicker.open && !areaPicker.contains(event.target)) areaPicker.open = false;
  if (document.activeElement === editDate && !dateControl.contains(event.target)) editDate.blur();
});
window.addEventListener("pageshow", updateWordCount);
extractButton.addEventListener("click", () => saveEntry({ extract: true }));
persistButton.addEventListener("click", () => saveEntry());
updateWordCount();
initVoiceInput({ writing, api });
if (editPath) loadEntryForEditing();
