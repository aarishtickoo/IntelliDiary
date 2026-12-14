const filters = document.getElementById("items-filters");
const refresh = document.getElementById("refresh-items");
const status = document.getElementById("items-status");
const list = document.getElementById("items-list");
const cardTemplate = document.getElementById("item-card-template");

const categoryNames = {
  food: "Food",
  place: "Place",
  movie: "Movie",
  song: "Song",
  book: "Book",
  other: "Other"
};

let category = "";
let pendingRequest;

function addText(parent, tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  parent.append(element);
}

function renderItem(item) {
  const card = cardTemplate.content.firstElementChild.cloneNode(true);
  const itemCategory = Object.hasOwn(categoryNames, item.category) ? item.category : "other";
  const mentions = item.mentions || [];
  const preview = card.querySelector(".item-preview");
  const descriptions = [...new Set(mentions.map(mention => mention.liked_summary || mention.quote).filter(Boolean))];

  card.querySelector(".item-icon-tile use").setAttribute("href", `#item-icon-${itemCategory}`);
  card.querySelector(".item-name").textContent = item.name;
  card.querySelector(".item-category").textContent = categoryNames[itemCategory];
  card.querySelector(".item-mention-count").textContent = `${mentions.length} ${mentions.length === 1 ? "mention" : "mentions"}`;

  if (item.needs_review) addText(card.querySelector(".item-heading"), "span", "Needs review", "item-review");
  for (const description of descriptions.slice(0, 2)) {
    addText(preview, "span", `• ${description}`);
  }
  if (!descriptions.length && item.liked_summary) addText(preview, "span", item.liked_summary);

  const mentionList = card.querySelector(".item-mentions");
  for (const mention of mentions) {
    const row = document.createElement("li");
    if (mention.liked_summary) addText(row, "p", mention.liked_summary);
    if (mention.quote) addText(row, "blockquote", `“${mention.quote}”`);
    if (mention.visit_date) addText(row, "p", mention.visit_date, "item-mention-meta");
    mentionList.append(row);
  }
  if (!mentions.length) addText(mentionList, "li", "No mention details available.");

  card.querySelector(".item-tags").textContent = (item.sub_tags || []).map(tag => `#${tag}`).join(" · ");
  return card;
}

async function loadItems() {
  const token = localStorage.getItem("id_token");
  if (!token) {
    window.location.replace("/frontend/html/authentication.html");
    return;
  }

  pendingRequest?.abort();
  pendingRequest = new AbortController();
  const { signal } = pendingRequest;
  const query = category ? `?category=${encodeURIComponent(category)}` : "";

  list.setAttribute("aria-busy", "true");
  status.classList.remove("items-error");
  status.textContent = "Loading liked items…";
  list.replaceChildren();

  try {
    const response = await fetch(`/api/items${query}`, {
      headers: { Authorization: `Bearer ${token}` },
      signal
    });
    const data = await response.json().catch(() => null);
    if (signal.aborted) return;
    if (!response.ok) throw new Error(data?.detail || `Request failed (${response.status}).`);
    if (!Array.isArray(data)) throw new Error("The server returned an unexpected response.");

    list.replaceChildren(...data.map(renderItem));
    if (data.length) {
      status.textContent = `${data.length} ${data.length === 1 ? "item" : "items"} found`;
    } else {
      status.textContent = category ? `No liked items in ${categoryNames[category]} yet.` : "Nothing saved here yet.";
    }
  } catch (error) {
    if (signal.aborted) return;
    status.classList.add("items-error");
    status.textContent = `Could not load liked items. ${error.message}`;
  } finally {
    if (!signal.aborted) list.setAttribute("aria-busy", "false");
  }
}

filters.addEventListener("click", event => {
  const button = event.target.closest("button[data-category]");
  if (!button || button.dataset.category === category) return;

  category = button.dataset.category;
  for (const filter of filters.querySelectorAll("button[data-category]")) {
    filter.setAttribute("aria-pressed", String(filter === button));
  }
  loadItems();
});

refresh.addEventListener("click", loadItems);
loadItems();
