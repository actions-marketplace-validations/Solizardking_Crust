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
  status.textContent = count + " matching research records";
}
input.addEventListener("input", filter);
filter();
