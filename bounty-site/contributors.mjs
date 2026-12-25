// Who holds bounty slots, counted from the public ledger, and the live card the README embeds.
// The rules match scripts/build_contributors.py, which builds crust.trade/contributors.html.
const HANDLE = /^[A-Za-z0-9][A-Za-z0-9-]{0,38}$/;
const PUBLIC_REPOS = new Set(["crust", "crust-svm", "percolator-crust", "pqai", "crypto-notes", "cuda-crust"]);
const KINDS = ["paid", "accepted", "active", "conditional"];

function isPublic(slot, ledger) {
  const repo = String(slot.issue_repo || ledger.repo || "Solizardking/Crust").toLowerCase().split("/");
  return repo.length === 2 && repo[0] === "solizardking" && PUBLIC_REPOS.has(repo[1]);
}

/** One entry per GitHub account, most completed work first. "conditional" means activation was only requested. */
export function listContributors(ledger) {
  const people = new Map();
  for (const slot of ledger.slots) {
    const login = slot.contributor;
    if (typeof login !== "string" || !HANDLE.test(login) || slot.status === "open" || !isPublic(slot, ledger)) continue;
    const kind = slot.status === "active" && slot.stage === "activation_requested" ? "conditional" : slot.status;
    const key = login.toLowerCase();
    if (!people.has(key)) people.set(key, { github: login, slots: 0, paid: 0, accepted: 0, active: 0, conditional: 0 });
    const p = people.get(key);
    p.slots++;
    p[kind]++;
  }
  const done = (p) => p.paid + p.accepted;
  return [...people.values()].sort((a, b) =>
    done(b) - done(a) || b.active - a.active || a.github.toLowerCase().localeCompare(b.github.toLowerCase(), "en"));
}

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const utc = (iso) => {
  const d = new Date(iso);
  return iso && !Number.isNaN(+d) ? d.toISOString().slice(0, 16).replace("T", " ") + " UTC" : "unknown";
};
const SANS = "Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif";
const MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";
const COLOR = { paid: "#14F195", accepted: "#14F195", active: "#c4a1ff", conditional: "#fbbf24", open: "#fafafa" };
const WORD = { paid: "paid", accepted: "accepted", active: "active", conditional: "requested" };
const COLS = 4;
const MAX_PEOPLE = 32;

/** No <style>, script, font or remote image: GitHub shows the card through an image proxy that blocks them. */
export function renderBoardSvg({ ledger, totals, lastSync, live }) {
  const people = listContributors(ledger);
  const shown = people.length > MAX_PEOPLE ? people.slice(0, MAX_PEOPLE - 1) : people;
  const cells = shown.length + (people.length > shown.length ? 1 : 0);
  const rows = Math.max(1, Math.ceil(cells / COLS));
  const height = 330 + rows * 50 + 46;
  const text = (x, y, size, fill, body, more = "") =>
    `<text x="${x}" y="${y}" font-size="${size}" fill="${fill}" font-family="${SANS}" ${more}>${esc(body)}</text>`;
  const mono = (x, y, size, fill, body, more = "") => text(x, y, size, fill, body, more).replace(SANS, MONO);

  const kpis = [["open", "OPEN TO CLAIM"], ["active", "ACTIVE"], ["accepted", "ACCEPTED, NOT YET PAID"], ["paid", "PAID"]]
    .map(([key, label], i) => {
      const x = 48 + i * 280;
      return `<rect x="${x}" y="112" width="264" height="104" rx="12" fill="#000" stroke="#27272a"/>` +
        mono(x + 20, 140, 13, "#a1a1aa", label, 'font-weight="600" letter-spacing=".6"') +
        mono(x + 20, 184, 36, COLOR[key], totals[key + "_slots"], 'font-weight="700"') +
        mono(x + 244, 184, 18, "#a1a1aa", totals[key + "_sol"].toFixed(2) + " SOL", 'text-anchor="end"');
    }).join("");

  let at = 48;
  const bar = ["paid", "accepted", "active"].map((key) => {
    const width = totals.slots ? (1104 * totals[key + "_slots"]) / totals.slots : 0;
    const part = width ? `<rect x="${at.toFixed(1)}" y="236" width="${width.toFixed(1)}" height="8" fill="${key === "active" ? "#9945FF" : COLOR[key]}"/>` : "";
    at += width;
    return part;
  }).join("");

  const names = shown.map((p, i) => {
    const x = 48 + (i % COLS) * 280, y = 322 + Math.floor(i / COLS) * 50;
    const top = KINDS.find((k) => p[k]);
    const name = p.github.length > 25 ? p.github.slice(0, 24) + "…" : p.github;
    return `<circle cx="${x + 5}" cy="${y - 6}" r="5" fill="${COLOR[top]}"/>` +
      mono(x + 20, y, 16, "#fafafa", "@" + name, 'font-weight="600"') +
      text(x + 20, y + 19, 14, "#a1a1aa", KINDS.filter((k) => p[k]).map((k) => p[k] + " " + WORD[k]).join(" · "));
  });
  if (people.length > shown.length) {
    const i = shown.length;
    names.push(mono(48 + (i % COLS) * 280 + 20, 322 + Math.floor(i / COLS) * 50, 16, "#c4a1ff", `+${people.length - shown.length} more`));
  }
  if (!people.length) names.push(text(48, 322, 16, "#a1a1aa", "No slot has been taken yet."));

  const pill = live
    ? '<circle cx="1072" cy="60" r="5" fill="#14F195"><animate attributeName="opacity" values="1;.35;1" dur="2s" repeatCount="2"/></circle>' +
      mono(1086, 65, 14, "#14F195", "LIVE", 'font-weight="700" letter-spacing="1"')
    : '<circle cx="1064" cy="60" r="5" fill="#fbbf24"/>' + mono(1078, 65, 14, "#fbbf24", "CACHED", 'font-weight="700"');
  const summary = `${totals.slots} slots: ${totals.open_slots} open, ${totals.active_slots} active, ${totals.accepted_slots} accepted and not yet paid, ` +
    `${totals.paid_slots} paid. ${people.length} contributors: ${people.map((p) => p.github).join(", ")}.`;

  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 ${height}" width="1200" height="${height}" role="img" aria-labelledby="t d">` +
    `<title id="t">Crust live bounty board</title><desc id="d">${esc(summary)}</desc><defs>` +
    '<linearGradient id="g" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="54"><stop offset="0" stop-color="#9945FF"/><stop offset="1" stop-color="#14F195"/></linearGradient>' +
    '<radialGradient id="p" cx="0" cy="1" r=".7"><stop offset="0" stop-color="#9945FF" stop-opacity=".28"/><stop offset="1" stop-color="#9945FF" stop-opacity="0"/></radialGradient>' +
    '<radialGradient id="n" cx="1" cy="0" r=".5"><stop offset="0" stop-color="#14F195" stop-opacity=".12"/><stop offset="1" stop-color="#14F195" stop-opacity="0"/></radialGradient>' +
    '<clipPath id="c"><rect x="48" y="236" width="1104" height="8" rx="4"/></clipPath></defs>' +
    `<rect x=".5" y=".5" width="1199" height="${height - 1}" rx="16" fill="#000" stroke="#27272a"/>` +
    `<rect width="1200" height="${height}" rx="16" fill="url(#p)"/><rect width="1200" height="${height}" rx="16" fill="url(#n)"/>` +
    '<g transform="translate(48 40) scale(.72)" fill="url(#g)"><path d="M0 14L14 0H34L48 14Z"/><path d="M0 34L14 20H34L48 34Z"/><path d="M0 54L14 40H34L48 54Z"/></g>' +
    text(100, 70, 30, "#fafafa", "Crust bounties", 'font-weight="700" letter-spacing="-.8"') +
    mono(330, 69, 16, "#a1a1aa", `${totals.slots} slots · ${totals.total_sol.toFixed(2)} SOL`) +
    `<rect x="1046" y="44" width="106" height="32" rx="16" fill="#09090b" stroke="#3f3f46"/>${pill}${kpis}` +
    `<g clip-path="url(#c)"><rect x="48" y="236" width="1104" height="8" fill="#27272a"/>${bar}</g>` +
    (live ? '<rect x="48" y="236" width="28" height="8" rx="4" fill="#fff" opacity=".45"><animate attributeName="x" from="48" to="1124" dur="2s" repeatCount="2" fill="remove"/></rect>' : "") +
    mono(48, 284, 13, "#a1a1aa", `CONTRIBUTORS · ${people.length}`, 'font-weight="600" letter-spacing=".6"') +
    names.join("") +
    mono(48, height - 22, 13, "#a1a1aa", `Ledger ${utc(ledger.updated_at)} · checked ${utc(lastSync)}`) +
    mono(1152, height - 22, 13, "#c4a1ff", "bounty.crust.trade/contribute", 'text-anchor="end"') + "</svg>";
}
