const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const P = require('../planner.js');

const ROOT = path.resolve(__dirname, '..');

function action(type, amountLamports, overrides = {}) {
  const fee = overrides.feeLamports === undefined
    ? P.FEE_FIXTURE.feeLamportsPerPlannedAction
    : overrides.feeLamports;
  return {
    type,
    amountLamports,
    feeLamports: fee,
    feeSource: overrides.feeSource === undefined ? P.FEE_FIXTURE.sourceId : overrides.feeSource,
    previewedActionFeeLamports: overrides.previewedActionFeeLamports === undefined
      ? fee : overrides.previewedActionFeeLamports,
    previewedFeeTotalLamports: overrides.previewedFeeTotalLamports,
    previewAcknowledged: overrides.previewAcknowledged === undefined
      ? true : overrides.previewAcknowledged
  };
}

function add(plan, type, amountLamports, overrides) {
  return P.appendAction(plan, action(type, amountLamports, overrides));
}

function validSealedPlan() {
  let plan = P.createDraft();
  plan = add(plan, 'stake', '1000000');
  plan = add(plan, 'delegate', '500000');
  return P.sealPlan(plan, {
    acknowledged: true,
    previewedFeeTotalLamports: '10000'
  });
}

test('cluster lock matches the documented Devnet reference, but is not claimed as live-verified', () => {
  const lock = JSON.parse(readFileSync(path.join(ROOT, 'cluster-lock.json'), 'utf8'));
  assert.deepEqual(lock, P.LOCK);
  assert.equal(P.validateClusterLockFile(lock), true);
  assert.equal(lock.cluster, 'devnet');
  assert.equal(lock.genesisHash, P.LOCK.genesisHash);
  assert.deepEqual([
    lock.genesisHashWord0,
    lock.genesisHashWord1,
    lock.genesisHashWord2,
    lock.genesisHashWord3
  ], [
    '16357156271184177308',
    '17799567807617072797',
    '8697129568610803747',
    '2633138957773031665'
  ]);
  assert.equal(lock.stakeProgramId, P.LOCK.stakeProgramId);
  assert.equal(lock.liveClusterCheckPerformed, false);
  assert.equal(lock.allowMainnet, false);
  assert.equal(lock.allowTestnet, false);
  assert.equal(lock.allowUnknownCluster, false);

  const alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
  let decoded = 0n;
  for (const character of lock.genesisHash) decoded = decoded * 58n + BigInt(alphabet.indexOf(character));
  const bytes = Buffer.from(decoded.toString(16).padStart(64, '0'), 'hex');
  const words = Array.from({ length: 4 }, (_, index) => BigInt('0x' + bytes.subarray(index * 8, index * 8 + 8).toString('hex')).toString());
  assert.deepEqual(words, [lock.genesisHashWord0, lock.genesisHashWord1, lock.genesisHashWord2, lock.genesisHashWord3]);
});

test('only the exact pinned Devnet profile is accepted', () => {
  assert.equal(P.createDraft().clusterLock.cluster, 'devnet');
  for (const cluster of ['mainnet', 'mainnet-beta', 'testnet', 'localnet', 'unknown', '']) {
    assert.throws(() => P.createDraft({ cluster }), /Only the locked Devnet/);
  }
  assert.throws(() => P.createDraft({ clusterLock: { ...P.LOCK, genesisHash: 'wrong' } }), /Cluster lock mismatch/);
  assert.throws(() => P.createDraft({ clusterLock: { ...P.LOCK, genesisHashWord2: '1' } }), /Cluster lock mismatch/);
  assert.throws(() => P.createDraft({ clusterLock: { ...P.LOCK, stakeProgramId: 'wrong' } }), /Cluster lock mismatch/);
  assert.throws(() => P.createDraft({ clusterLock: { ...P.LOCK, liveClusterCheckPerformed: true } }), /Cluster lock mismatch/);
  assert.throws(() => P.validateClusterLockFile({ ...P.LOCK, extra: 'unexpected' }), /missing or unexpected fields/);
});

test('wallet boundary is synthetic, disconnected and contains no usable address or credentials', () => {
  const fixture = JSON.parse(readFileSync(path.join(ROOT, 'wallet-fixture.json'), 'utf8'));
  assert.deepEqual(fixture, P.WALLET);
  assert.equal(fixture.fixtureId, P.WALLET.fixtureId);
  assert.equal(fixture.publicKey, null);
  assert.equal(fixture.signer, false);
  assert.equal(fixture.credentialsPresent, false);
  assert.equal(fixture.canSign, false);
  assert.equal(fixture.canBroadcast, false);
  assert.throws(() => P.createDraft({ walletFixture: { ...P.WALLET, publicKey: 'not-null' } }), /synthetic wallet/);
  assert.throws(() => P.createDraft({ walletFixture: { ...P.WALLET, canSign: true } }), /synthetic wallet/);
});

test('stake and delegate actions produce correct integer totals and Crust argument trace', () => {
  let plan = P.createDraft();
  plan = add(plan, 'stake', '1000000');
  plan = add(plan, 'delegate', '500000');
  const preview = P.previewPlan(plan);
  assert.equal(preview.actionCount, 2);
  assert.equal(preview.totalAmountLamports, '1500000');
  assert.equal(preview.totalIllustrativeFeeLamports, '10000');
  assert.equal(preview.rentIncluded, false);
  assert.deepEqual(plan.actions.map((a) => a.actionKind), [1, 2]);
  assert.match(preview.actions[0].meaning, /hypothetical stake account/);
  assert.match(preview.actions[1].meaning, /validator association/);
  assert.equal(plan.crustTrace.openPlan.clusterTag, 1);
  assert.deepEqual([
    plan.crustTrace.openPlan.genesisHashWord0,
    plan.crustTrace.openPlan.genesisHashWord1,
    plan.crustTrace.openPlan.genesisHashWord2,
    plan.crustTrace.openPlan.genesisHashWord3
  ], [P.LOCK.genesisHashWord0, P.LOCK.genesisHashWord1, P.LOCK.genesisHashWord2, P.LOCK.genesisHashWord3]);
  assert.equal(plan.crustTrace.openPlan.stakeProgramId, P.LOCK.stakeProgramId);
  assert.equal(plan.crustTrace.appendActions[1].previewedActionFeeLamports, '5000');
  assert.equal(plan.crustTrace.appendActions[1].previewedFeeTotalLamports, '10000');
  assert.equal(plan.crustTrace.appendActions[1].previewAcknowledged, 1);
});

test('all four action kinds have stable Crust codes', () => {
  let plan = P.createDraft({ maxTotalLamports: '4000', maxFeeLamports: '20000' });
  for (const type of ['stake', 'delegate', 'deactivate', 'withdraw']) plan = add(plan, type, '1000');
  assert.deepEqual(plan.actions.map((a) => a.actionKind), [1, 2, 3, 4]);
  assert.ok(['stake', 'delegate', 'deactivate', 'withdraw'].every((name) => P.ACTIONS[name].meaning.length > 10));
  assert.equal(plan.totals.feeLamports, '20000');
});

test('action must be explicitly reviewed and have a known fee fixture', () => {
  const plan = P.createDraft();
  assert.throws(() => add(plan, 'stake', '1', { previewAcknowledged: false }), /Review and acknowledge/);
  assert.throws(() => add(plan, 'stake', '1', { feeSource: 'unknown-fee-source' }), /Unknown fee source/);
  assert.throws(() => add(plan, 'swap', '1'), /Unsupported action/);
});

test('per-action and cumulative fee preview mismatches are rejected', () => {
  const plan = P.createDraft();
  assert.throws(() => add(plan, 'stake', '1000', { previewedActionFeeLamports: '5001' }), /Per-action fee preview mismatch/);
  assert.throws(() => add(plan, 'stake', '1000', { previewedFeeTotalLamports: '5001' }), /Cumulative fee preview mismatch/);
});

test('amount and fee caps fail closed', () => {
  assert.throws(() => add(P.createDraft({ maxTotalLamports: '999', maxFeeLamports: '500000' }), 'stake', '1000'), /amount exceeds/);
  assert.throws(() => add(P.createDraft({ maxTotalLamports: '10000', maxFeeLamports: '4999' }), 'stake', '1000'), /fees exceed/);
});

test('lamports are canonical positive u64 decimal strings with checked accumulation', () => {
  for (const value of ['0', '00', '01', '-1', '+1', '1.5', '18446744073709551616', 12, null]) {
    assert.throws(() => add(P.createDraft(), 'stake', value), /canonical decimal string|u64 range/);
  }
  let plan = P.createDraft({
    maxTotalLamports: P.U64_MAX,
    maxFeeLamports: '10000'
  });
  plan = add(plan, 'stake', P.U64_MAX);
  assert.throws(() => add(plan, 'delegate', '1'), /overflows u64/);
});

test('action list is bounded to 64 and append stops at the limit', () => {
  let plan = P.createDraft({ maxTotalLamports: '1000', maxFeeLamports: '320000' });
  for (let i = 0; i < 64; i += 1) plan = add(plan, 'stake', '1');
  assert.equal(plan.actions.length, 64);
  assert.throws(() => add(plan, 'stake', '1'), /limited to 64 actions/);
});

test('sealing requires actions, final human acknowledgement and matching fee total', () => {
  assert.throws(() => P.sealPlan(P.createDraft(), {
    acknowledged: true, previewedFeeTotalLamports: '0'
  }), /Add at least one action/);
  const plan = add(P.createDraft(), 'stake', '1000');
  assert.throws(() => P.sealPlan(plan, {
    acknowledged: false, previewedFeeTotalLamports: '5000'
  }), /Final human review acknowledgement/);
  assert.throws(() => P.sealPlan(plan, {
    acknowledged: true, previewedFeeTotalLamports: '5001'
  }), /displayed fee total/);
  assert.equal(P.sealPlan(plan, {
    acknowledged: true, previewedFeeTotalLamports: '5000'
  }).sealed, true);
});

test('sealed plan cannot be appended to or exported before sealing', () => {
  const plan = add(P.createDraft(), 'stake', '1000');
  assert.throws(() => P.exportPlan(plan), /Unexpected draft state|Only a human-reviewed/);
  const sealed = P.sealPlan(plan, {
    acknowledged: true, previewedFeeTotalLamports: '5000'
  });
  assert.throws(() => add(sealed, 'delegate', '1000'), /Unexpected sealed state|immutable/);
});

test('tampered totals, cluster identity, action list and wallet boundary are refused', () => {
  const sealed = validSealedPlan();
  const totalTamper = JSON.parse(JSON.stringify(sealed));
  totalTamper.totals.feeLamports = '1';
  assert.throws(() => P.exportPlan(totalTamper), /changed or do not match/);

  const clusterTamper = JSON.parse(JSON.stringify(sealed));
  clusterTamper.clusterLock.genesisHash = 'different-genesis';
  assert.throws(() => P.exportPlan(clusterTamper), /Cluster lock mismatch/);

  const walletTamper = JSON.parse(JSON.stringify(sealed));
  walletTamper.wallet.publicKey = 'some-address';
  assert.throws(() => P.exportPlan(walletTamper), /synthetic wallet/);

  const actionCodeTamper = JSON.parse(JSON.stringify(sealed));
  actionCodeTamper.actions[0].actionKind = 4;
  actionCodeTamper.crustTrace.appendActions[0].actionKind = 4;
  assert.throws(() => P.exportPlan(actionCodeTamper), /Action code does not match/);

  const actionTamper = JSON.parse(JSON.stringify(sealed));
  actionTamper.actions[0].feeLamports = '1';
  assert.throws(() => P.exportPlan(actionTamper), /pinned illustrative fee fixture/);

  const traceTamper = JSON.parse(JSON.stringify(sealed));
  traceTamper.crustTrace.openPlan.maxFeeLamports = '1';
  assert.throws(() => P.exportPlan(traceTamper), /Crust argument trace/);

  const unknownField = JSON.parse(JSON.stringify(sealed));
  unknownField.unreviewedField = 'must not be copied to export';
  assert.throws(() => P.exportPlan(unknownField), /unexpected fields/);

  const walletExtra = JSON.parse(JSON.stringify(sealed));
  walletExtra.wallet.unexpected = 'must not be copied to export';
  assert.throws(() => P.exportPlan(walletExtra), /unexpected fields/);
});

test('export is deterministic JSON plus Base64 of that JSON, never transaction bytes', () => {
  const first = P.exportPlan(validSealedPlan());
  const second = P.exportPlan(validSealedPlan());
  assert.equal(first.json, second.json);
  assert.equal(first.base64, second.base64);
  assert.equal(Buffer.from(first.base64, 'base64').toString('utf8'), first.json);
  const data = JSON.parse(first.json);
  assert.equal(data.status, 'sealed-unsigned-plan');
  assert.equal(data.transactionBuilt, false);
  assert.equal(data.signed, false);
  assert.equal(data.broadcast, false);
  assert.equal(data.export.transactionBuilt, false);
  assert.equal(data.export.signed, false);
  assert.equal(data.export.broadcast, false);
  assert.equal(data.wallet.publicKey, null);
  assert.equal(data.wallet.credentialsPresent, false);
  assert.equal(data.crustTrace.sealAcknowledged, 1);
  for (const forbidden of ['secretKey', 'privateKey', 'signatureBytes', 'rawTransaction', 'transactionBytes']) {
    assert.equal(first.json.includes(forbidden), false, 'export must not contain ' + forbidden);
  }
});
