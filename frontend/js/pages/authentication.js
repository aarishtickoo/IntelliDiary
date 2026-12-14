(() => {
  const dashboardUrl = "/frontend/html/dashboard.html";

  if (localStorage.getItem("id_token")) {
    window.location.replace(dashboardUrl);
    return;
  }

  const emailInput = document.getElementById("email");
  const passwordInput = document.getElementById("password");
  const status = document.getElementById("auth-status");

  async function authenticate(action) {
    status.textContent = "";

    try {
      const response = await fetch(`/api/auth/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: emailInput.value.trim(),
          password: passwordInput.value
        })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || JSON.stringify(data));

      localStorage.setItem("id_token", data.token);
      localStorage.setItem("id_email", data.email);
      window.location.replace(dashboardUrl);
    } catch (error) {
      status.textContent = error.message;
    }
  }

  document.getElementById("sign-in").addEventListener("click", () => authenticate("login"));
  document.getElementById("create-account").addEventListener("click", () => authenticate("signup"));
})();
