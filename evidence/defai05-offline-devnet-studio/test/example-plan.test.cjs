const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');
const jsonText = readFileSync(path.join(ROOT, 'fixtures', 'example-plan.json'), 'utf8');
const base64Text = readFileSync(path.join(ROOT, 'fixtures', 'example-plan.base64.txt'), 'utf8').trim();

test('checked-in example is a reproducible sealed unsigned plan, not transaction data', () => {
  const plan = JSON.parse(jsonText);
  assert.equal(plan.schema, 'crust/defai05-human-controlled-plan/v1');
  assert.equal(plan.status, 'sealed-unsigned-plan');
  assert.equal(plan.clusterLock.cluster, 'devnet');
  assert.equal(plan.wallet.publicKey, null);
  assert.equal(plan.actions.length, 2);
  assert.equal(plan.totals.amountLamports, '1500000');
  assert.equal(plan.totals.feeLamports, '10000');
  assert.equal(plan.transactionBuilt, false);
  assert.equal(plan.signed, false);
  assert.equal(plan.broadcast, false);
});

test('checked-in Base64 decodes to the exact example JSON bytes', () => {
  assert.equal(Buffer.from(base64Text, 'base64').toString('utf8'), jsonText);
});
