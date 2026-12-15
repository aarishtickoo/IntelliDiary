const collapseButton = document.querySelector(".sidebar-collapse");
const layout = collapseButton.closest(".app-layout");
const label = collapseButton.querySelector("span");
const storageKey = "intellidiary-sidebar-collapsed";

for (const item of layout.querySelectorAll(".sidebar-nav a, .sidebar-new-entry summary, .sidebar-footer a")) {
  item.title = item.textContent.trim();
}

function setCollapsed(collapsed) {
  layout.classList.toggle("sidebar-collapsed", collapsed);
  label.textContent = collapsed ? "Expand" : "Collapse";
  collapseButton.title = collapsed ? "Expand sidebar" : "Collapse sidebar";
  collapseButton.setAttribute("aria-expanded", String(!collapsed));
}

setCollapsed(sessionStorage.getItem(storageKey) === "true");

collapseButton.addEventListener("click", () => {
  const collapsed = !layout.classList.contains("sidebar-collapsed");
  setCollapsed(collapsed);
  sessionStorage.setItem(storageKey, String(collapsed));
});

collapseButton.disabled = false;
