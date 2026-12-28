const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const Planner = require('../planner.js');

const ROOT = path.resolve(__dirname, '..');
const appSource = readFileSync(path.join(ROOT, 'app.js'), 'utf8');
const lockJson = readFileSync(path.join(ROOT, 'cluster-lock.json'), 'utf8');

class Element {
  constructor(id) {
    this.id = id;
    this.listeners = Object.create(null);
    this.children = [];
    this.className = '';
    this.classList = {
      values: new Set(),
      add: (value) => this.classList.values.add(value),
      remove: (value) => this.classList.values.delete(value),
      contains: (value) => this.classList.values.has(value)
    };
    if (id === 'builder' || id === 'export') this.classList.add('is-disabled');
    this.files = [];
    this.checked = false;
    this.disabled = false;
    this.value = '';
    this.textContent = '';
  }
  addEventListener(type, callback) {
    this.listeners[type] = callback;
  }
  async dispatch(type, event) {
    const callback = this.listeners[type];
    if (callback) return await callback(event || { target: this });
  }
  replaceChildren(...children) {
    this.children = [...children];
  }
  appendChild(child) {
    this.children.push(child);
    return child;
  }
  click() {
    this.clicked = true;
  }
  remove() {
    this.removed = true;
  }
}

function makeBrowser() {
  const elements = new Map();
  const get = (id) => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const document = {
    getElementById: get,
    createElement: (tag) => new Element(tag),
    body: get('body')
  };
  const urlCalls = { created: 0, revoked: 0 };
  const URLMock = {
    createObjectURL: () => { urlCalls.created += 1; return 'blob:local-only'; },
    revokeObjectURL: () => { urlCalls.revoked += 1; }
  };
  const context = {
    window: { CrustDefai05: Planner },
    document,
    URL: URLMock,
    Blob: class BlobMock { constructor(parts, options) { this.parts = parts; this.options = options; } },
    Intl,
    BigInt,
    JSON,
    TextEncoder,
    btoa,
    console
  };
  vm.runInNewContext(appSource, context, { filename: 'app.js' });
  return { get, urlCalls };
}

test('browser flow reads the local lock, creates a draft, reviews, seals and exports only JSON', async () => {
  const { get, urlCalls } = makeBrowser();
  assert.equal(get('create-plan').disabled, true, 'draft creation is disabled until a local lock file is verified');

  const file = { size: Buffer.byteLength(lockJson), text: async () => lockJson };
  await get('cluster-lock-file').dispatch('change', { target: { files: [file] } });
  assert.equal(get('cluster-lock-status').textContent, 'Lock file verified');
  assert.equal(get('create-plan').disabled, false);

  get('max-total').value = '2000000';
  get('max-fees').value = '10000';
  await get('create-plan').dispatch('click');
  assert.match(get('setup-message').textContent, /Offline draft created/);
  assert.equal(get('builder').classList.contains('is-disabled'), false);

  get('action-type').value = 'stake';
  get('action-amount').value = '1000000';
  get('action-reviewed').checked = true;
  await get('action-reviewed').dispatch('change');
  assert.equal(get('add-action').disabled, false);

  get('action-amount').value = '2000000';
  await get('action-amount').dispatch('input');
  assert.equal(get('action-reviewed').checked, false, 'changing the amount invalidates the previous review');
  assert.equal(get('add-action').disabled, true, 'a changed amount must be reviewed again');
  assert.match(get('action-message').textContent, /Review the amount/);

  get('action-amount').value = '1000000';
  await get('action-amount').dispatch('input');
  get('action-reviewed').checked = true;
  await get('action-reviewed').dispatch('change');
  get('action-type').value = 'delegate';
  await get('action-type').dispatch('change');
  assert.equal(get('action-reviewed').checked, false, 'changing the action invalidates the previous review');
  assert.equal(get('add-action').disabled, true, 'a changed action must be reviewed again');

  get('action-type').value = 'stake';
  await get('action-type').dispatch('change');
  get('action-reviewed').checked = true;
  await get('action-reviewed').dispatch('change');
  assert.equal(get('add-action').disabled, false);
  await get('add-action').dispatch('click');
  assert.match(get('action-message').textContent, /Action added/);
  assert.equal(get('total-amount').textContent, '1,000,000 lamports');
  assert.equal(get('total-fees').textContent, '5,000 lamports');
  assert.equal(get('action-rows').children.length, 1);
  assert.match(get('action-rows').children[0].children[1].textContent, /hypothetical stake account/);

  get('final-reviewed').checked = true;
  await get('final-reviewed').dispatch('change');
  assert.equal(get('seal-plan').disabled, false);
  await get('seal-plan').dispatch('click');
  assert.match(get('seal-message').textContent, /Plan sealed/);
  assert.equal(get('builder').classList.contains('is-disabled'), true);
  assert.equal(get('export').classList.contains('is-disabled'), false);

  const exportedText = get('json-output').value;
  const exported = JSON.parse(exportedText);
  assert.equal(exported.status, 'sealed-unsigned-plan');
  assert.equal(exported.signed, false);
  assert.equal(exported.broadcast, false);
  assert.equal(exported.transactionBuilt, false);
  assert.equal(Buffer.from(get('base64-output').value, 'base64').toString('utf8'), exportedText);

  get('action-reviewed').checked = true;
  get('action-amount').value = '10';
  await get('add-action').dispatch('click');
  assert.match(get('action-message').textContent, /plan is sealed/i);
  assert.equal(get('json-output').value, exportedText, 'post-seal interaction must not change the exported snapshot');

  await get('download-plan').dispatch('click');
  assert.equal(urlCalls.created, 1);
  assert.equal(urlCalls.revoked, 1);
  assert.match(get('export-message').textContent, /JSON manifest/);
});

test('browser flow refuses a mismatched local lock file and does not enable draft creation', async () => {
  const { get } = makeBrowser();
  const validFile = { size: Buffer.byteLength(lockJson), text: async () => lockJson };
  await get('cluster-lock-file').dispatch('change', { target: { files: [validFile] } });
  get('max-total').value = '1000000000';
  get('max-fees').value = '500000';
  await get('create-plan').dispatch('click');
  assert.equal(get('builder').classList.contains('is-disabled'), false, 'a verified lock allows a local draft');

  const wrongLock = JSON.parse(lockJson);
  wrongLock.genesisHash = 'tampered';
  const content = JSON.stringify(wrongLock);
  const file = { size: Buffer.byteLength(content), text: async () => content };
  await get('cluster-lock-file').dispatch('change', { target: { files: [file] } });
  assert.equal(get('create-plan').disabled, true);
  assert.equal(get('cluster-lock-status').textContent, 'Lock file required');
  assert.match(get('lock-message').textContent, /Cluster lock mismatch/);
  assert.equal(get('builder').classList.contains('is-disabled'), true, 'changing the lock invalidates the previous draft');
  assert.equal(get('export').classList.contains('is-disabled'), true);
  assert.equal(get('seal-plan').disabled, true);
  assert.equal(get('json-output').value, '');
});

test('browser flow refuses to create a draft if its handler is invoked without a verified lock', async () => {
  const { get } = makeBrowser();
  await get('create-plan').dispatch('click');
  assert.match(get('setup-message').textContent, /Load and verify/);
  assert.equal(get('builder').classList.contains('is-disabled'), true);
});
