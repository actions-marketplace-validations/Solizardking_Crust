// Answers one-bin swaps with Meteora's own published client, for native/meteora_compare.py.
// usage: node native/meteora_reference.js DIR < cases
// DIR is a folder where this was run: npm install --ignore-scripts @meteora-ag/dlmm@1.9.17 bn.js@5
//
// Each input line is "x|y gross rate price bin_out"; each output line is "amount_in amount_out".
// It calls one pure function. It makes no connection and loads no key.
const { createRequire } = require("module");
const load = createRequire(require("path").resolve(process.argv[2], "package.json"));
const BN = load("bn.js");
const dlmm = load("@meteora-ag/dlmm");

const zero = new BN(0);
for (const line of require("fs").readFileSync(0, "utf8").trim().split("\n")) {
  const [side, gross, rate, price, out] = line.split(" ");
  // A base fee of zero and this volatility make Meteora's total fee rate exactly `rate`.
  const parameters = { baseFactor: 0, baseFeePowerFactor: 0, variableFeeControl: new BN(rate).muln(10), protocolShare: 0 };
  const volatility = { volatilityAccumulator: 100000 };
  if (!dlmm.getTotalFee(1, parameters, volatility).eq(BN.min(new BN(rate), dlmm.MAX_FEE_RATE))) throw Error("rate");
  const bin = { price: new BN(price), amountX: new BN(out), amountY: new BN(out), openOrderAmount: zero,
    processedOrderRemainingAmount: zero, limitOrderAskSide: 0 };
  const r = dlmm.swapExactInQuoteAtBin(bin, 1, parameters, volatility, new BN(gross), side === "x", false, true);
  console.log(`${r.amountIn} ${r.amountOut}`);
}
