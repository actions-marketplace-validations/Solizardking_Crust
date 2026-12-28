// The owner explicitly controls each collection cohort; never infer opening from counts or dates.
export function claimWindow(env = process.env) {
  const ids = new Set((env.CLAIMS_ALLOWED_CONTRIBUTOR_IDS || "").split(",").map(x=>x.trim()).filter(x=>/^[1-9]\d*$/.test(x)));
  const universal = env.CLAIMS_UNIVERSAL_OPEN === "1";
  return { universal, allows: id => universal || (Number.isSafeInteger(id) && ids.has(String(id))), any: universal || ids.size > 0 };
}
