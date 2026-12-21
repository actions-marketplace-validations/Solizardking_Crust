import assert from "node:assert/strict";
import {decodeCell, encodeTransfer, transferInstruction} from "./generated.ts";

const [programId, source, destination, cellHex] = process.argv.slice(2);
const raw = Buffer.from(cellHex, "hex");
const padded = Buffer.concat([Buffer.from([0]), raw, Buffer.from([0])]);
const cell = decodeCell(padded.subarray(1,-1));
assert.equal(cell.balance, 100n);
assert.equal(cell.nonce, 0n);
assert.equal(cell.epoch, 1n);
assert.throws(() => decodeCell(raw.subarray(0,95)));
const malformed = Buffer.from(raw);
malformed[5] = 1;
assert.throws(() => decodeCell(malformed));
for (const amount of [0n,-1n,1n<<64n,1]) {
  assert.throws(() => encodeTransfer({amount,nonce:0n,epoch:1n}));
}
assert.equal(Buffer.from(encodeTransfer({amount:(1n<<64n)-1n,nonce:0n,epoch:1n})).readBigUInt64LE(), (1n<<64n)-1n);
assert.throws(() => transferInstruction(programId,source,source,{amount:30n,nonce:0n,epoch:1n}));
const ix = transferInstruction(programId,source,destination,{amount:30n,nonce:cell.nonce,epoch:cell.epoch});
console.log(JSON.stringify({...ix,data:Buffer.from(ix.data).toString("hex")}));
