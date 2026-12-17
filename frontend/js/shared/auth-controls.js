export const OTP_EXPIRY_MS = 5 * 60 * 1000;
export const RESEND_COOLDOWN_MS = 60 * 1000;

export function secondsRemaining(deadline, now = Date.now()) {
  return Math.max(0, Math.ceil((deadline - now) / 1000));
}

export function formatCountdown(seconds) {
  return [Math.floor(seconds / 60), seconds % 60]
    .map(value => String(value).padStart(2, "0")).join(":");
}

export function setupOtpInputs(form) {
  const inputs = form.querySelectorAll(".otp-inputs input");
  inputs.forEach((input, index) => {
    input.addEventListener("input", event => {
      input.value = input.value.replace(/[^0-9]/g, "").slice(0, 1);
      if (event.inputType === "deleteContentBackward") {
        inputs[index - 1]?.focus();
      } else if (input.value) {
        inputs[index + 1]?.focus();
      }
    });

    input.addEventListener("keydown", event => {
      if (event.key === "Backspace") {
        event.preventDefault();
        input.value = "";
        inputs[index - 1]?.focus();
      }
    });

    input.addEventListener("paste", event => {
      const digits = event.clipboardData.getData("text").replace(/[^0-9]/g, "");
      if (digits.length !== inputs.length) return;
      event.preventDefault();
      inputs.forEach((box, position) => { box.value = digits[position]; });
      inputs[inputs.length - 1].focus();
    });
  });
  return inputs;
}

export function setupPasswordToggles(container) {
  container.querySelectorAll(".password-toggle").forEach(toggle => {
    const password = document.getElementById(toggle.getAttribute("aria-controls"));
    const eye = toggle.querySelector("img");
    const showLabel = toggle.getAttribute("aria-label");
    toggle.disabled = false;
    toggle.addEventListener("click", () => {
      const isHidden = password.type === "password";
      password.type = isHidden ? "text" : "password";
      eye.src = `/frontend/icons/${isHidden ? "eye" : "eye-off"}.svg`;
      toggle.setAttribute("aria-label", isHidden ? showLabel.replace(/^Show /, "Hide ") : showLabel);
    });
  });
}
