const { mkdirSync, writeFileSync } = require('node:fs');
const path = require('node:path');
const P = require('../planner.js');

const output = path.resolve(__dirname, '..', 'fixtures');
mkdirSync(output, { recursive: true });
let plan = P.createDraft({
  maxTotalLamports: '2000000',
  maxFeeLamports: '10000'
});

plan = P.appendAction(plan, {
  type: 'stake',
  amountLamports: '1000000',
  feeLamports: P.FEE_FIXTURE.feeLamportsPerPlannedAction,
  feeSource: P.FEE_FIXTURE.sourceId,
  previewedActionFeeLamports: P.FEE_FIXTURE.feeLamportsPerPlannedAction,
  previewAcknowledged: true
});
plan = P.appendAction(plan, {
  type: 'delegate',
  amountLamports: '500000',
  feeLamports: P.FEE_FIXTURE.feeLamportsPerPlannedAction,
  feeSource: P.FEE_FIXTURE.sourceId,
  previewedActionFeeLamports: P.FEE_FIXTURE.feeLamportsPerPlannedAction,
  previewAcknowledged: true
});
plan = P.sealPlan(plan, {
  acknowledged: true,
  previewedFeeTotalLamports: '10000'
});

const exported = P.exportPlan(plan);
writeFileSync(path.join(output, 'example-plan.json'), exported.json, 'utf8');
writeFileSync(path.join(output, 'example-plan.base64.txt'), exported.base64 + '\n', 'ascii');
process.stdout.write('Wrote deterministic offline example plan and Base64 JSON fixture.\n');
