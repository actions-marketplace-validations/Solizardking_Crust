# CTC1 SDK compatibility note

The proposed 96-byte layout is not the existing CTC1 wire ABI. The canonical classical ABI is [sdk/ctc1/abi.json](../sdk/ctc1/abi.json), pinned at the commit below.

| Field | Existing ABI offset | Suggested draft offset |
| --- | ---: | ---: |
| magic | 0 | 0 |
| mode + reserved | 4–7 | absent |
| mint | 8 | 36 |
| authority | 40 | 4 (owner) |
| balance | 72 | 68 |
| nonce | 80 | 76 |
| epoch | 88 | absent |
| trailing reserved | none | 84–95 |

Existing transfer instruction data includes amount, nonce and epoch. The draft omits epoch and the actual account authorization boundary. Merely having the correct data layout or proving arithmetic conservation is not authorization. Do not use the draft as an encoder, decoder, or compatible transfer module. Any incompatible layout needs a separate version and review.

The supplied design also uses features not supported by the current checked function grammar (structs, arrays, enum payloads, generic collections, imports, filesystem access, hashing primitives and theorem syntax). The C checker is for a restricted C11 subset, not a general Crust DSL runtime.

For offline research, use synthetic fixture expectations and the current [CTC1 client documentation](../sdk/ctc1/README.md) for the actual ABI. Keep proof results separate from fixture outcomes; a passing fixture never makes an invariant a theorem. Integer sums used for conservation must be mathematical-wide, not checked u64 sums. Preserve decimal strings for values beyond JSON's interoperable safe integer range.

No changes to the existing codec, wire format, authorization, mint, burn, transfer implementation, or network behavior are proposed.

ABI source pin: [fed75756102c441fec2a88189c1b88eb864ea6c7](https://github.com/Solizardking/Crust/blob/fed75756102c441fec2a88189c1b88eb864ea6c7/sdk/ctc1/abi.json).
