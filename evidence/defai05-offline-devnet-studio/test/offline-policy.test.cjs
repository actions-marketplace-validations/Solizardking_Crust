const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');
const read = (name) => readFileSync(path.join(ROOT, name), 'utf8');

test('HTML loads only local assets and denies all browser connections by CSP', () => {
  const html = read('index.html');
  assert.match(html, /connect-src 'none'/);
  assert.match(html, /default-src 'none'/);
  assert.match(html, /script-src 'self'/);
  assert.match(html, /id="cluster-lock-file" type="file"/);
  assert.doesNotMatch(html, /<(?:script|link)[^>]+(?:src|href)=["']https?:/i);
  assert.doesNotMatch(html, /<iframe\b|<form\b/i);
});

test('application assets contain no RPC, wallet connection, signing or external network client', () => {
  const source = ['index.html', 'app.js', 'planner.js', 'styles.css'].map(read).join('\n');
  const forbidden = [
    /\bfetch\s*\(/i,
    /XMLHttpRequest/i,
    /\bWebSocket\b/i,
    /\bEventSource\b/i,
    /sendBeacon/i,
    /window\.solana/i,
    /signTransaction/i,
    /signAllTransactions/i,
    /sendRawTransaction/i,
    /sendTransaction/i,
    /api\.devnet\.solana\.com/i,
    /wallet-adapter/i,
    /localStorage|sessionStorage/i,
    /<script[^>]+https?:\/\//i,
    /@import\s+url\s*\(/i,
    /url\(\s*["']?https?:/i
  ];
  for (const pattern of forbidden) assert.doesNotMatch(source, pattern, 'forbidden surface: ' + pattern);
  assert.match(source, /file\.text\(\)/);
  assert.match(read('README.md'), /do not authenticate a person's identity/i);
  assert.match(read('LIMITATIONS.md'), /Human-review acknowledgements are not authenticated/i);
});

test('the offline fee fixture is explicit about rent omission and non-live pricing', () => {
  const fixture = JSON.parse(read('fee-fixture.json'));
  assert.deepEqual(fixture, require('../planner.js').FEE_FIXTURE);
  assert.equal(fixture.kind, 'illustrative-local-test-data-not-a-live-quote');
  assert.equal(fixture.networkFetchPerformed, false);
  assert.equal(fixture.rentExemption.status, 'not-modelled');
  assert.equal(fixture.rentExemption.includedInFee, false);
  assert.equal(fixture.rentExemption.lamports, null);
});

test('this contributed directory has an explicit Apache-2.0 REUSE attribution', () => {
  const reuse = readFileSync(path.resolve(ROOT, '..', '..', 'REUSE.toml'), 'utf8');
  assert.match(reuse, /path = "evidence\/defai05-offline-devnet-studio\/\*\*"/);
  const contributionSection = reuse.slice(reuse.indexOf('path = "evidence/defai05-offline-devnet-studio/**"'));
  assert.match(contributionSection, /SPDX-FileCopyrightText = "2026 wondxpt"/);
  assert.match(contributionSection, /SPDX-License-Identifier = "Apache-2.0"/);
});

test('Crust model exposes all three bounded, unsigned-only planning instructions', () => {
  const source = read('stake_plan.crust');
  assert.match(source, /instruction open_plan\s*\(/);
  assert.match(source, /instruction append_action\s*\(/);
  assert.match(source, /instruction seal_plan\s*\(/);
  assert.match(source, /genesis_hash_word_0: u64/);
  assert.match(source, /genesis_hash_word_3: u64/);
  assert.doesNotMatch(source, /genesis_hash:\s*key/);
  assert.doesNotMatch(source, /plan:\s*new\s+StakePlan/);
  assert.match(source, /require cluster_tag == 1/);
  assert.match(source, /require wallet_fixture_id == 1/);
  assert.match(source, /require plan\.sealed == 0/);
  assert.match(source, /require fee_lamports == previewed_action_fee_lamports/);
  assert.match(source, /require previewed_fee_total_lamports == plan\.fee_lamports \+ fee_lamports/);
  assert.match(source, /require amount_lamports <= plan\.max_total_lamports - plan\.total_lamports/);
  assert.match(source, /require fee_lamports <= plan\.max_fee_lamports - plan\.fee_lamports/);
});
