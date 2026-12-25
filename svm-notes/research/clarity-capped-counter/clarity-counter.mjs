import { Cl } from "@stacks/transactions";
import fs from "node:fs";
import { start } from "./sim.mjs";
const {sim,log} = await start();
sim.setEpoch("3.3");
const name = "capped-counter";
sim.deployContract(name, fs.readFileSync(process.argv[2], "utf8"), {clarityVersion:4}, sim.deployer);
const id = sim.deployer + "." + name;
const amounts = [0n,1n,39n,60n,1n,0n,18446744073709551615n,0n];
const rows = [];
for (const amount of amounts) {
 const result=sim.callPublicFn(id,"save",[Cl.uint(amount)],sim.deployer).result;
 const saved=sim.getDataVar(id,"saved");
 rows.push({amount:String(amount),ok:result.type==="ok",saved:String(saved.value)});
}
log(JSON.stringify(rows));
