import { api } from "./entry-api.js";

const collapseButton = document.querySelector(".sidebar-collapse");
const layout = collapseButton.closest(".app-layout");
const label = collapseButton.querySelector("span");
const storageKey = "intellidiary-sidebar-collapsed";

for (const item of layout.querySelectorAll(".sidebar-nav a, .sidebar-new-entry summary, .sidebar-footer a")) {
  item.title = item.textContent.trim();
}

function setCollapsed(collapsed) {
  layout.classList.toggle("sidebar-collapsed", collapsed);
  label.textContent = collapsed ? "Expand" : "Collapse";
  collapseButton.title = collapsed ? "Expand sidebar" : "Collapse sidebar";
  collapseButton.setAttribute("aria-expanded", String(!collapsed));
}

setCollapsed(sessionStorage.getItem(storageKey) === "true");

collapseButton.addEventListener("click", () => {
  const collapsed = !layout.classList.contains("sidebar-collapsed");
  setCollapsed(collapsed);
  sessionStorage.setItem(storageKey, String(collapsed));
});

collapseButton.disabled = false;

const feedbackButton = document.createElement("button");
feedbackButton.type = "button";
feedbackButton.className = "sidebar-feedback";
feedbackButton.title = "Send Feedback";
feedbackButton.setAttribute("aria-label", "Send Feedback");
feedbackButton.setAttribute("aria-haspopup", "dialog");
feedbackButton.innerHTML = `
  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-5 4v-4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z"/></svg>
  <span>Send Feedback</span>
`;
layout.querySelector(".sidebar-footer").append(feedbackButton);

const feedbackDialog = document.createElement("dialog");
feedbackDialog.className = "feedback-dialog";
feedbackDialog.setAttribute("aria-labelledby", "feedback-heading");
feedbackDialog.innerHTML = `
  <h2 id="feedback-heading">Send Feedback</h2>
  <form class="feedback-form">
    <label for="feedback-content">Your feedback</label>
    <textarea id="feedback-content" rows="5" placeholder="What is on your mind?" required autofocus></textarea>
    <p class="feedback-error" role="alert"></p>
    <div class="feedback-actions">
      <button type="button">Cancel</button>
      <button type="submit">Send Feedback</button>
    </div>
  </form>
`;

const feedbackNotice = document.createElement("div");
feedbackNotice.className = "feedback-notice";
feedbackNotice.setAttribute("role", "status");
document.body.append(feedbackDialog, feedbackNotice);

const feedbackForm = feedbackDialog.querySelector("form");
const feedbackInput = feedbackDialog.querySelector("textarea");
const feedbackError = feedbackDialog.querySelector(".feedback-error");
const feedbackCancel = feedbackDialog.querySelector('button[type="button"]');
const feedbackSend = feedbackDialog.querySelector('button[type="submit"]');
let noticeTimeout;

feedbackButton.addEventListener("click", () => feedbackDialog.showModal());
feedbackCancel.addEventListener("click", () => feedbackDialog.close());
feedbackDialog.addEventListener("cancel", event => {
  if (feedbackSend.disabled) event.preventDefault();
});
feedbackDialog.addEventListener("close", () => {
  feedbackForm.reset();
  feedbackError.textContent = "";
});

feedbackForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (feedbackSend.disabled) return;

  const content = feedbackInput.value.trim();
  if (!content) {
    feedbackError.textContent = "Please enter your feedback.";
    return;
  }

  feedbackError.textContent = "";
  feedbackSend.disabled = feedbackCancel.disabled = feedbackInput.disabled = true;
  feedbackSend.textContent = "Sending…";
  try {
    await api("/api/feedback", {
      method: "POST",
      body: JSON.stringify({ content })
    });
    feedbackDialog.close();
    feedbackNotice.textContent = "Thank you for your feedback!";
    clearTimeout(noticeTimeout);
    noticeTimeout = setTimeout(() => { feedbackNotice.textContent = ""; }, 4000);
  } catch (error) {
    feedbackError.textContent = error.message;
  } finally {
    feedbackSend.disabled = feedbackCancel.disabled = feedbackInput.disabled = false;
    feedbackSend.textContent = "Send Feedback";
  }
});
