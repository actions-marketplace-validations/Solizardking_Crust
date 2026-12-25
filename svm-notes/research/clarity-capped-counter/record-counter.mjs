// Random calls to fresh copies of the counter, recorded on the official VM.
// Copy this file into lean-clarity's harness/ folder, and run it from that repository's root.
// usage: node harness/record-counter.mjs <capped-counter.clar> <seed> <counters> <calls for each> <out.json>
import { record, MAX, u } from "./vm.mjs";

const [file, seed, counters, calls, out] = process.argv.slice(2);
const U64 = 2n ** 64n - 1n;
const names = Array.from({ length: Number(counters) }, (_, i) => `counter-${i}`);
const { dep, users, trace, id, sim, pick, upTo, deploy, call, enterEpoch, save } = await record("counter", seed, { [names[0]]: ["save"] });
for (const name of names) deploy(name, file);
enterEpoch();
trace.people = [dep, ...users];
for (const name of names)
  for (let i = 0; i < Number(calls); i++) {
    const left = 100n - BigInt(sim.getDataVar(id(name), "saved").value);
    // mostly near the edges: nothing, all that is left, one more, and the ends of 64 and 128 bits
    call(name, "save", [u(pick([0n, 1n, upTo(9n), upTo(9n), upTo(100n), left, left + 1n, U64 - 1n, U64, U64 + 1n, MAX]))], pick([dep, ...users]));
  }
save(out);
