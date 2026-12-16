const verificationUrl = "/frontend/html/verify-email.html";
const signInUrl = "/frontend/html/authentication.html";

export async function showEmailVerification(credentials, codeSent, finishSignIn) {
  // Keep the same document so verification can use the password held in memory.
  const response = await fetch(verificationUrl);
  if (!response.ok) throw new Error("Could not open email verification. Try signing in again.");
  const page = new DOMParser().parseFromString(await response.text(), "text/html");
  const panel = page.querySelector("main");
  if (!panel) throw new Error("Could not open email verification. Try signing in again.");

  const themeSwitch = document.querySelector("[data-theme-toggle]");
  document.querySelector(".container").replaceWith(themeSwitch, panel);
  document.body.classList.add("verify-email-page");
  document.title = page.title;
  window.history.pushState(null, "", verificationUrl);

  const form = panel.querySelector("#verify-email-form");
  const otpInputs = form.querySelectorAll(".otp-inputs input");
  const verifyButton = form.querySelector("#verify-email-button");
  const resendButton = panel.querySelector("#resend-code");
  const expiry = form.querySelector("#verification-expiry");
  const time = form.querySelector("#verification-time");
  const status = form.querySelector("#verification-status");
  const controller = new AbortController();
  let expiresAt = 0;
  let resendAt = 0;
  let busy = false;
  let locked = false;

  function showStatus(message, isError = false) {
    status.textContent = message;
    status.classList.toggle("error-text", isError);
  }

  function updateControls() {
    const now = Date.now();
    const secondsLeft = Math.max(0, Math.ceil((expiresAt - now) / 1000));
    const cooldown = Math.max(0, Math.ceil((resendAt - now) / 1000));
    expiry.hidden = !expiresAt;
    time.textContent = [Math.floor(secondsLeft / 60), secondsLeft % 60]
      .map(value => String(value).padStart(2, "0")).join(":");
    verifyButton.disabled = busy || locked || (expiresAt > 0 && secondsLeft === 0);
    resendButton.disabled = busy || cooldown > 0;
    resendButton.textContent = cooldown ? `Resend code (${cooldown}s)` : "Resend code";
  }

  function startTimers() {
    const now = Date.now();
    expiresAt = now + 5 * 60 * 1000;
    resendAt = now + 60 * 1000;
    locked = false;
  }

  async function requestCode(action, otp) {
    const verifying = action === "verify-email";
    if (busy || (verifying ? verifyButton.disabled : resendButton.disabled)) return;

    busy = true;
    showStatus(verifying ? "Verifying email…" : "Sending verification code…");
    updateControls();
    try {
      const response = await fetch(`/api/auth/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(verifying ? { ...credentials, otp } : credentials),
        signal: controller.signal
      });
      const data = await response.json();
      if (!response.ok) {
        if (response.status === 429) {
          if (verifying) locked = true;
          else resendAt = Date.now() + 60 * 1000;
        }
        const detail = Array.isArray(data.detail)
          ? data.detail.map(error => error.msg).join(" ")
          : data.detail;
        throw new Error(detail || "Email verification request failed.");
      }

      if (verifying) {
        closeVerification();
        finishSignIn(data);
        return;
      }

      startTimers();
      otpInputs.forEach(input => { input.value = ""; });
      otpInputs[0].focus();
      showStatus("Verification code sent.");
    } catch (error) {
      if (!controller.signal.aborted) showStatus(error.message, true);
    } finally {
      busy = false;
      if (!controller.signal.aborted) updateControls();
    }
  }

  otpInputs.forEach((input, index) => {
    input.addEventListener("input", event => {
      input.value = input.value.replace(/[^0-9]/g, "").slice(0, 1);
      if (event.inputType === "deleteContentBackward") {
        otpInputs[index - 1]?.focus();
      } else if (input.value) {
        otpInputs[index + 1]?.focus();
      }
    });

    input.addEventListener("keydown", event => {
      if (event.key === "Backspace") {
        event.preventDefault();
        input.value = "";
        otpInputs[index - 1]?.focus();
      }
    });

    input.addEventListener("paste", event => {
      const digits = event.clipboardData.getData("text").replace(/[^0-9]/g, "");
      if (digits.length !== otpInputs.length) return;
      event.preventDefault();
      otpInputs.forEach((box, position) => { box.value = digits[position]; });
      otpInputs[otpInputs.length - 1].focus();
    });
  });

  form.addEventListener("submit", event => {
    event.preventDefault();
    const otp = Array.from(otpInputs, input => input.value).join("");
    if (!/^[0-9]{6}$/.test(otp)) {
      showStatus("Enter all six digits.", true);
      return;
    }
    requestCode("verify-email", otp);
  });

  resendButton.addEventListener("click", () => requestCode("resend-verification"));
  panel.querySelector("#verification-back").addEventListener("submit", event => {
    event.preventDefault();
    closeVerification();
    window.history.back();
  });

  function closeVerification() {
    credentials.password = "";
    controller.abort();
    window.clearInterval(timer);
  }

  window.addEventListener("popstate", () => {
    closeVerification();
    window.location.reload();
  }, { once: true });
  window.addEventListener("pagehide", closeVerification, { once: true });
  window.addEventListener("pageshow", event => {
    if (event.persisted) window.location.replace(signInUrl);
  });

  if (codeSent) startTimers();
  const timer = window.setInterval(updateControls, 250);
  updateControls();
  otpInputs[0].focus();
  if (!codeSent) requestCode("resend-verification");
}

const standaloneForm = document.getElementById("verify-email-form");
if (standaloneForm) {
  standaloneForm.querySelector("#verification-status").textContent =
    "Return to sign in to continue email verification.";
}
