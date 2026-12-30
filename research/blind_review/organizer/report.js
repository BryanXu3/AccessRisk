"use strict";
const get = id => document.getElementById(id);
const panel = button => get(button.getAttribute("aria-controls"));

for (const group of [get("views"), get("bases")]) {
  const buttons = group.querySelectorAll("button");
  for (const button of buttons) {
    button.addEventListener("click", () => {
      for (const item of buttons) {
        item.setAttribute("aria-pressed", String(item === button));
        panel(item).hidden = item !== button;
      }
    });
  }
}

const items = [...get("people").querySelectorAll("button")];
const filter = get("filter");
const query = get("search");
let visible = [];
let active;

function show(item) {
  if (active) {
    active.removeAttribute("aria-current");
    panel(active).hidden = true;
  }
  active = item;
  const index = visible.indexOf(item);
  get("none").hidden = Boolean(item);
  get("prev").disabled = index <= 0;
  get("next").disabled = index >= visible.length - 1;
  if (item) {
    item.setAttribute("aria-current", "true");
    panel(item).hidden = false;
    const list = get("people");
    const top = item.offsetTop - list.offsetTop;
    if (top < list.scrollTop || top + item.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = top;
    }
  }
  get("position").textContent = item
    ? (index + 1) + " / " + visible.length + " 单 · " + item.querySelector("b").textContent
    : "0 单";
}

function apply() {
  const text = query.value.trim().toLowerCase();
  visible = items.filter(item => {
    item.hidden = (filter.value !== "all" && filter.value !== item.dataset.kind)
      || !panel(item).textContent.toLowerCase().includes(text);
    return !item.hidden;
  });
  show(visible.includes(active) ? active : visible[0]);
}

for (const item of items) item.addEventListener("click", () => show(item));
get("prev").addEventListener("click", () => show(visible[visible.indexOf(active) - 1]));
get("next").addEventListener("click", () => show(visible[visible.indexOf(active) + 1]));
query.addEventListener("input", apply);
filter.addEventListener("change", apply);
if (!items.some(item => item.dataset.kind === "disputed")) filter.value = "all";
apply();
