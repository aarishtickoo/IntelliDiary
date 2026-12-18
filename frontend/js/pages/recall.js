import { api } from "../shared/entry-api.js";

const conversation = document.getElementById("recall-conversation");
const historyList = document.getElementById("recall-history-list");
const historyStatus = document.getElementById("recall-history-status");
const newChatButton = document.getElementById("recall-new-chat");
const form = document.getElementById("recall-form");
const questionInput = document.getElementById("recall-question");
const sendButton = document.getElementById("recall-send");
const suggestions = document.querySelectorAll("[data-recall-suggestion]");
const timeFormat = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
const selectionKey = `recall-conversation:${localStorage.getItem("id_email") || ""}`;

let awaitingResponse = false;
let loadingMessages = false;
let selectedConversationId = null;
let selectionRequest = 0;
let historyRequest = 0;

function scrollToLatest() {
  conversation.scrollTop = conversation.scrollHeight;
}

function appendMessage(sender, text, createdAt) {
  const message = document.createElement("div");
  message.className = `recall-message recall-message-${sender}`;
  message.setAttribute("role", "group");
  message.setAttribute("aria-label", sender === "user" ? "You" : "Your diary");

  const avatar = document.createElement("span");
  avatar.className = "recall-message-avatar";
  avatar.setAttribute("aria-hidden", "true");

  if (sender === "user") {
    const email = localStorage.getItem("id_email") || "";
    avatar.textContent = email.charAt(0).toUpperCase() || "U";
  } else {
    const icon = document.createElement("img");
    icon.dataset.lightSrc = "../icons/intellidiary-favicon-green.svg";
    icon.dataset.darkSrc = "../icons/intellidiary-favicon.svg";
    icon.src = document.documentElement.dataset.theme === "dark" ? icon.dataset.darkSrc : icon.dataset.lightSrc;
    icon.alt = "";
    avatar.append(icon);
  }

  const bubble = document.createElement("div");
  bubble.className = "recall-bubble";
  const body = document.createElement("p");
  body.textContent = text;
  const time = document.createElement("time");
  updateTime(time, createdAt);
  bubble.append(body, time);
  message.append(avatar, bubble);
  conversation.append(message);
  scrollToLatest();
  return { body, time };
}

function updateTime(time, createdAt) {
  const date = createdAt ? new Date(createdAt) : new Date();
  time.dateTime = date.toISOString();
  time.textContent = timeFormat.format(date);
}

function renderAnswer(body, answer) {
  const parts = answer.split(/\*\*([^*\r\n]+)\*\*/);
  body.replaceChildren(...parts.map((text, index) => {
    if (index % 2 === 0) return text;
    const bold = document.createElement("strong");
    bold.textContent = text;
    return bold;
  }));
}

function closeConversationMenu(restoreFocus = false) {
  const button = historyList.querySelector('.recall-history-menu-button[aria-expanded="true"]');
  if (!button) return;
  button.setAttribute("aria-expanded", "false");
  document.getElementById(button.getAttribute("aria-controls")).hidePopover();
  if (restoreFocus) button.focus();
}

function renderConversationRow(item) {
  const row = document.createElement("li");
  row.className = "recall-history-row";
  const container = document.createElement("div");
  container.className = "recall-history-item";
  const title = document.createElement("button");
  title.type = "button";
  title.className = "recall-history-title";
  title.textContent = item.title;
  title.dataset.conversationId = item.id;
  title.setAttribute("aria-pressed", String(item.id === selectedConversationId));
  title.addEventListener("click", () => selectConversation(item.id));

  const more = document.createElement("button");
  more.type = "button";
  more.className = "recall-history-menu-button";
  more.textContent = "⋯";
  more.setAttribute("aria-label", `Options for ${item.title}`);
  more.setAttribute("aria-expanded", "false");

  const menu = document.createElement("div");
  menu.className = "recall-history-menu";
  menu.id = `conversation-menu-${item.id}`;
  menu.setAttribute("popover", "manual");
  more.setAttribute("aria-controls", menu.id);
  more.addEventListener("click", () => {
    const open = !menu.matches(":popover-open");
    closeConversationMenu();
    if (!open) return;

    const bounds = more.getBoundingClientRect();
    menu.showPopover();
    more.setAttribute("aria-expanded", "true");
    const halfWidth = menu.offsetWidth / 2;
    const center = Math.min(Math.max(bounds.left + bounds.width / 2, halfWidth + 8), window.innerWidth - halfWidth - 8);
    const top = bounds.bottom + 6 + menu.offsetHeight <= window.innerHeight
      ? bounds.bottom + 6
      : Math.max(8, bounds.top - menu.offsetHeight - 6);
    menu.style.left = `${center}px`;
    menu.style.top = `${top}px`;
  });

  const rename = document.createElement("button");
  rename.type = "button";
  rename.textContent = "Rename";
  rename.addEventListener("click", () => {
    closeConversationMenu();
    const editor = document.createElement("form");
    editor.className = "recall-rename-form";
    const input = document.createElement("input");
    input.value = item.title;
    input.required = true;
    input.pattern = ".*\\S.*";
    input.setAttribute("aria-label", "Conversation title");
    const save = document.createElement("button");
    save.type = "submit";
    save.textContent = "Save";
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.textContent = "Cancel";

    const closeEditor = () => {
      title.setAttribute("aria-pressed", String(item.id === selectedConversationId));
      row.replaceChildren(container, menu);
      more.focus();
    };
    cancel.addEventListener("click", closeEditor);
    editor.addEventListener("keydown", event => {
      if (event.key === "Escape" && !save.disabled) closeEditor();
    });
    editor.addEventListener("submit", async event => {
      event.preventDefault();
      if (save.disabled) return;
      save.disabled = cancel.disabled = input.disabled = true;
      try {
        const updated = await api(`/api/conversations/${encodeURIComponent(item.id)}`, {
          method: "PATCH",
          body: JSON.stringify({ title: input.value.trim() })
        });
        item.title = updated.title;
        title.textContent = item.title;
        more.setAttribute("aria-label", `Options for ${item.title}`);
        closeEditor();
        await loadConversations();
      } catch (error) {
        historyStatus.textContent = `Could not rename conversation. ${error.message}`;
      } finally {
        save.disabled = cancel.disabled = input.disabled = false;
      }
    });
    editor.append(input, save, cancel);
    row.replaceChildren(editor);
    input.focus();
    input.select();
  });

  const remove = document.createElement("button");
  remove.type = "button";
  remove.textContent = "Delete";
  remove.className = "recall-delete-conversation";
  remove.addEventListener("click", async () => {
    closeConversationMenu();
    if (!window.confirm(`Delete "${item.title}" and all its messages?`)) return;
    more.disabled = true;
    try {
      await api(`/api/conversations/${encodeURIComponent(item.id)}`, { method: "DELETE" });
      row.remove();
      if (selectedConversationId === item.id) await selectConversation(null);
      await loadConversations();
    } catch (error) {
      historyStatus.textContent = `Could not delete conversation. ${error.message}`;
    } finally {
      more.disabled = false;
    }
  });

  menu.append(rename, remove);
  container.append(title, more);
  row.append(container, menu);
  return row;
}

async function loadConversations(restoreSelection = false) {
  const request = ++historyRequest;
  try {
    const conversations = await api("/api/conversations");
    if (request !== historyRequest) return;
    historyStatus.textContent = conversations.length ? "" : "No conversations yet.";
    historyList.replaceChildren();
    for (const item of conversations) historyList.append(renderConversationRow(item));

    if (restoreSelection && selectionRequest === 0 && !awaitingResponse) {
      const savedId = sessionStorage.getItem(selectionKey);
      if (conversations.some(item => item.id === savedId)) {
        await selectConversation(savedId);
      } else {
        sessionStorage.removeItem(selectionKey);
      }
    }
  } catch (error) {
    if (request === historyRequest) historyStatus.textContent = `Could not load conversations. ${error.message}`;
  }
}

async function selectConversation(conversationId) {
  const request = ++selectionRequest;
  selectedConversationId = conversationId;
  if (conversationId === null) sessionStorage.removeItem(selectionKey);
  else sessionStorage.setItem(selectionKey, conversationId);
  for (const button of historyList.querySelectorAll("[data-conversation-id]")) {
    button.setAttribute("aria-pressed", String(button.dataset.conversationId === conversationId));
  }
  conversation.replaceChildren();
  questionInput.value = "";
  loadingMessages = conversationId !== null;
  setAwaitingResponse(awaitingResponse);
  if (conversationId === null) {
    questionInput.focus();
    return;
  }

  const status = document.createElement("p");
  status.className = "recall-history-status";
  status.textContent = "Loading messages…";
  conversation.append(status);
  try {
    const messages = await api(`/api/conversations/${encodeURIComponent(conversationId)}/messages`);
    if (request !== selectionRequest) return;
    status.remove();
    for (const message of messages) {
      const sender = message.role === "user" ? "user" : "diary";
      const rendered = appendMessage(sender, message.content, message.created_at);
      if (sender === "diary") renderAnswer(rendered.body, message.content);
    }
    scrollToLatest();
  } catch (error) {
    if (request === selectionRequest) status.textContent = `Could not load messages. ${error.message}`;
  } finally {
    if (request === selectionRequest) {
      loadingMessages = false;
      setAwaitingResponse(awaitingResponse);
    }
  }
}

function setAwaitingResponse(pending) {
  awaitingResponse = pending;
  sendButton.disabled = pending || loadingMessages;
  for (const suggestion of suggestions) suggestion.disabled = pending || loadingMessages;
}

async function submitQuestion(value) {
  const question = value.trim();
  if (!question || awaitingResponse || loadingMessages) return;

  const token = localStorage.getItem("id_token");
  if (!token) {
    window.location.replace("/frontend/html/authentication.html");
    return;
  }

  const request = selectionRequest;
  const conversationId = selectedConversationId;
  questionInput.value = "";
  questionInput.focus();
  setAwaitingResponse(true);
  appendMessage("user", question);
  const reply = appendMessage("diary", "Looking through your notes…");
  reply.body.setAttribute("aria-live", "polite");

  try {
    const response = await fetch("/api/conversations/messages", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ question, conversation_id: conversationId })
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = typeof data?.detail === "string" ? data.detail : "Please try again.";
      throw new Error(response.status === 401 ? "Please sign in again." : detail);
    }
    if (typeof data?.conversation_id !== "string" || !data.conversation_id ||
        typeof data?.answer !== "string" || !data.answer.trim()) {
      throw new Error("The server did not return an answer. Please try again.");
    }
    if (request === selectionRequest) {
      selectedConversationId = data.conversation_id;
      sessionStorage.setItem(selectionKey, selectedConversationId);
      renderAnswer(reply.body, data.answer);
      scrollToLatest();
    } else if (selectedConversationId === data.conversation_id) {
      await selectConversation(selectedConversationId);
    }
    await loadConversations();
  } catch (error) {
    reply.body.classList.add("recall-error");
    reply.body.textContent = `Could not get an answer. ${error.message}`;
  } finally {
    updateTime(reply.time);
    setAwaitingResponse(false);
    if (request === selectionRequest) scrollToLatest();
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  submitQuestion(questionInput.value);
});

for (const suggestion of suggestions) {
  suggestion.addEventListener("click", () => submitQuestion(suggestion.textContent));
}

newChatButton.addEventListener("click", () => selectConversation(null));
historyList.addEventListener("scroll", () => closeConversationMenu());
window.addEventListener("resize", () => closeConversationMenu());
document.addEventListener("click", event => {
  if (!event.target.closest(".recall-history-menu-button, .recall-history-menu")) closeConversationMenu();
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape") closeConversationMenu(true);
});
loadConversations(true);
