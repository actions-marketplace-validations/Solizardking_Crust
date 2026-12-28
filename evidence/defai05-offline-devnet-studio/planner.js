/*
 * DEFAI-05 offline planner. Dependency-free UMD so the exact same functions
 * run in a local browser tab and under Node's built-in test runner.
 * This module contains no network, wallet, signing or transaction APIs.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.CrustDefai05 = api;
})(typeof globalThis === 'object' ? globalThis : this, function () {
  'use strict';

  const U64_MAX = (1n << 64n) - 1n;
  const MAX_ACTIONS = 64;

  const LOCK = Object.freeze({
    schema: 'crust/defai05-cluster-lock/v1',
    profile: 'devnet-offline-reference',
    cluster: 'devnet',
    clusterTag: 1,
    genesisHash: 'GH7ome3EiwEr7tu9JuTh2dpYWBJK3z69Xm1ZE3MEE6JC',
    genesisHashWord0: '16357156271184177308',
    genesisHashWord1: '17799567807617072797',
    genesisHashWord2: '8697129568610803747',
    genesisHashWord3: '2633138957773031665',
    genesisHashEvidence: 'official-getGenesisHash-example-response-not-live-verified',
    genesisHashSource: 'https://solana.com/docs/rpc/http/getgenesishash',
    stakeProgramId: 'Stake11111111111111111111111111111111111111',
    stakeProgramIdEvidence: 'official-solana-builtin-program-reference',
    stakeProgramIdSource: 'https://github.com/solana-program/stake/blob/main/README.md',
    liveClusterCheckPerformed: false,
    allowMainnet: false,
    allowTestnet: false,
    allowUnknownCluster: false,
    signingEnabled: false,
    broadcastEnabled: false,
    liveFundsAllowed: false,
    resetNotice: 'Solana Devnet can reset. This offline documentation reference is not proof of the current live genesis hash. A mismatch must be refused; do not silently update this lock.',
    policy: 'Planning metadata only. The lock is fixed in the client and checked again at export. The app does not contact an RPC endpoint.'
  });

  const WALLET = Object.freeze({
    schema: 'crust/defai05-synthetic-wallet/v1',
    fixtureId: 1,
    label: 'Synthetic test wallet — not a Solana address',
    status: 'disconnected',
    publicKey: null,
    signer: false,
    credentialsPresent: false,
    canSign: false,
    canBroadcast: false,
    note: 'A UI boundary fixture only. It has no address, private key, seed phrase, wallet adapter or connection capability.'
  });

  const FEE_FIXTURE = Object.freeze({
    schema: 'crust/defai05-offline-fee-fixture/v1',
    sourceId: 'synthetic-fee-fixture-v1',
    cluster: 'devnet',
    kind: 'illustrative-local-test-data-not-a-live-quote',
    feeLamportsPerPlannedAction: '5000',
    rentExemption: Object.freeze({
      status: 'not-modelled',
      includedInFee: false,
      lamports: null
    }),
    networkFetchPerformed: false,
    note: 'The fee is a fixed synthetic value used to exercise preview and fee-cap guards. It is not a current Solana fee quote and excludes account rent, stake-account funding and any other required balance.'
  });

  const ACTIONS = Object.freeze({
    stake: Object.freeze({
      code: 1,
      label: 'Stake',
      meaning: 'Record an intended amount for a hypothetical stake account. No account is created.'
    }),
    delegate: Object.freeze({
      code: 2,
      label: 'Delegate',
      meaning: 'Record an intended validator association. No validator or vote account is read.'
    }),
    deactivate: Object.freeze({
      code: 3,
      label: 'Deactivate',
      meaning: 'Record an intended deactivation. No epoch or activation state is queried.'
    }),
    withdraw: Object.freeze({
      code: 4,
      label: 'Withdraw',
      meaning: 'Record an intended withdrawal amount. No balance or rent is queried.'
    })
  });

  function fail(message) {
    throw new Error(message);
  }

  function u64(value, label, allowZero) {
    if (typeof value !== 'string' || !/^(0|[1-9][0-9]*)$/.test(value)) {
      fail(label + ' must be a canonical decimal string in lamports.');
    }
    const parsed = BigInt(value);
    if (parsed > U64_MAX || (!allowZero && parsed === 0n)) {
      fail(label + ' is outside the permitted u64 range.');
    }
    return parsed;
  }

  function checkedAdd(left, right, label) {
    const sum = left + right;
    if (sum > U64_MAX) fail(label + ' overflows u64.');
    return sum;
  }

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function utf8Base64(value) {
    if (typeof TextEncoder !== 'function' || typeof btoa !== 'function') {
      fail('This runtime does not support UTF-8 Base64 encoding.');
    }
    const bytes = new TextEncoder().encode(value);
    let binary = '';
    const chunkSize = 0x8000;
    for (let offset = 0; offset < bytes.length; offset += chunkSize) {
      const chunk = bytes.subarray(offset, Math.min(offset + chunkSize, bytes.length));
      binary += String.fromCharCode(...chunk);
    }
    return btoa(binary);
  }

  function assertExactKeys(value, expected, label) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) fail(label + ' must be an object.');
    const actual = Object.keys(value).sort();
    const wanted = expected.slice().sort();
    if (actual.length !== wanted.length || actual.some((key, index) => key !== wanted[index])) {
      fail(label + ' contains missing or unexpected fields.');
    }
  }

  function assertClusterLock(candidate, cluster) {
    if (cluster !== LOCK.cluster) {
      fail('Only the locked Devnet planning profile is accepted; other clusters are refused.');
    }
    if (!candidate || candidate.schema !== LOCK.schema ||
        candidate.profile !== LOCK.profile || candidate.cluster !== LOCK.cluster ||
        candidate.clusterTag !== LOCK.clusterTag ||
        candidate.genesisHash !== LOCK.genesisHash ||
        candidate.genesisHashWord0 !== LOCK.genesisHashWord0 ||
        candidate.genesisHashWord1 !== LOCK.genesisHashWord1 ||
        candidate.genesisHashWord2 !== LOCK.genesisHashWord2 ||
        candidate.genesisHashWord3 !== LOCK.genesisHashWord3 ||
        candidate.stakeProgramId !== LOCK.stakeProgramId ||
        candidate.genesisHashEvidence !== LOCK.genesisHashEvidence ||
        candidate.stakeProgramIdEvidence !== LOCK.stakeProgramIdEvidence ||
        candidate.liveClusterCheckPerformed !== false ||
        candidate.allowMainnet !== false || candidate.allowTestnet !== false ||
        candidate.allowUnknownCluster !== false || candidate.signingEnabled !== false ||
        candidate.broadcastEnabled !== false || candidate.liveFundsAllowed !== false) {
      fail('Cluster lock mismatch or unsafe cluster profile. Refusing to continue.');
    }
    assertExactKeys(candidate, Object.keys(LOCK), 'Cluster lock');
  }

  function validateClusterLockFile(candidate) {
    assertClusterLock(candidate, LOCK.cluster);
    return true;
  }

  function assertWalletFixture(candidate) {
    if (!candidate || candidate.schema !== WALLET.schema || candidate.fixtureId !== WALLET.fixtureId || candidate.label !== WALLET.label ||
        candidate.publicKey !== null || candidate.signer !== false ||
        candidate.credentialsPresent !== false || candidate.canSign !== false ||
        candidate.canBroadcast !== false || candidate.status !== WALLET.status || candidate.note !== WALLET.note) {
      fail('Only the disconnected synthetic wallet fixture is allowed.');
    }
    assertExactKeys(candidate, Object.keys(WALLET), 'Synthetic wallet fixture');
  }

  function createDraft(options) {
    const opts = options || {};
    const cluster = opts.cluster === undefined ? LOCK.cluster : opts.cluster;
    const candidateLock = opts.clusterLock === undefined ? LOCK : opts.clusterLock;
    const candidateWallet = opts.walletFixture === undefined ? WALLET : opts.walletFixture;
    assertClusterLock(candidateLock, cluster);
    assertWalletFixture(candidateWallet);

    const maxTotal = u64(opts.maxTotalLamports === undefined ? '1000000000' : opts.maxTotalLamports, 'Maximum plan amount', false);
    const maxFees = u64(opts.maxFeeLamports === undefined ? '500000' : opts.maxFeeLamports, 'Maximum fee budget', false);

    const plan = {
      schema: 'crust/defai05-human-controlled-plan/v1',
      status: 'draft',
      clusterLock: clone(LOCK),
      wallet: clone(WALLET),
      limits: {
        maxTotalLamports: maxTotal.toString(),
        maxFeeLamports: maxFees.toString(),
        maxActions: MAX_ACTIONS
      },
      actions: [],
      totals: {
        amountLamports: '0',
        feeLamports: '0',
        previewFeeLamports: '0'
      },
      previewAcknowledged: false,
      sealed: false,
      transactionBuilt: false,
      signed: false,
      broadcast: false
    };
    plan.crustTrace = makeTrace(plan);
    return plan;
  }

  function checkedAction(action, index, currentFee) {
    if (!action || !Object.prototype.hasOwnProperty.call(ACTIONS, action.type)) {
      fail('Unsupported action type.');
    }
    if (action.previewAcknowledged !== true) {
      fail('Review and acknowledge each action amount and fee before adding it.');
    }
    if (action.feeSource !== FEE_FIXTURE.sourceId) {
      fail('Unknown fee source. A fee without the pinned local fixture is refused.');
    }
    const amount = u64(action.amountLamports, 'Action amount', false);
    const fee = u64(action.feeLamports, 'Action fee', false);
    const previewedActionFee = u64(action.previewedActionFeeLamports, 'Previewed action fee', false);
    const previewedTotal = u64(action.previewedFeeTotalLamports, 'Previewed cumulative fee', false);
    if (fee !== BigInt(FEE_FIXTURE.feeLamportsPerPlannedAction)) {
      fail('Action fee does not match the pinned illustrative fee fixture.');
    }
    if (fee !== previewedActionFee) fail('Per-action fee preview mismatch.');
    const expectedTotal = checkedAdd(currentFee, fee, 'Cumulative preview fee');
    if (previewedTotal !== expectedTotal) fail('Cumulative fee preview mismatch.');
    return { amount, fee, previewedTotal, type: action.type, code: ACTIONS[action.type].code, index };
  }

  function assertPlan(plan, allowSealed) {
    if (!plan || plan.schema !== 'crust/defai05-human-controlled-plan/v1') fail('Unknown plan schema.');
    assertExactKeys(plan, ['schema', 'status', 'clusterLock', 'wallet', 'limits', 'actions', 'totals',
      'previewAcknowledged', 'sealed', 'transactionBuilt', 'signed', 'broadcast', 'crustTrace'], 'Plan');
    assertClusterLock(plan.clusterLock, LOCK.cluster);
    assertWalletFixture(plan.wallet);
    if (plan.transactionBuilt !== false || plan.signed !== false || plan.broadcast !== false) {
      fail('Unsafe execution state found in the plan.');
    }
    if (!Array.isArray(plan.actions) || plan.actions.length < 0 || plan.actions.length > MAX_ACTIONS) {
      fail('Action count is outside the permitted range.');
    }
    assertExactKeys(plan.limits, ['maxTotalLamports', 'maxFeeLamports', 'maxActions'], 'Plan limits');
    if (plan.limits.maxActions !== MAX_ACTIONS) fail('Plan action limit does not match the pinned model.');
    assertExactKeys(plan.totals, ['amountLamports', 'feeLamports', 'previewFeeLamports'], 'Plan totals');
    const maxTotal = u64(plan.limits && plan.limits.maxTotalLamports, 'Maximum plan amount', false);
    const maxFees = u64(plan.limits && plan.limits.maxFeeLamports, 'Maximum fee budget', false);
    let totalAmount = 0n;
    let totalFees = 0n;
    plan.actions.forEach((action, index) => {
      assertExactKeys(action, ['sequence', 'type', 'actionKind', 'amountLamports', 'feeLamports', 'feeSource',
        'previewedActionFeeLamports', 'previewedFeeTotalLamports', 'previewAcknowledged'], 'Plan action');
      if (action.sequence !== index + 1) fail('Action sequence is not contiguous.');
      const verified = checkedAction(action, index, totalFees);
      if (action.actionKind !== verified.code) fail('Action code does not match the selected action type.');
      totalAmount = checkedAdd(totalAmount, verified.amount, 'Total planned amount');
      totalFees = verified.previewedTotal;
    });
    if (totalAmount > maxTotal) fail('Total planned amount exceeds the configured cap.');
    if (totalFees > maxFees) fail('Total illustrative fees exceed the configured cap.');
    const savedAmount = u64(plan.totals && plan.totals.amountLamports, 'Saved total amount', true);
    const savedFees = u64(plan.totals && plan.totals.feeLamports, 'Saved total fee', true);
    const savedPreview = u64(plan.totals && plan.totals.previewFeeLamports, 'Saved preview fee', true);
    if (savedAmount !== totalAmount || savedFees !== totalFees || savedPreview !== totalFees) {
      fail('Plan totals have been changed or do not match the action list.');
    }
    if (plan.sealed === true) {
      if (allowSealed !== true || plan.status !== 'sealed-unsigned-plan' || plan.previewAcknowledged !== true) {
        fail('Unexpected sealed state.');
      }
    } else if (plan.sealed !== false || plan.status !== 'draft' || plan.previewAcknowledged !== false) {
      fail('Unexpected draft state.');
    }
    if (JSON.stringify(plan.crustTrace) !== JSON.stringify(makeTrace(plan))) {
      fail('Crust argument trace has been changed or does not match the actions.');
    }
    return { totalAmount, totalFees, maxTotal, maxFees };
  }

  function appendAction(plan, input) {
    assertPlan(plan, false);
    if (plan.sealed) fail('A sealed plan is immutable; start a new draft to make changes.');
    const action = input || {};
    const existingFee = BigInt(plan.totals.feeLamports);
    const nextFee = checkedAdd(existingFee, BigInt(action.feeLamports || '0'), 'Cumulative preview fee');
    const verified = checkedAction({
      ...action,
      previewedFeeTotalLamports: action.previewedFeeTotalLamports === undefined
        ? nextFee.toString() : action.previewedFeeTotalLamports
    }, plan.actions.length, existingFee);
    if (plan.actions.length >= MAX_ACTIONS) fail('The plan is limited to 64 actions.');

    const next = clone(plan);
    const totalAmount = checkedAdd(BigInt(plan.totals.amountLamports), verified.amount, 'Total planned amount');
    const totalFee = verified.previewedTotal;
    if (totalAmount > BigInt(plan.limits.maxTotalLamports)) fail('Total planned amount exceeds the configured cap.');
    if (totalFee > BigInt(plan.limits.maxFeeLamports)) fail('Total illustrative fees exceed the configured cap.');
    next.actions.push({
      sequence: next.actions.length + 1,
      type: verified.type,
      actionKind: verified.code,
      amountLamports: verified.amount.toString(),
      feeLamports: verified.fee.toString(),
      feeSource: FEE_FIXTURE.sourceId,
      previewedActionFeeLamports: verified.fee.toString(),
      previewedFeeTotalLamports: totalFee.toString(),
      previewAcknowledged: true
    });
    next.totals = {
      amountLamports: totalAmount.toString(),
      feeLamports: totalFee.toString(),
      previewFeeLamports: totalFee.toString()
    };
    next.crustTrace = makeTrace(next);
    return next;
  }

  function sealPlan(plan, acknowledgement) {
    const totals = assertPlan(plan, false);
    if (plan.actions.length === 0) fail('Add at least one action before sealing the plan.');
    if (!acknowledgement || acknowledgement.acknowledged !== true) {
      fail('Final human review acknowledgement is required.');
    }
    const seenFee = u64(acknowledgement.previewedFeeTotalLamports, 'Human-reviewed fee total', true);
    if (seenFee !== totals.totalFees) fail('The displayed fee total no longer matches the plan.');
    const next = clone(plan);
    next.previewAcknowledged = true;
    next.sealed = true;
    next.status = 'sealed-unsigned-plan';
    next.crustTrace = makeTrace(next);
    next.crustTrace.sealAcknowledged = 1;
    return next;
  }

  function makeTrace(plan) {
    let feeTotal = 0n;
    return {
      openPlan: {
        clusterTag: LOCK.clusterTag,
        genesisHashWord0: LOCK.genesisHashWord0,
        genesisHashWord1: LOCK.genesisHashWord1,
        genesisHashWord2: LOCK.genesisHashWord2,
        genesisHashWord3: LOCK.genesisHashWord3,
        stakeProgramId: LOCK.stakeProgramId,
        walletFixtureId: WALLET.fixtureId,
        maxTotalLamports: plan.limits.maxTotalLamports,
        maxFeeLamports: plan.limits.maxFeeLamports
      },
      appendActions: plan.actions.map((action) => {
        feeTotal += BigInt(action.feeLamports);
        return {
          clusterTag: LOCK.clusterTag,
          genesisHashWord0: LOCK.genesisHashWord0,
          genesisHashWord1: LOCK.genesisHashWord1,
          genesisHashWord2: LOCK.genesisHashWord2,
          genesisHashWord3: LOCK.genesisHashWord3,
          stakeProgramId: LOCK.stakeProgramId,
          walletFixtureId: WALLET.fixtureId,
          actionKind: action.actionKind,
          amountLamports: action.amountLamports,
          feeLamports: action.feeLamports,
          previewedActionFeeLamports: action.previewedActionFeeLamports,
          previewedFeeTotalLamports: feeTotal.toString(),
          previewAcknowledged: 1
        };
      }),
      sealAcknowledged: plan.sealed === true ? 1 : 0
    };
  }

  function draftWithTrace(plan) {
    const next = clone(plan);
    next.crustTrace = makeTrace(next);
    return next;
  }

  function exportPlan(plan) {
    const totals = assertPlan(plan, true);
    if (plan.sealed !== true || plan.previewAcknowledged !== true) {
      fail('Only a human-reviewed, sealed, unsigned plan can be exported.');
    }
    const payload = clone(plan);
    payload.crustTrace = makeTrace(payload);
    payload.crustTrace.sealAcknowledged = 1;
    payload.export = {
      format: 'JSON plan manifest plus Base64 of the same JSON only',
      transactionBuilt: false,
      signed: false,
      broadcast: false
    };
    payload.totals = {
      amountLamports: totals.totalAmount.toString(),
      feeLamports: totals.totalFees.toString(),
      previewFeeLamports: totals.totalFees.toString()
    };
    const json = JSON.stringify(payload, null, 2) + '\n';
    const base64 = utf8Base64(json);
    return { json, base64, fileName: 'defai05-unsigned-plan.json' };
  }

  function previewPlan(plan) {
    const totals = assertPlan(plan, plan.sealed === true);
    return {
      actionCount: plan.actions.length,
      actions: plan.actions.map((action) => ({
        sequence: action.sequence,
        type: action.type,
        label: ACTIONS[action.type].label,
        meaning: ACTIONS[action.type].meaning,
        amountLamports: action.amountLamports,
        feeLamports: action.feeLamports,
        feeSource: action.feeSource
      })),
      totalAmountLamports: totals.totalAmount.toString(),
      totalIllustrativeFeeLamports: totals.totalFees.toString(),
      rentIncluded: false,
      rentStatus: 'not-modelled'
    };
  }

  return Object.freeze({
    U64_MAX: U64_MAX.toString(),
    MAX_ACTIONS,
    LOCK,
    WALLET,
    FEE_FIXTURE,
    ACTIONS,
    validateClusterLockFile,
    createDraft,
    appendAction,
    sealPlan,
    exportPlan,
    previewPlan,
    assertPlan,
    draftWithTrace
  });
});
