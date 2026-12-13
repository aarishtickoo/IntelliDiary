(() => {
  const storageKey = "intellidiary-theme";
  const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");
  let themePreference = localStorage.getItem(storageKey);
  let themeSwitch;

  function applyTheme() {
    const theme = themePreference || (systemTheme.matches ? "dark" : "light");
    document.documentElement.dataset.theme = theme;

    if (themeSwitch) {
      const state = themeSwitch.getAttribute("role") === "switch" ? "aria-checked" : "aria-pressed";
      themeSwitch.setAttribute(state, String(theme === "dark"));
    }
  }

  applyTheme();

  document.addEventListener("DOMContentLoaded", () => {
    themeSwitch = document.querySelector("[data-theme-toggle]");
    applyTheme();

    themeSwitch?.addEventListener("click", () => {
      themePreference = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      localStorage.setItem(storageKey, themePreference);
      applyTheme();
    });
  });

  systemTheme.addEventListener("change", applyTheme);
})();
