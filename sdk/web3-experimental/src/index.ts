/**
 * Crust typed-codec adapter for `@solana/web3.js@4.0.0-experimental` (TransactionV2).
 *
 * Crust is the lean typed-codec layer; web3.js keeps Connection, TransactionV2, signing and RPC.
 * This file turns a Crust SDK `Instruction` (program id, ordered account metas, fixed-width data)
 * into the `TransactionInstruction` that `TransactionV2.add` accepts, and checks the pieces.
 * It holds no key, signs nothing and contacts no network.
 */
import { PublicKey, TransactionInstruction } from "@solana/web3.js";
import { addressBytes, type Instruction } from "../../typescript/src/index.ts";

export { readV2Transaction, v2Size, type V2Transaction, type V2Config } from "./v2wire.ts";

/** A Crust instruction as a web3.js instruction, ready for `TransactionV2.add`. */
export function toTransactionInstruction(ix: Instruction): TransactionInstruction {
  if (!(ix.data instanceof Uint8Array)) throw new Error("instruction data must be a Uint8Array");
  if (ix.data.length < 8) throw new Error("a Crust instruction starts with an 8-byte discriminator");
  const keys = ix.accounts.map((a) => {
    if (typeof a.signer !== "boolean" || typeof a.writable !== "boolean") throw new Error("account flags must be booleans");
    addressBytes(a.address);
    return { pubkey: new PublicKey(a.address), isSigner: a.signer, isWritable: a.writable };
  });
  return new TransactionInstruction({ programId: new PublicKey(ix.programId), keys, data: ix.data });
}

/** Size of one legacy or v0 transaction, in bytes, for the 1,232-byte packet limit comparison. */
export const PACKET_DATA_SIZE = 1232;
