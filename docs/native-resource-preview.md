# Native affine resource preview

Uses the normal Crust function grammar/parser with an opt-in scalar resource
subset that lowers into safe Rust. Resource constructor, moving and reading
are contextual calls; no explicit lifetime annotations are needed.

```crust
fn demo(flag: bool, amount: u64) -> u64 {
    let value = own_u64(amount);
    let result = if flag { read_u64(value) } else { read_u64(value) };
    let final_value = move_u64(value);
    read_u64(final_value)
}
```

`./crust ownership-native demo.crust --out demo.rs` generates a safe Rust
function; compile in a local Rust harness. Inferred resource types are checked
by the opt-in pass. Branch joins conservatively require matching availability.
Only scalar tail expressions and one function are admitted. The compiler
does not support escaping references, loops, cross-function inference,
general arithmetic, mutable loans, effect annotations, sBPF native resource
code generation or a machine-checked soundness theorem here. The native
backend uses Rust's checked ownership, not a new independent allocator.
Existing Crust compilation commands retain their existing semantics.
