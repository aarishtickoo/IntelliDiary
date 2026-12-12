const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");
let themePreference = localStorage.getItem("intellidiary-theme");
document.documentElement.dataset.theme = themePreference || (systemTheme.matches ? "dark" : "light");

document.addEventListener("DOMContentLoaded", () => {
  const themeSwitch = document.getElementById("theme-switch");

  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    themeSwitch.setAttribute("aria-checked", String(theme === "dark"));
  }

  applyTheme(document.documentElement.dataset.theme);

  themeSwitch.addEventListener("click", () => {
    themePreference = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(themePreference);
    localStorage.setItem("intellidiary-theme", themePreference);
  });

  systemTheme.addEventListener("change", event => {
    if (!themePreference) applyTheme(event.matches ? "dark" : "light");
  });

  let token = localStorage.getItem("id_token") || "";
  let email = localStorage.getItem("id_email") || "";

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function clearNoteForm() {
    resetVoiceInput();
    document.getElementById("entry-id").value = "";
    document.getElementById("entry-text").value = "";
    document.getElementById("entry-date").value = new Date().toISOString().slice(0, 10);
    document.getElementById("extract-status").textContent = "";
    document.getElementById("extract-cards").innerHTML = "";
    document.getElementById("raw-json-details").classList.add("hidden");
    document.getElementById("extract-raw").textContent = "";
    document.getElementById("recall-output").classList.add("hidden");
    document.getElementById("recall-output").textContent = "";
    document.getElementById("question").value = "";
  }

  function syncAuthUI() {
    const authed = Boolean(token);
    document.getElementById("auth-section").classList.toggle("hidden", authed);
    document.getElementById("app-section").classList.toggle("hidden", !authed);
    document.getElementById("user-badge").textContent = authed ? `Signed in as ${email}` : "";
    if (authed) {
      if (!document.getElementById("entry-date").value) {
        document.getElementById("entry-date").value = new Date().toISOString().slice(0, 10);
      }
      loadItems();
    }
  }

  async function api(path, opts = {}) {
    const headers = { ...(opts.headers || {}) };
    if (!(opts.body instanceof FormData)) {
      headers["Content-Type"] ??= "application/json";
    }
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(path, { ...opts, headers });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
    return data;
  }

  async function authAction(mode) {
    const em = document.getElementById("email").value.trim();
    const pw = document.getElementById("password").value;
    const statusEl = document.getElementById("auth-status");
    statusEl.textContent = "";
    try {
      const data = await api(`/api/auth/${mode}`, {
        method: "POST",
        body: JSON.stringify({ email: em, password: pw })
      });
      token = data.token;
      email = data.email;
      localStorage.setItem("id_token", token);
      localStorage.setItem("id_email", email);
      clearNoteForm();
      syncAuthUI();
    } catch (e) {
      statusEl.textContent = e.message;
    }
  }

  function logout() {
    token = "";
    email = "";
    localStorage.removeItem("id_token");
    localStorage.removeItem("id_email");
    clearNoteForm();
    document.getElementById("items-list").innerHTML = "";
    syncAuthUI();
  }

  function renderExtractionCards(data) {
    const container = document.getElementById("extract-cards");
    const rawDetails = document.getElementById("raw-json-details");
    const rawPre = document.getElementById("extract-raw");

    rawDetails.classList.remove("hidden");
    rawPre.textContent = JSON.stringify(data, null, 2);

    const extracted = data.extracted || {};
    const persistence = data.persistence || {};
    const items = extracted.items || [];

    if (!items.length) {
      container.innerHTML = `<div class="item-card"><span class="meta">No liked items stood out in this note.</span></div>`;
      return;
    }

    container.innerHTML = items.map(it => {
      const status = persistence[it.canonical_name] || "saved";
      const tags = (it.sub_tags || []).map(t => `#${escapeHtml(t)}`).join("  ");
      return `
        <div class="item-card">
          <div class="item-head">
            <div>
              <span class="item-title">${escapeHtml(it.name)}</span>
              <span class="badge">${escapeHtml(it.category)}</span>
              ${it.needs_review ? `<span class="badge review">needs review</span>` : ""}
            </div>
            <span class="badge status">${escapeHtml(status)}</span>
          </div>
          <p class="item-summary">${escapeHtml(it.liked_summary)}</p>
          ${it.quote ? `<blockquote class="quote">“${escapeHtml(it.quote)}”</blockquote>` : ""}
          <div class="meta">
            ${it.visit_date ? `Date: ${escapeHtml(it.visit_date)}` : ""}
            ${tags ? ` · ${tags}` : ""}
          </div>
        </div>
      `;
    }).join("");
  }

  async function extractEntry() {
    const customId = document.getElementById("entry-id").value.trim();
    const entry_id = customId || `note-${Date.now()}`;
    const entry_date = document.getElementById("entry-date").value || null;
    const text = document.getElementById("entry-text").value.trim();
    if (!text) return;

    const statusEl = document.getElementById("extract-status");
    statusEl.textContent = "Reading note...";
    try {
      const data = await api("/api/entries/extract", {
        method: "POST",
        body: JSON.stringify({ entry_id, entry_date, text })
      });
      statusEl.textContent = "Saved";
      renderExtractionCards(data);
      loadItems();
    } catch (e) {
      statusEl.textContent = "";
      document.getElementById("extract-cards").innerHTML =
        `<p class="error-text">${escapeHtml(e.message)}</p>`;
    }
  }

  async function loadItems() {
    const cat = document.getElementById("filter-category").value;
    const qs = cat ? `?category=${encodeURIComponent(cat)}` : "";
    const items = await api(`/api/items${qs}`);
    const container = document.getElementById("items-list");

    if (!items.length) {
      container.innerHTML = `<p class="meta">Nothing saved here yet.</p>`;
      return;
    }

    container.innerHTML = items.map(it => {
      const mentions = it.mentions || [];
      const dates = [...new Set(mentions.map(m => m.visit_date).filter(Boolean))];
      const latestQuote = mentions.length ? mentions[mentions.length - 1].quote : "";
      const tags = (it.sub_tags || []).map(t => `#${escapeHtml(t)}`).join("  ");
      return `
        <div class="item-card">
          <div class="item-head">
            <div>
              <span class="item-title">${escapeHtml(it.name)}</span>
              <span class="badge">${escapeHtml(it.category)}</span>
              ${it.needs_review ? `<span class="badge review">needs review</span>` : ""}
            </div>
            <span class="meta meta-inline">${mentions.length} ${mentions.length === 1 ? "mention" : "mentions"}</span>
          </div>
          <p class="item-summary">${escapeHtml(it.liked_summary)}</p>
          ${latestQuote ? `<blockquote class="quote">“${escapeHtml(latestQuote)}”</blockquote>` : ""}
          <div class="meta">
            ${dates.length ? `Dates: ${escapeHtml(dates.join(", "))}` : "No date recorded"}
            ${tags ? ` · ${tags}` : ""}
          </div>
        </div>
      `;
    }).join("");
  }

  async function askRecall() {
    const question = document.getElementById("question").value.trim();
    if (!question) return;
    const out = document.getElementById("recall-output");
    out.classList.remove("hidden");
    out.textContent = "Looking through your notes...";
    try {
      const data = await api("/api/recall", {
        method: "POST",
        body: JSON.stringify({ question })
      });
      out.textContent = data.answer;
    } catch (e) {
      out.textContent = `Could not complete recall: ${e.message}`;
    }
  }

  const recordButton = document.getElementById("record-voice");
  const voiceStatus = document.getElementById("voice-status");
  const voicePreview = document.getElementById("voice-preview");
  const voicePreviewText = document.getElementById("voice-preview-text");

  let recorder;
  let voiceSession;

  function showVoicePreview(text = "") {
    voicePreviewText.textContent = text;
    voicePreview.hidden = !text;
  }

  document.getElementById("add-transcript").addEventListener("click", () => {
    const note = document.getElementById("entry-text");
    const separator = note.value && !note.value.endsWith("\n") ? "\n" : "";

    note.value += separator + voicePreviewText.textContent;
    showVoicePreview();
    note.focus();
  });

  document.getElementById("discard-transcript").addEventListener("click", () => {
    showVoicePreview();
    recordButton.focus();
  });

  function resetVoiceInput() {
    voiceSession?.abort();
    if (recorder?.state === "recording") recorder.stop();
    recorder = undefined;
    showVoicePreview();
    voiceStatus.textContent = "";
    recordButton.dataset.state = "idle";
    recordButton.setAttribute("aria-label", "Record voice");
    recordButton.disabled = false;
  }

  recordButton.addEventListener("click", async () => {
    if (recorder?.state === "recording") {
      recordButton.disabled = true;
      recorder.stop();
      return;
    }

    voiceSession = new AbortController();
    const { signal } = voiceSession;
    let stream;
    recordButton.disabled = true;
    voiceStatus.textContent = "Waiting for microphone permission…";

    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (signal.aborted) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }

      const activeRecorder = new MediaRecorder(stream);
      recorder = activeRecorder;
      const chunks = [];

      activeRecorder.addEventListener("dataavailable", event => {
        if (event.data.size > 0) chunks.push(event.data);
      });

      activeRecorder.addEventListener("stop", async () => {
        stream.getTracks().forEach(track => track.stop());
        if (signal.aborted) return;

        const clip = new Blob(chunks, { type: activeRecorder.mimeType });
        showVoicePreview();

        try {
          if (!clip.size) throw new Error("No audio captured. Try again.");

          recordButton.dataset.state = "transcribing";
          recordButton.setAttribute("aria-label", "Transcribing audio");
          recordButton.disabled = true;
          voiceStatus.textContent = "Transcribing…";

          const format = clip.type.split(";")[0].split("/")[1] || "webm";
          const form = new FormData();
          form.append("audio", clip, `recording.${format}`);

          const { text } = await api("/api/audio/transcribe", {
            method: "POST",
            body: form,
            signal,
          });

          if (signal.aborted) return;
          showVoicePreview(text);
          voiceStatus.textContent = "";
        } catch (error) {
          if (!signal.aborted) voiceStatus.textContent = error.message;
        } finally {
          if (!signal.aborted) {
            recordButton.dataset.state = "idle";
            recordButton.setAttribute("aria-label", "Record voice");
            recordButton.disabled = false;
          }
        }
      });

      activeRecorder.start();
      recordButton.dataset.state = "recording";
      recordButton.setAttribute("aria-label", "Stop recording");
      voiceStatus.textContent = "Recording…";
    } catch {
      stream?.getTracks().forEach(track => track.stop());
      if (!signal.aborted) {
        voiceStatus.textContent = "Could not start recording. Check microphone permissions.";
      }
    } finally {
      if (!signal.aborted) recordButton.disabled = false;
    }
  });

  const password = document.getElementById('password');
  const toggle = document.getElementById('toggle-password');
  const eye = document.getElementById('password-eye');
  toggle.addEventListener('click', () => {
    const isHidden = password.type === 'password';
    password.type = isHidden ? 'text' : 'password';
    eye.src = `/static/icons/${isHidden ? 'eye' : 'eye-off'}.svg`;
    toggle.setAttribute('aria-label', isHidden ? 'Hide password' : 'Show password');
  });  
  document.getElementById("sign-in").addEventListener("click", () => authAction("login"));
  document.getElementById("create-account").addEventListener("click", () => authAction("signup"));
  document.getElementById("sign-out").addEventListener("click", logout);
  document.getElementById("save-and-extract").addEventListener("click", extractEntry);
  document.getElementById("filter-category").addEventListener("change", loadItems);
  document.getElementById("refresh-items").addEventListener("click", loadItems);
  document.getElementById("ask-recall").addEventListener("click", askRecall);

  syncAuthUI();
});
