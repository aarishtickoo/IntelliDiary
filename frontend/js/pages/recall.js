const conversation = document.getElementById("recall-conversation");
const form = document.getElementById("recall-form");
const questionInput = document.getElementById("recall-question");
const sendButton = document.getElementById("recall-send");
const suggestions = document.querySelectorAll("[data-recall-suggestion]");
const timeFormat = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

let awaitingResponse = false;

function scrollToLatest() {
  conversation.scrollTop = conversation.scrollHeight;
}

function appendMessage(sender, text) {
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
    icon.src = "../icons/intellidiary-favicon.svg";
    icon.alt = "";
    avatar.append(icon);
  }

  const bubble = document.createElement("div");
  bubble.className = "recall-bubble";
  const body = document.createElement("p");
  body.textContent = text;
  const time = document.createElement("time");
  updateTime(time);
  bubble.append(body, time);
  message.append(avatar, bubble);
  conversation.append(message);
  scrollToLatest();
  return { body, time };
}

function updateTime(time) {
  const now = new Date();
  time.dateTime = now.toISOString();
  time.textContent = timeFormat.format(now);
}

function setAwaitingResponse(pending) {
  awaitingResponse = pending;
  sendButton.disabled = pending;
  for (const suggestion of suggestions) suggestion.disabled = pending;
}

async function submitQuestion(value) {
  const question = value.trim();
  if (!question || awaitingResponse) return;

  const token = localStorage.getItem("id_token");
  if (!token) {
    window.location.replace("/frontend/html/authentication.html");
    return;
  }

  questionInput.value = "";
  questionInput.focus();
  setAwaitingResponse(true);
  appendMessage("user", question);
  const reply = appendMessage("diary", "Looking through your notes…");
  reply.body.setAttribute("aria-live", "polite");

  try {
    const response = await fetch("/api/recall/rag", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ question })
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = typeof data?.detail === "string" ? data.detail : "Please try again.";
      throw new Error(response.status === 401 ? "Please sign in again." : detail);
    }
    if (typeof data?.answer !== "string" || !data.answer.trim()) {
      throw new Error("The server did not return an answer. Please try again.");
    }
    const parts = data.answer.split(/\*\*([^*\r\n]+)\*\*/);
    reply.body.replaceChildren(...parts.map((text, index) => {
      if (index % 2 === 0) return text;
      const bold = document.createElement("strong");
      bold.textContent = text;
      return bold;
    }));
  } catch (error) {
    reply.body.classList.add("recall-error");
    reply.body.textContent = `Could not get an answer. ${error.message}`;
  } finally {
    updateTime(reply.time);
    setAwaitingResponse(false);
    scrollToLatest();
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  submitQuestion(questionInput.value);
});

for (const suggestion of suggestions) {
  suggestion.addEventListener("click", () => submitQuestion(suggestion.textContent));
}
