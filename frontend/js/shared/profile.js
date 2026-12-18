const profileButton = document.querySelector("[data-profile-toggle]");

if (profileButton) {
  const userEmail = localStorage.getItem("id_email") || "";
  const avatar = document.createElement("span");
  avatar.className = "profile-avatar";
  avatar.textContent = userEmail.charAt(0).toUpperCase() || "U";
  avatar.setAttribute("aria-hidden", "true");
  profileButton.replaceChildren(avatar);

  const menu = document.createElement("div");
  menu.id = "profile-dropdown";
  menu.className = "profile-dropdown";
  menu.hidden = true;

  const email = document.createElement("p");
  email.className = "profile-email";
  email.textContent = userEmail;
  email.hidden = !email.textContent;

  const signOut = document.createElement("button");
  signOut.type = "button";
  signOut.className = "profile-sign-out";
  signOut.innerHTML = `
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M10 17l5-5-5-5m5 5H3m9-8h7a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-7"/>
    </svg>
    Sign out
  `;

  menu.append(email, signOut);
  profileButton.after(menu);
  profileButton.setAttribute("aria-controls", menu.id);
  profileButton.setAttribute("aria-expanded", "false");

  function setOpen(open) {
    menu.hidden = !open;
    profileButton.setAttribute("aria-expanded", String(open));
  }

  profileButton.addEventListener("click", () => setOpen(menu.hidden));

  document.addEventListener("click", event => {
    if (!menu.hidden && !profileButton.contains(event.target) && !menu.contains(event.target)) {
      setOpen(false);
    }
  });

  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !menu.hidden) {
      setOpen(false);
      profileButton.focus();
    }
  });

  signOut.addEventListener("click", () => {
    localStorage.removeItem("id_token");
    localStorage.removeItem("id_email");
    window.location.replace("/frontend/html/authentication.html");
  });
}
