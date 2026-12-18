(() => {
  const storageKey = "intellidiary-theme";
  const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");
  let themePreference = localStorage.getItem(storageKey);

  function applyTheme() {
    const theme = themePreference || (systemTheme.matches ? "dark" : "light");
    document.documentElement.dataset.theme = theme;

    document.querySelectorAll("img[data-light-src][data-dark-src]").forEach(image => {
      image.src = theme === "dark" ? image.dataset.darkSrc : image.dataset.lightSrc;
    });

    document.querySelectorAll("[data-theme-toggle]").forEach(button => {
      const state = button.getAttribute("role") === "switch" ? "aria-checked" : "aria-pressed";
      button.setAttribute(state, String(theme === "dark"));

      const icon = button.querySelector("img");
      if (icon) {
        icon.src = theme === "dark" ? "/frontend/icons/moon.svg" : "/frontend/icons/sun.svg";
      }
    });
  }

  applyTheme();

  document.addEventListener("DOMContentLoaded", () => {
    applyTheme();

    document.querySelectorAll("[data-theme-toggle]").forEach(button => {
      button.addEventListener("click", () => {
        themePreference = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
        localStorage.setItem(storageKey, themePreference);
        applyTheme();
      });
    });
  });

  systemTheme.addEventListener("change", applyTheme);
})();
