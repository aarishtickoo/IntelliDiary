const searchInput = document.querySelector('form[role="search"] input[type="search"]');

if (searchInput) {
  searchInput.setAttribute("aria-keyshortcuts", "Meta+K");
  document.addEventListener("keydown", event => {
    if (event.metaKey && !event.altKey && !event.shiftKey && event.key.toLowerCase() === "k") {
      event.preventDefault();
      searchInput.focus();
    }
  });
}
