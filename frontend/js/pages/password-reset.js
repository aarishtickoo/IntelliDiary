import {
  OTP_EXPIRY_MS, RESEND_COOLDOWN_MS, formatCountdown, secondsRemaining,
  setupOtpInputs, setupPasswordToggles
} from "../shared/auth-controls.js";

(() => {
  const pageRoot = "/frontend/html/";
  const forgotUrl = `${pageRoot}forgot-password.html`;
  const form = document.getElementById("forgot-password-form");
  if (!form) {
    window.location.replace(forgotUrl);
    return;
  }

  const controller = new AbortController();
  let email = "";
  let resetToken = "";
  let busy = false;
  let timer;

  function showStatus(form, message, isError = false) {
    const status = form.querySelector(".reset-status");
    status.textContent = message;
    status.classList.toggle("error-text", isError);
  }

  async function post(action, body) {
    const response = await fetch(`/api/auth/${action}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: controller.signal
    });
    if (response.status === 204) return;
    const data = await response.json().catch(() => null);
    if (response.ok && data) return data;

    const detail = data?.detail;
    const message = Array.isArray(detail) ? detail.map(error => error.msg).join(" ") : detail;
    const error = new Error(message || "Could not complete the password reset request. Try again.");
    error.status = response.status;
    throw error;
  }

  async function loadScreen(name) {
    const url = `${pageRoot}${name}.html`;
    const response = await fetch(url, { signal: controller.signal });
    if (!response.ok) throw new Error("Could not open the next password reset screen. Try again.");
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    const panel = page.querySelector("main");
    if (!panel) throw new Error("Could not open the next password reset screen. Try again.");
    return { url, title: page.title, panel };
  }

  function showScreen({ url, title, panel }) {
    // Replacing the panel keeps the reset token in this document's memory.
    document.querySelector("main").replaceWith(panel);
    document.title = title;
    window.history.replaceState(null, "", url);
  }

  async function runRequest(form, loadingMessage, action, updateControls = () => {}) {
    if (busy || controller.signal.aborted) return;
    const submit = form.querySelector('button[type="submit"]');
    busy = true;
    submit.disabled = true;
    showStatus(form, loadingMessage);
    updateControls();
    try {
      await action();
    } catch (error) {
      if (!controller.signal.aborted) showStatus(form, error.message, true);
    } finally {
      busy = false;
      if (form.isConnected && !controller.signal.aborted) {
        submit.disabled = false;
        updateControls();
      }
    }
  }

  function setupCodeForm(form, message) {
    const inputs = setupOtpInputs(form);
    const verify = form.querySelector('button[type="submit"]');
    const resend = form.querySelector("#resend-reset-code");
    const time = form.querySelector(".verification-expiry time");
    let expiresAt;
    let resendAt;

    function startTimers() {
      const now = Date.now();
      expiresAt = now + OTP_EXPIRY_MS;
      resendAt = now + RESEND_COOLDOWN_MS;
    }

    function updateControls() {
      const now = Date.now();
      const remaining = secondsRemaining(expiresAt, now);
      const cooldown = secondsRemaining(resendAt, now);
      time.textContent = formatCountdown(remaining);
      verify.disabled = busy || remaining === 0;
      resend.disabled = busy || cooldown > 0;
      resend.textContent = cooldown ? `Resend code (${cooldown}s)` : "Resend code";
    }

    form.addEventListener("submit", event => {
      event.preventDefault();
      if (verify.disabled) return;
      const otp = Array.from(inputs, input => input.value).join("");
      if (!/^[0-9]{6}$/.test(otp)) {
        showStatus(form, "Enter all six digits.", true);
        return;
      }

      runRequest(form, "Verifying reset code…", async () => {
        const screen = await loadScreen("reset-password");
        const data = await post("verify-reset-code", { email, otp });
        resetToken = data.reset_token;
        window.clearInterval(timer);
        showScreen(screen);
        setupPasswordForm(screen.panel.querySelector("form"));
      }, updateControls);
    });

    resend.addEventListener("click", () => {
      if (resend.disabled) return;
      runRequest(form, "Requesting another reset code…", async () => {
        const data = await post("forgot-password", { email });
        startTimers();
        inputs.forEach(input => { input.value = ""; });
        inputs[0].focus();
        showStatus(form, data.message);
      }, updateControls);
    });

    startTimers();
    timer = window.setInterval(updateControls, 250);
    showStatus(form, message);
    inputs[0].focus();
  }

  function setupPasswordForm(form) {
    const password = form.querySelector("#new-password");
    const confirmation = form.querySelector("#confirm-password");
    const submit = form.querySelector('button[type="submit"]');
    const restart = form.querySelector("#restart-password-reset");
    setupPasswordToggles(form);
    submit.disabled = false;
    password.focus();

    form.addEventListener("submit", event => {
      event.preventDefault();
      if (submit.disabled || !resetToken) return;
      if (password.value.length < 6) {
        showStatus(form, "Enter a password with at least 6 characters.", true);
        password.focus();
        return;
      }
      if (password.value !== confirmation.value) {
        showStatus(form, "The passwords don’t match.", true);
        confirmation.focus();
        return;
      }

      runRequest(form, "Resetting password…", async () => {
        try {
          await post("reset-password", {
            email,
            reset_token: resetToken,
            new_password: password.value
          });
        } catch (error) {
          if (error.status === 400) {
            resetToken = "";
            form.reset();
            restart.hidden = false;
          }
          throw error;
        }
        resetToken = "";
        form.reset();
        localStorage.removeItem("id_token");
        localStorage.removeItem("id_email");
        window.location.replace(`${pageRoot}authentication.html`);
      }, () => { submit.disabled = busy || !resetToken; });
    });
  }

  form.querySelector('button[type="submit"]').disabled = false;
  form.addEventListener("submit", event => {
    event.preventDefault();
    const address = form.querySelector("#reset-email").value.trim();
    runRequest(form, "Requesting a reset code…", async () => {
      const screen = await loadScreen("verify-reset-code");
      const data = await post("forgot-password", { email: address });
      email = address;
      showScreen(screen);
      setupCodeForm(screen.panel.querySelector("form"), data.message);
    });
  });

  window.addEventListener("pagehide", () => {
    resetToken = "";
    email = "";
    document.getElementById("reset-password-form")?.reset();
    controller.abort();
    window.clearInterval(timer);
  });
  window.addEventListener("pageshow", event => {
    if (event.persisted) window.location.replace(forgotUrl);
  });
})();
