const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const crypto = require('node:crypto');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');
const BUILD = path.join(ROOT, 'proof-build');
const read = (file) => readFileSync(path.join(ROOT, file));
const sha256 = (bytes) => crypto.createHash('sha256').update(bytes).digest('hex');

test('committed Crust program proof is current, complete and tied to the exact source and ELF bytes', () => {
  const source = read('stake_plan.crust');
  const proof = JSON.parse(readFileSync(path.join(BUILD, 'defai05_stake_plan.proof.json'), 'utf8'));
  const elf = readFileSync(path.join(BUILD, 'defai05_stake_plan.so'));
  assert.equal(proof.schema, 'crust/program-proof/v1');
  assert.equal(proof.program, 'defai05_stake_plan');
  assert.equal(proof.status, 'proved');
  assert.equal(proof.source_sha256, sha256(source));
  assert.equal(proof.elf_sha256, sha256(elf));
  assert.equal(proof.elf_bytes, elf.length);
  assert.ok(proof.rules.length >= 30);
  assert.ok(proof.rules.every((rule) => rule.status === 'proved'));
  assert.equal(proof.bytes.status, 'proved');
  assert.ok(proof.toolchain.crust);
  assert.equal(proof.toolchain.z3, '5.5.0');
});

test('IDL names the plan account and only the plan lifecycle instructions', () => {
  const idl = JSON.parse(readFileSync(path.join(BUILD, 'defai05_stake_plan.idl.json'), 'utf8'));
  const names = idl.instructions.map((instruction) => instruction.name);
  assert.deepEqual(names, ['open_plan', 'append_action', 'seal_plan']);
  assert.ok(idl.accounts.some((account) => account.name === 'StakePlan'));
  const serialized = JSON.stringify(idl);
  const genesisArgs = idl.instructions.find((instruction) => instruction.name === 'open_plan').args
    .filter((arg) => arg.name.startsWith('genesis_hash_word_'));
  assert.equal(genesisArgs.length, 4);
  assert.ok(genesisArgs.every((arg) => arg.type === 'u64'));
  assert.ok(idl.instructions.every((instruction) => instruction.accounts.every((account) => account.signer !== true)));
  assert.equal(serialized.includes('"signer"'), false, 'IDL must not declare any signer account');
  const openAccount = idl.instructions.find((instruction) => instruction.name === 'open_plan').accounts[0];
  assert.notEqual(openAccount.writable, true, 'open_plan only validates the local fixture and must not request write access');
  assert.doesNotMatch(serialized, /sendTransaction|sendRawTransaction|signTransaction|transfer_checked/i);
});
