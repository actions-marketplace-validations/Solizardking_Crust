const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const crypto = require('node:crypto');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');
const read = (file) => readFileSync(path.join(ROOT, file));
const sha256 = (data) => crypto.createHash('sha256').update(data).digest('hex');

test('LiteSVM refusal replay is tied to current source and proved ELF', () => {
  const report = JSON.parse(read('refusal-replay.json'));
  const proof = JSON.parse(readFileSync(path.join(ROOT, 'proof-build', 'defai05_stake_plan.proof.json'), 'utf8'));
  assert.equal(report.schema, 'crust/defai05-litesvm-replay/v1');
  assert.equal(report.source_sha256, sha256(read('stake_plan.crust')));
  assert.equal(report.source_sha256, proof.source_sha256);
  assert.equal(report.elf_sha256, sha256(read('proof-build/defai05_stake_plan.so')));
  assert.equal(report.elf_sha256, proof.elf_sha256);
  assert.equal(report.proof_status, 'proved');
  assert.equal(report.proof_rules_all_proved, true);
});

test('all rejected LiteSVM instructions roll back the synthetic account bytes', () => {
  const report = JSON.parse(read('refusal-replay.json'));
  const rejected = report.cases.filter((item) => item.verdict === 'rejected');
  assert.ok(rejected.length >= 10);
  assert.ok(rejected.every((item) => item.account_bytes_unchanged_on_rejection === true));
  assert.ok(rejected.every((item) => item.error_code !== null));
});

test('LiteSVM replay used no cryptographic signatures or live network', () => {
  const report = JSON.parse(read('refusal-replay.json'));
  assert.match(report.scope, /no RPC; no devnet; no live account; no network broadcast/);
  assert.equal(report.signature_verification_enabled, false);
  assert.equal(report.signature_generation_performed, false);
  assert.equal(report.real_keypair_created, false);
  assert.equal(report.zeroed_placeholder_signatures_only, true);
  assert.ok(report.limitations.some((text) => /signature verification is disabled/.test(text)));
});
