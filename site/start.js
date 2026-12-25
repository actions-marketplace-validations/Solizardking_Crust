// The start page: open GitHub's own editor with each file filled in. Nothing is sent from this page.
const $ = (id) => document.getElementById(id);
const REPO = /^(?:https:\/\/github\.com\/)?([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))\/([A-Za-z0-9._-]{1,100}?)(?:\.git)?\/?$/;
const FILES = [['add-prog', 'agent_budget.crust', 'c-prog'], ['add-flow', '.github/workflows/crust.yml', 'c-flow']];
const input = $('repo');

function update() {
  const text = input.value.trim(), match = REPO.exec(text);
  const found = match && !/^\.+$/.test(match[2]);
  const base = found ? `https://github.com/${match[1]}/${match[2]}` : '';
  const links = FILES.map(([id, name, source]) =>
    [id, `${base}/new/main?filename=${encodeURIComponent(name)}&value=${encodeURIComponent($(source).textContent)}`]);
  for (const [id, href] of [...links, ['see-run', `${base}/actions`]]) {
    $(id).hidden = !found;
    if (found) $(id).href = href; else $(id).removeAttribute('href');
  }
  $('repo-said').textContent = found ? `Ready. The buttons below open ${match[1]}/${match[2]}.` : '';
}
input.addEventListener('input', () => { input.removeAttribute('aria-invalid'); update(); });
input.addEventListener('change', () => {
  update();
  if (!input.value.trim() || !$('add-prog').hidden) return;
  input.setAttribute('aria-invalid', 'true');
  $('repo-said').textContent = 'Use the form your-name/your-repository, as in its GitHub address.';
});
update();

for (const button of document.querySelectorAll('[data-copy]')) button.addEventListener('click', async () => {
  const target = $(button.dataset.copy);
  let said = 'Copied';
  try { await navigator.clipboard.writeText(target.textContent); } catch { getSelection().selectAllChildren(target); said = 'Selected'; }
  button.textContent = said;
  setTimeout(() => { button.textContent = 'Copy'; }, 1600);
});
