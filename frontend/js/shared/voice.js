export function initVoiceInput({ writing, api }) {
  const recordButton = document.getElementById("record-voice");
  const voiceStatus = document.getElementById("voice-status");
  const preview = document.getElementById("voice-preview");
  const previewText = document.getElementById("voice-preview-text");
  let recorder;
  let stream;
  let session;

  function showPreview(text = "") {
    previewText.textContent = text;
    preview.hidden = !text;
  }

  function releaseMicrophone() {
    stream?.getTracks().forEach(track => track.stop());
    stream = undefined;
  }

  function setIdle() {
    recordButton.dataset.state = "idle";
    recordButton.setAttribute("aria-label", "Record voice");
    recordButton.setAttribute("aria-pressed", "false");
    recordButton.disabled = false;
  }

  document.getElementById("add-transcript").addEventListener("click", () => {
    const separator = writing.value && !writing.value.endsWith("\n") ? "\n" : "";
    writing.value += separator + previewText.textContent;
    writing.dispatchEvent(new Event("input", { bubbles: true }));
    showPreview();
    writing.focus();
    writing.setSelectionRange(writing.value.length, writing.value.length);
  });

  document.getElementById("discard-transcript").addEventListener("click", () => {
    showPreview();
    recordButton.focus();
  });

  window.addEventListener("pagehide", () => {
    session?.abort();
    if (recorder?.state === "recording") recorder.stop();
    recorder = undefined;
    releaseMicrophone();
    showPreview();
    voiceStatus.textContent = "";
    setIdle();
  });

  recordButton.addEventListener("click", async () => {
    if (recorder?.state === "recording") {
      recordButton.disabled = true;
      recorder.stop();
      return;
    }

    session = new AbortController();
    const { signal } = session;
    recordButton.disabled = true;
    showPreview();
    voiceStatus.classList.remove("entry-error");
    voiceStatus.textContent = "Waiting for microphone permission…";

    try {
      const microphone = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (signal.aborted) {
        microphone.getTracks().forEach(track => track.stop());
        return;
      }

      stream = microphone;
      const activeRecorder = new MediaRecorder(stream);
      recorder = activeRecorder;
      const chunks = [];

      activeRecorder.addEventListener("dataavailable", event => {
        if (event.data.size > 0) chunks.push(event.data);
      });

      activeRecorder.addEventListener("error", () => {
        if (signal.aborted) return;
        session.abort();
        recorder = undefined;
        releaseMicrophone();
        voiceStatus.classList.add("entry-error");
        voiceStatus.textContent = "Could not record audio.";
        setIdle();
      });

      activeRecorder.addEventListener("stop", async () => {
        if (signal.aborted) return;
        releaseMicrophone();
        recorder = undefined;
        const clip = new Blob(chunks, { type: activeRecorder.mimeType });

        try {
          if (!clip.size) throw new Error("No audio captured. Try again.");

          recordButton.dataset.state = "transcribing";
          recordButton.setAttribute("aria-label", "Transcribing audio");
          recordButton.setAttribute("aria-pressed", "false");
          recordButton.disabled = true;
          voiceStatus.textContent = "Transcribing…";

          const format = clip.type.split("/")[1]?.split(";")[0] || "webm";
          const form = new FormData();
          form.append("audio", clip, `recording.${format}`);
          const { text } = await api("/api/audio/transcribe", {
            method: "POST",
            body: form,
            signal
          });

          if (signal.aborted) return;
          showPreview(text);
          voiceStatus.textContent = "";
        } catch (error) {
          if (signal.aborted) return;
          voiceStatus.classList.add("entry-error");
          voiceStatus.textContent = error.message;
        } finally {
          if (!signal.aborted) setIdle();
        }
      });

      activeRecorder.start();
      recordButton.dataset.state = "recording";
      recordButton.setAttribute("aria-label", "Stop recording");
      recordButton.setAttribute("aria-pressed", "true");
      recordButton.disabled = false;
      voiceStatus.textContent = "Recording…";
    } catch {
      if (signal.aborted) return;
      releaseMicrophone();
      recorder = undefined;
      voiceStatus.classList.add("entry-error");
      voiceStatus.textContent = "Could not start recording. Check microphone permissions.";
      setIdle();
    }
  });
}
