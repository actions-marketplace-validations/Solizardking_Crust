// The race on the competition page. It only replays the numbers that are already on the page.
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const lanes = [...document.querySelectorAll('#race .lane')].map((lane) => {
  const count = lane.querySelector('b'), bar = lane.querySelector('i');
  return {count, bar, text: count.textContent, end: Number(count.textContent.replace(/,/g, '')), width: bar.style.width};
});
const again = document.getElementById('again');

/** Everyone spends the same compute at the same speed, so all bars stop together. */
function race() {
  const start = performance.now(), length = 2600;
  again.disabled = true;
  (function tick(now) {
    const part = Math.min(1, Math.max(0, now - start) / length);
    for (const {count, bar, text, end, width} of lanes) {
      count.textContent = part < 1 ? Math.floor(end * part).toLocaleString('en-US') : text;
      bar.style.width = part < 1 ? `calc(${width} * ${part})` : width;
    }
    if (part < 1) requestAnimationFrame(tick); else again.disabled = false;
  })(start);
}

if (!still) {
  again.hidden = false;
  again.addEventListener('click', race);
  race();
}

for (const button of document.querySelectorAll('[data-copy]')) button.addEventListener('click', async () => {
  const target = document.getElementById(button.dataset.copy);
  let said = 'Copied';
  try { await navigator.clipboard.writeText(target.textContent); } catch { getSelection().selectAllChildren(target); said = 'Selected'; }
  button.textContent = said;
  setTimeout(() => { button.textContent = 'Copy'; }, 1600);
});
