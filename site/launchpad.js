// A practice curve. It uses the program's exact whole-number arithmetic, and it never touches a wallet or a network.
const VS = 30000000000n, VT = 73000000000000n, SUPPLY = 1000000000000000n;
const TARGET = 85000000000n, MIGRATION = 6000000000n, LEAST = 100000000n;

export const start = () => ({sol: 0n, coins: SUPPLY, creator: 0n, protocol: 0n, held: 0n, spent: 0n, full: false});

const fees = (gross) => ({total: gross / 100n, creator: gross / 200n});

/** What `paid` lamports buy, and the curve afterwards; or a reason why not. */
export function buy(s, paid) {
  if (s.full) return {why: 'The curve is full. Trading moves to its pool.'};
  const fee = fees(paid), net = paid - fee.total;
  const out = net * (VT + s.coins) / (VS + s.sol + net);
  if (out <= 0n) return {why: 'Too small to buy a single unit.'};
  if (out >= s.coins) return {why: 'That would empty the curve, so the program refuses it.'};
  const next = {...s, sol: s.sol + net, coins: s.coins - out, creator: s.creator + fee.creator,
    protocol: s.protocol + fee.total - fee.creator, held: s.held + out, spent: s.spent + paid};
  if (next.sol >= TARGET) {
    const pooled = next.sol >= MIGRATION + LEAST ? (next.sol - MIGRATION) * (VT + next.coins) / (VS + next.sol) : 0n;
    if (pooled <= 0n || pooled > next.coins) return {why: 'The curve could not graduate after that, so the program refuses it.'};
    next.full = true;
  }
  return {out, fee: fee.total, next};
}

/** What `amount` token units sell for after the fee, and the curve afterwards; or a reason why not. */
export function sell(s, amount) {
  if (s.full) return {why: 'The curve is full. Trading moves to its pool.'};
  if (amount > s.held) return {why: 'You do not hold that many.'};
  const gross = (VS + s.sol) * amount / (VT + s.coins + amount), fee = fees(gross), pays = gross - fee.total;
  if (pays <= 0n) return {why: 'Too small to pay out a lamport.'};
  return {out: pays, fee: fee.total, next: {...s, sol: s.sol - gross, coins: s.coins + amount, creator: s.creator + fee.creator,
    protocol: s.protocol + fee.total - fee.creator, held: s.held - amount, spent: s.spent - pays}};
}

/** "1.25" with 9 decimals becomes 1250000000n. Null if it is not a plain positive number. */
export function units(text, decimals) {
  const m = /^(\d{1,12})(?:\.(\d*))?$/.exec(text.trim());
  if (!m || (m[2] || '').length > decimals) return null;
  return BigInt(m[1]) * 10n ** BigInt(decimals) + BigInt((m[2] || '').padEnd(decimals, '0') || 0);
}

export function show(value, decimals, places) {
  const sign = value < 0n ? '-' : '', v = value < 0n ? -value : value, one = 10n ** BigInt(decimals);
  const rest = (v % one).toString().padStart(decimals, '0').slice(0, places).replace(/0+$/, '');
  return sign + (v / one).toLocaleString('en-US') + (rest && '.' + rest);
}

if (typeof document !== 'undefined') {
  const $ = (id) => document.getElementById(id);
  let state = start(), side = 'buy';
  const sol = (v) => show(v, 9, 6) + ' SOL', tokens = (v) => show(v, 6, 2);
  // The curve: price against SOL raised. price = (VS + sol)^2 / k, so it is drawn from the same constants.
  const X = (s) => 8 + 384 * Number(s) / Number(TARGET), Y = (s) => 128 - 116 * ((30 + Number(s) / 1e9) ** 2 - 900) / (115 ** 2 - 900);
  const path = (to) => Array.from({length: 41}, (_, i) => { const s = Number(to) * i / 40; return `${i ? 'L' : 'M'}${X(s).toFixed(1)} ${Y(s).toFixed(1)}`; }).join('');
  $('line').setAttribute('d', path(TARGET));

  function draw() {
    const amount = units($('amount').value, side === 'buy' ? 9 : 6);
    const q = amount ? (side === 'buy' ? buy : sell)(state, amount) : {why: 'Enter a positive number.'};
    const at = state.sol > TARGET ? TARGET : state.sol;
    $('done').setAttribute('d', path(at));
    $('dot').setAttribute('cx', X(at)); $('dot').setAttribute('cy', Y(at));
    $('raised').textContent = `${show(state.sol, 9, 3)} of 85 SOL`;
    $('get').textContent = q.why ? '–' : side === 'buy' ? tokens(q.out) + ' tokens' : sol(q.out);
    $('fee').textContent = q.why ? '–' : sol(q.fee);
    $('held').textContent = tokens(state.held) + ' tokens';
    $('accrued').textContent = sol(state.creator) + ' each';
    $('note').textContent = q.why || (q.next.full ? 'This trade fills the curve, and it can graduate.' : 'The program would accept this trade.');
    $('go').disabled = !!q.why;
    $('go').textContent = side === 'buy' ? 'Practice buy' : 'Practice sell';
    $('unit').textContent = side === 'buy' ? 'You pay, in SOL' : 'You sell, in tokens';
    for (const b of document.querySelectorAll('.seg button')) b.setAttribute('aria-pressed', String(b.dataset.side === side));
    return q;
  }
  for (const b of document.querySelectorAll('.seg button')) b.addEventListener('click', () => {
    side = b.dataset.side;
    $('amount').value = side === 'buy' ? '1' : show(state.held, 6, 6).replace(/,/g, '');
    draw();
  });
  $('amount').addEventListener('input', draw);
  $('desk').addEventListener('submit', (e) => { e.preventDefault(); const q = draw(); if (!q.why) { state = q.next; draw(); } });
  $('reset').addEventListener('click', () => { state = start(); side = 'buy'; $('amount').value = '1'; draw(); });
  draw();
}
