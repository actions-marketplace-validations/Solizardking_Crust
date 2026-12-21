import {payoutInstruction} from "./generated.ts";
const [pid, src, dst, state, controller, token] = process.argv.slice(2);
const ix = payoutInstruction(pid, src, dst, state, controller, token,
  {amount:30n, nonce:0n, epoch:1n});
console.log(JSON.stringify({...ix, data:Buffer.from(ix.data).toString("hex")}));
