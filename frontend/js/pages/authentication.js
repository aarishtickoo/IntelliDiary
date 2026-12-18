import { showEmailVerification } from "../verify-email.js";
import { setupPasswordToggles } from "../shared/auth-controls.js";

(() => {
  const dashboardUrl = "/frontend/html/dashboard.html";
  const url = new URL(window.location.href);
  const googleResult = url.searchParams.get("google");

  if (!googleResult && localStorage.getItem("id_token")) {
    window.location.replace(dashboardUrl);
    return;
  }

  const emailInput = document.getElementById("email");
  const passwordInput = document.getElementById("password");
  const status = document.getElementById("auth-status");
  const signInButton = document.getElementById("sign-in");
  const signupButton = document.getElementById("create-account");
  setupPasswordToggles(document.getElementById("auth-form"));

  function finishSignIn(data) {
    localStorage.setItem("id_email", data.email);
    localStorage.setItem("id_token", data.token);
    window.location.replace(dashboardUrl);
  }

  async function authenticate(action) {
    if (signInButton.disabled) return;
    const credentials = { email: emailInput.value.trim(), password: passwordInput.value };
    signInButton.disabled = signupButton.disabled = true;
    status.textContent = action === "signup" ? "Creating account…" : "Signing in…";

    try {
      const response = await fetch(`/api/auth/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(credentials)
      });
      const data = await response.json();
      const needsVerification = response.ok && data.verification_required;
      const unverifiedLogin = action === "login" && response.status === 403
        && data.detail === "Email verification required";
      if (needsVerification || unverifiedLogin) {
        passwordInput.value = "";
        await showEmailVerification(credentials, needsVerification, finishSignIn);
        return;
      }
      if (!response.ok) throw new Error(data.detail || JSON.stringify(data));

      finishSignIn(data);
    } catch (error) {
      credentials.password = "";
      status.textContent = error.message;
    } finally {
      signInButton.disabled = signupButton.disabled = false;
    }
  }

  async function completeGoogleSignIn() {
    status.textContent = "Completing Google sign-in…";
    try {
      const response = await fetch("/api/auth/google/complete", { method: "POST" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not complete Google sign-in.");
      finishSignIn(data);
    } catch (error) {
      status.textContent = error.message;
    }
  }

  document.getElementById("google-sign-in").addEventListener("click", () => {
    window.location.assign("/api/auth/google/login");
  });
  document.getElementById("auth-form").addEventListener("submit", (event) => {
    event.preventDefault();
    authenticate("login");
  });
  signupButton.addEventListener("click", () => authenticate("signup"));

  if (googleResult) {
    url.searchParams.delete("google");
    window.history.replaceState(null, "", url);
    if (googleResult === "complete") {
      completeGoogleSignIn();
    } else if (googleResult === "invite_only") {
      status.textContent = "IntelliDiary is currently invite-only. Please use an invited email address.";
    } else if (googleResult === "email_in_use") {
      status.textContent = "An account already uses this email address. Sign in with your password.";
    } else if (googleResult === "unverified_email") {
      status.textContent = "Google did not return a verified email address.";
    } else if (googleResult === "unavailable") {
      status.textContent = "Google sign-in is temporarily unavailable. Try again.";
    } else {
      status.textContent = "Google sign-in did not complete. Try again.";
    }
  }
})();
