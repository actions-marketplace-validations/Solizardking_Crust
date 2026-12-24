"""Read-only farming education preview. No RPC, keys, transaction construction, or trade execution."""
from __future__ import annotations

PROVIDERS = {
    "raydium": {"name": "Raydium", "docs": "https://docs.raydium.io/user-flows/add-remove-liquidity", "kind": "LP staking and liquidity rewards"},
    "orca": {"name": "Orca", "docs": "https://docs.orca.so/liquidity/getting-started/beginner-guide", "kind": "Concentrated liquidity and pool rewards"},
}
MAX = 2**64 - 1
def tools():
    def tool(name, desc, props, required):
        return {"name": name, "description": desc, "inputSchema": {"type":"object","properties":props,"required":required,"additionalProperties":False},
                "annotations":{"readOnlyHint":True,"openWorldHint":False}}
    provider = {"type":"string","enum":list(PROVIDERS)}
    value = {"type":"string","pattern":"^(0|[1-9][0-9]{0,19})$","description":"Synthetic integer units, as a decimal string."}
    return [
        tool("crust_farm_discover","Browse supported provider documentation. Not a live farm or yield list.",{},[]),
        tool("crust_farm_permissions","Read a general permission-review checklist for a provider. No live account verification.",{"provider":provider},["provider"]),
        tool("crust_farm_evidence","Review scope and provenance of existing research receipts. Not a deployed farm proof.",{"provider":provider},["provider"]),
        tool("crust_farm_simulate","Hypothetical educational ledger deposit or withdrawal; no blockchain simulation, signing or execution.",
             {"position":value,"amount":value,"operation":{"type":"string","enum":["deposit","withdraw"]}},["position","amount","operation"]),
    ]
def _uint(value):
    if not isinstance(value,str) or not value.isascii() or not value.isdecimal() or len(value)>20 or (len(value)>1 and value[0]=="0"):
        raise ValueError("Use a canonical decimal string for synthetic units.")
    n=int(value)
    if n>MAX: raise ValueError("Synthetic amount exceeds u64.")
    return n
def call(name, args):
    if name == "crust_farm_discover":
        return {"mode":"documentation_only","providers":list(PROVIDERS.values()),"live_farms":None,
                "note":"No APR, TVL or live farm addresses were fetched."}
    if name in ("crust_farm_permissions","crust_farm_evidence"):
        provider=args.get("provider")
        if not isinstance(provider,str) or provider not in PROVIDERS: raise ValueError("Unsupported provider.")
        if name == "crust_farm_permissions":
            return {"mode":"manual_review_checklist","provider":PROVIDERS[provider],"onchain_status":"not_checked",
                    "review":["Verify the intended protocol and official documentation.","Review wallet-displayed accounts, requested permissions and token authorities.","Confirm withdrawal conditions, fee terms and changed balances.","If any permission or account identity is unclear, do not sign."],
                    "note":"No account-level assurances or permission grant."}
        evidence=[]
        if provider=="raydium":
            evidence.append({"kind":"bounded_executable_comparison","scope":"Exact-in quote arithmetic only, not farm deposits or withdrawals.",
                             "reference":"https://github.com/Solizardking/Crust/blob/0e9222a42f26ae54500a3a73c8edc658a73d5bab/docs/raydium-same-vm-benchmark.md"})
        return {"mode":"research_index","provider":PROVIDERS[provider],"farm_proof":"not_established","evidence":evidence,
                "note":"A benchmark or artifact digest is not a proof of farm safety."}
    if name=="crust_farm_simulate":
        before,amount=_uint(args["position"]),_uint(args["amount"])
        op=args["operation"]
        if op not in ("deposit","withdraw"): raise ValueError("Unsupported synthetic operation.")
        valid=amount>0 and (before+amount<=MAX if op=="deposit" else amount<=before)
        after=(before+amount if op=="deposit" else before-amount) if valid else before
        return {"mode":"fictional_integer_ledger","status":"accepted" if valid else "refused",
                "position_before":str(before),"position_after":str(after),"amount":str(amount),"operation":op,
                "fees_rewards_slippage":"not_modeled","network":None,"signed":False,"broadcast":False,
                "note":"Educational arithmetic only, not a quote, VM result or authorization."}
    raise ValueError("Unknown farming preview tool.")
