"use strict";
const input = document.querySelector("#search");
const cards = Array.from(document.querySelectorAll(".searchable"));
const status = document.querySelector("#search-status");
function filter() {
  const query = input.value.trim().toLowerCase();
  let count = 0;
  for (const card of cards) {
    card.hidden = !card.textContent.toLowerCase().includes(query);
    if (!card.hidden) count++;
  }
  for (const level of document.querySelectorAll(".level")) level.hidden = !level.querySelector(".searchable:not([hidden])");
  status.textContent = query ? count + (count === 1 ? " match" : " matches") : "";
}
input.addEventListener("input", filter);
filter();
