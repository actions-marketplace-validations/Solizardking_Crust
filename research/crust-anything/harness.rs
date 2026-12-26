// CA-06 differential harness: runs the *original* Rust bodies, copied verbatim
// from the pinned rust-lang/regex tree (rust-lang/regex @ fde4946d...), on
// synthetic inputs. Offline, no network, no unsafe.
//
// Ten source bodies (one per generated .crust file) live in three modules
// named after the crate they come from:
//   regex_syntax    regex-syntax/src/ast/parse.rs:103                is_hex
//                   regex-syntax/src/lib.rs:262                      is_meta_character
//                   regex-syntax/src/lib.rs:305                      is_escapeable_character
//                   regex-syntax/src/lib.rs:378                      is_word_byte
//   regex_automata  regex-automata/src/nfa/thompson/backtrack.rs:1881 div_ceil
//                   regex-automata/src/util/interpolate.rs:323        is_valid_cap_letter
//   regex_lite      regex-lite/src/hir/mod.rs:45                     is_meta_character
//                   regex-lite/src/hir/mod.rs:71                     is_escapable_character
//                   regex-lite/src/hir/parse.rs:1377                 is_hex
//                   regex-lite/src/interpolate.rs:276                is_valid_cap_letter
//
// Default output: the 401-row benign table (committed as rust_out.txt).
// `--per-body`: one line per source body (compact fixture, committed as
// per_body_out.txt), so every generated .crust body is compared against its
// own Rust body. Line format:
//     <file>:<line> <fn> <inputset> <values>
// char133  inputs 0..=127 then 233 223 937 20013 128512; values = 133 chars 0/1
// byte128  inputs 0..=127;  values = 128 chars 0/1
// byte256  inputs 0..=255;  values = 256 chars 0/1
// divceil12 the 12 DIV_CEIL_PAIRS below; values = decimal results, comma-separated

mod regex_syntax {
    pub fn is_hex(c: char) -> bool {
        ('0' <= c && c <= '9') || ('a' <= c && c <= 'f') || ('A' <= c && c <= 'F')
    }

    pub fn is_meta_character(c: char) -> bool {
        match c {
            '\\' | '.' | '+' | '*' | '?' | '(' | ')' | '|' | '[' | ']' | '{'
            | '}' | '^' | '$' | '#' | '&' | '-' | '~' => true,
            _ => false,
        }
    }

    pub fn is_escapeable_character(c: char) -> bool {
        // Certainly escapable if it's a meta character.
        if is_meta_character(c) {
            return true;
        }
        // Any character that isn't ASCII is definitely not escapable. There's
        // no real need to allow things like \☃ right?
        if !c.is_ascii() {
            return false;
        }
        // Otherwise, we basically say that everything is escapable unless it's a
        // letter or digit. Things like \3 are either octal (when enabled) or an
        // error, and we should keep it that way. Otherwise, letters are reserved
        // for adding new syntax in a backwards compatible way.
        match c {
            '0'..='9' | 'A'..='Z' | 'a'..='z' => false,
            // While not currently supported, we keep these as not escapable to
            // give us some flexibility with respect to supporting the \< and
            // \> word boundary assertions in the future. By rejecting them as
            // escapable, \< and \> will result in a parse error. Thus, we can
            // turn them into something else in the future without it being a
            // backwards incompatible change.
            //
            // OK, now we support \< and \>, and we need to retain them as *not*
            // escapable here since the escape sequence is significant.
            '<' | '>' => false,
            _ => true,
        }
    }

    pub fn is_word_byte(c: u8) -> bool {
        match c {
            b'_' | b'0'..=b'9' | b'a'..=b'z' | b'A'..=b'Z' => true,
            _ => false,
        }
    }
}

mod regex_automata {
    pub fn div_ceil(lhs: usize, rhs: usize) -> usize {
        if lhs % rhs == 0 {
            lhs / rhs
        } else {
            (lhs / rhs) + 1
        }
    }

    pub fn is_valid_cap_letter(b: u8) -> bool {
        matches!(b, b'0'..=b'9' | b'a'..=b'z' | b'A'..=b'Z' | b'_')
    }
}

mod regex_lite {
    pub fn is_meta_character(c: char) -> bool {
        match c {
            '\\' | '.' | '+' | '*' | '?' | '(' | ')' | '|' | '[' | ']' | '{'
            | '}' | '^' | '$' | '#' | '&' | '-' | '~' => true,
            _ => false,
        }
    }

    pub fn is_escapable_character(c: char) -> bool {
        // Certainly escapable if it's a meta character.
        if is_meta_character(c) {
            return true;
        }
        // Any character that isn't ASCII is definitely not escapable. There's
        // no real need to allow things like \☃ right?
        if !c.is_ascii() {
            return false;
        }
        // Otherwise, we basically say that everything is escapable unless it's a
        // letter or digit. Things like \3 are either octal (when enabled) or an
        // error, and we should keep it that way. Otherwise, letters are reserved
        // for adding new syntax in a backwards compatible way.
        match c {
            '0'..='9' | 'A'..='Z' | 'a'..='z' => false,
            // While not currently supported, we keep these as not escapable to
            // give us some flexibility with respect to supporting the \< and
            // \> word boundary assertions in the future. By rejecting them as
            // escapable, \< and \> will result in a parse error. Thus, we can
            // turn them into something else in the future without it being a
            // backwards incompatible change.
            //
            // OK, now we support \< and \>, and we need to retain them as *not*
            // escapable here since the escape sequence is significant.
            '<' | '>' => false,
            _ => true,
        }
    }

    pub fn is_hex(c: char) -> bool {
        ('0' <= c && c <= '9') || ('a' <= c && c <= 'f') || ('A' <= c && c <= 'F')
    }

    pub fn is_valid_cap_letter(b: u8) -> bool {
        match b {
            b'0'..=b'9' | b'a'..=b'z' | b'A'..=b'Z' | b'_' => true,
            _ => false,
        }
    }
}

const NON_ASCII: [u32; 5] = [233, 223, 937, 20013, 128512];

const DIV_CEIL_PAIRS: [(usize, usize); 12] = [
    (0, 1), (1, 1), (9, 3), (10, 3), (11, 3), (12, 3), (13, 5),
    (100, 7), (255, 16), (1_000_000, 3), (usize::MAX - 1, 2), (usize::MAX, 1),
];

fn main() {
    if std::env::args().any(|a| a == "--per-body") {
        per_body();
    } else {
        benign_table();
    }
}

fn benign_table() {
    let mut out = String::new();
    for b in 0u32..=127 {
        let c = char::from_u32(b).unwrap();
        out.push_str(&format!("byte {} {} {} {} {}\n",
            b,
            regex_syntax::is_hex(c) as u8,
            regex_syntax::is_meta_character(c) as u8,
            regex_syntax::is_escapeable_character(c) as u8,
            regex_syntax::is_word_byte(b as u8) as u8,
        ));
    }
    for &cp in NON_ASCII.iter() {
        let c = char::from_u32(cp).unwrap();
        out.push_str(&format!("char {} {} {} {}\n",
            cp,
            regex_syntax::is_hex(c) as u8,
            regex_syntax::is_meta_character(c) as u8,
            regex_syntax::is_escapeable_character(c) as u8,
        ));
    }
    for &(a, b) in DIV_CEIL_PAIRS.iter() {
        out.push_str(&format!("div_ceil {} {} {}\n", a, b, regex_automata::div_ceil(a, b)));
    }
    for b in 0u16..=255 {
        out.push_str(&format!("cap {} {}\n", b, regex_automata::is_valid_cap_letter(b as u8) as u8));
    }
    print!("{}", out);
}

fn per_body() {
    println!("# CA-06 per-body fixture, from `harness.rs --per-body` (one line per source body).");
    println!("# <file>:<line> <fn> <inputset> <values>");
    println!("# char133 = inputs 0..=127 then 233 223 937 20013 128512, values are 133 chars of 0/1");
    println!("# byte128 = inputs 0..=127, values are 128 chars of 0/1");
    println!("# byte256 = inputs 0..=255, values are 256 chars of 0/1");
    println!("# divceil12 = the 12 DIV_CEIL_PAIRS in source order, values comma-separated");
    emit_char_body("regex-syntax/src/ast/parse.rs:103", "is_hex", regex_syntax::is_hex);
    emit_char_body("regex-syntax/src/lib.rs:262", "is_meta_character", regex_syntax::is_meta_character);
    emit_char_body("regex-syntax/src/lib.rs:305", "is_escapeable_character", regex_syntax::is_escapeable_character);
    emit_byte_body("regex-syntax/src/lib.rs:378", "is_word_byte", 127, regex_syntax::is_word_byte);
    let vals: Vec<String> = DIV_CEIL_PAIRS.iter()
        .map(|&(a, b)| regex_automata::div_ceil(a, b).to_string())
        .collect();
    println!("regex-automata/src/nfa/thompson/backtrack.rs:1881 div_ceil divceil12 {}", vals.join(","));
    emit_byte_body("regex-automata/src/util/interpolate.rs:323", "is_valid_cap_letter", 255, regex_automata::is_valid_cap_letter);
    emit_char_body("regex-lite/src/hir/mod.rs:45", "is_meta_character", regex_lite::is_meta_character);
    emit_char_body("regex-lite/src/hir/mod.rs:71", "is_escapable_character", regex_lite::is_escapable_character);
    emit_char_body("regex-lite/src/hir/parse.rs:1377", "is_hex", regex_lite::is_hex);
    emit_byte_body("regex-lite/src/interpolate.rs:276", "is_valid_cap_letter", 255, regex_lite::is_valid_cap_letter);
}

fn emit_char_body(key: &str, name: &str, f: fn(char) -> bool) {
    let mut bits = String::with_capacity(133);
    for cp in (0u32..=127).chain(NON_ASCII.iter().copied()) {
        bits.push(if f(char::from_u32(cp).unwrap()) { '1' } else { '0' });
    }
    println!("{} {} char133 {}", key, name, bits);
}

fn emit_byte_body(key: &str, name: &str, max: u16, f: fn(u8) -> bool) {
    let mut bits = String::with_capacity(max as usize + 1);
    for b in 0u16..=max {
        bits.push(if f(b as u8) { '1' } else { '0' });
    }
    let inputset = if max == 127 { "byte128" } else { "byte256" };
    println!("{} {} {} {}", key, name, inputset, bits);
}
