/**
 * A local stand-in for a v2-capable RPC, on 127.0.0.1 only. It answers the JSON-RPC calls that
 * web3.js makes in the TransactionV2 flow (getLatestBlockhash, simulateTransaction,
 * sendTransaction) by running the v2 bytes in LiteSVM through harness/vmlane.py.
 *
 * It is a test harness, not a validator: simulation does not check signatures, sending does
 * (Ed25519 only). LiteSVM runs legacy transactions, so the lane re-frames each v2 message.
 */
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { createHash } from "node:crypto";
import { createServer, type Server } from "node:http";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { readV2Transaction } from "../src/v2wire.ts";

export interface LaneAnswer { ok: boolean; error?: string; [k: string]: unknown }

export class Lane {
  private proc: ChildProcessWithoutNullStreams;
  private waiting: ((a: LaneAnswer) => void)[] = [];

  constructor(python = process.env.CRUST_PYTHON ?? "python3") {
    this.proc = spawn(python, [fileURLToPath(new URL("../harness/vmlane.py", import.meta.url))], { stdio: "pipe" });
    createInterface({ input: this.proc.stdout }).on("line", (line) => this.waiting.shift()?.(JSON.parse(line)));
  }

  call(req: Record<string, unknown>): Promise<LaneAnswer> {
    return new Promise((resolve) => { this.waiting.push(resolve); this.proc.stdin.write(JSON.stringify(req) + "\n"); });
  }

  close(): void { this.proc.stdin.end(); this.proc.kill(); }
}

export interface RpcLog { method: string; tx?: string; answer?: LaneAnswer }

export class LocalRpc {
  readonly lane = new Lane();
  readonly log: RpcLog[] = [];
  private server: Server;
  url = "";

  private constructor() {
    this.server = createServer((req, res) => {
      res.setHeader("connection", "close");
      let body = "";
      req.on("data", (c) => { body += c; });
      req.on("end", async () => {
        const j = JSON.parse(body);
        const reply = (result: unknown, error?: unknown) => {
          res.setHeader("content-type", "application/json");
          res.end(JSON.stringify(error ? { jsonrpc: "2.0", id: j.id, error } : { jsonrpc: "2.0", id: j.id, result }));
        };
        try {
          if (j.method === "getLatestBlockhash") {
            const a = await this.lane.call({ op: "blockhash" });
            this.log.push({ method: j.method });
            return reply({ context: { slot: 1 }, value: { blockhash: a.blockhash, lastValidBlockHeight: 1000 } });
          }
          if (j.method === "simulateTransaction" || j.method === "sendTransaction") {
            const tx: string = j.params[0];
            const opts = j.params[1] ?? {};
            if (opts.encoding !== undefined && opts.encoding !== "base64") return reply(null, { code: -32602, message: "only base64" });
            const simulate = j.method === "simulateTransaction";
            const a = await this.lane.call({ op: "exec", tx, sigverify: simulate ? opts.sigVerify === true : true, commit: !simulate });
            this.log.push({ method: j.method, tx, answer: a });
            if (a.error && a.unitsConsumed === undefined) return reply(null, { code: -32602, message: a.error });
            if (simulate) {
              return reply({ context: { slot: 1 }, value: {
                err: a.ok ? null : (a.code !== undefined && a.code !== null ? { InstructionError: [0, { Custom: a.code }] } : "failed"),
                logs: a.logs, accounts: null, unitsConsumed: a.unitsConsumed,
                loadedAccountsDataSize: a.loadedAccountsDataSize, returnData: null } });
            }
            if (!a.ok) return reply(null, { code: -32002, message: "Transaction simulation failed: " + a.error, data: { logs: a.logs } });
            // v2 transactions are identified by a message hash, not the first signature. This lane
            // returns a stand-in hex id (SHA-256 of the message), not the draft sRFC 19 BLAKE3 id.
            const msg = readV2Transaction(new Uint8Array(Buffer.from(tx, "base64"))).message;
            return reply(createHash("sha256").update(msg).digest("hex"));
          }
          if (j.method === "getVersion") return reply({ "solana-core": "local-lane" });
          return reply(null, { code: -32601, message: "method not found: " + j.method });
        } catch (e) {
          return reply(null, { code: -32603, message: String(e) });
        }
      });
    });
  }

  static async start(): Promise<LocalRpc> {
    const rpc = new LocalRpc();
    await new Promise<void>((r) => rpc.server.listen(0, "127.0.0.1", r));
    const addr = rpc.server.address();
    rpc.url = "http://127.0.0.1:" + (typeof addr === "object" && addr ? addr.port : 0);
    return rpc;
  }

  async close(): Promise<void> {
    this.lane.close();
    await new Promise<void>((r) => this.server.close(() => r()));
  }
}
