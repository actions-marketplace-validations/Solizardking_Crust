const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync, readdirSync, statSync } = require('node:fs');
const crypto = require('node:crypto');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');
const MANIFEST = path.join(ROOT, 'SHA256SUMS.txt');

function files(directory, prefix = '') {
  return readdirSync(directory).flatMap((name) => {
    const full = path.join(directory, name);
    const relative = prefix ? prefix + '/' + name : name;
    if (['SHA256SUMS.txt', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache'].includes(name) ||
        name.endsWith('.pyc') || name.endsWith('.pyo') || name.endsWith('.tmp') || name.endsWith('.lock')) return [];
    return statSync(full).isDirectory() ? files(full, relative) : [relative];
  });
}

test('SHA256SUMS covers every deliverable and every digest matches', () => {
  const rows = readFileSync(MANIFEST, 'utf8').trimEnd().split(/\r?\n/);
  const expected = new Map(rows.map((line) => {
    const match = /^([0-9a-f]{64})  (.+)$/.exec(line);
    assert.ok(match, 'manifest lines must use SHA-256 and a relative path');
    return [match[2], match[1]];
  }));
  const actual = files(ROOT).sort();
  assert.deepEqual([...expected.keys()].sort(), actual);
  for (const relative of actual) {
    const digest = crypto.createHash('sha256').update(readFileSync(path.join(ROOT, relative))).digest('hex');
    assert.equal(digest, expected.get(relative), 'digest must match ' + relative);
  }
});
