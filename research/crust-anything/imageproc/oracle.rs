// Local differential oracle. All operations call the pinned library directly.
use imageproc::{
    compose::{flip_horizontal, flip_horizontal_mut, flip_vertical, flip_vertical_mut},
    contrast::{ThresholdType, threshold, threshold_mut},
    geometric_transformations::{rotate90, rotate180, rotate180_mut, rotate270},
    image::GrayImage,
    local_binary_patterns::{count_transitions, min_shift},
};
use std::io::{self, BufRead, Write};

fn image(raw: u64, width: u32, height: u32) -> GrayImage {
    assert!(width <= 8 && height <= 8 && width * height <= 8);
    let n = (width * height) as usize;
    let bytes = raw.to_le_bytes();
    assert!(bytes[n..].iter().all(|&b| b == 0));
    GrayImage::from_raw(width, height, bytes[..n].to_vec()).unwrap()
}

fn pack(img: GrayImage) -> (u64, u32) {
    let mut bytes = [0; 8];
    bytes[..img.as_raw().len()].copy_from_slice(img.as_raw());
    (u64::from_le_bytes(bytes), img.width() * 16 + img.height())
}

fn run(name: &str, args: &[u64]) -> (u64, u32) {
    match args {
        &[v] => {
            let byte = u8::try_from(v).unwrap();
            let result = match name {
                "min_shift" => u64::from(min_shift(byte)),
                "count_transitions" => u64::from(count_transitions(byte)),
                _ => panic!("unexpected scalar operation"),
            };
            (result, 0)
        }
        &[raw, width, height] => {
            let mut img = image(raw, width.try_into().unwrap(), height.try_into().unwrap());
            match name {
                "rotate90" => img = rotate90(&img),
                "rotate270" => img = rotate270(&img),
                "rotate180" => img = rotate180(&img),
                "rotate180_mut" => rotate180_mut(&mut img),
                "flip_horizontal" => img = flip_horizontal(&img),
                "flip_horizontal_mut" => flip_horizontal_mut(&mut img),
                "flip_vertical" => img = flip_vertical(&img),
                "flip_vertical_mut" => flip_vertical_mut(&mut img),
                _ => panic!("unexpected geometry operation"),
            }
            pack(img)
        }
        &[raw, len, cutoff, mode] => {
            let mut img = image(raw, len.try_into().unwrap(), 1);
            let t = u8::try_from(cutoff).unwrap();
            let kind = match mode {
                0 => ThresholdType::Binary,
                1 => ThresholdType::BinaryInverted,
                2 => ThresholdType::Truncate,
                3 => ThresholdType::ToZero,
                4 => ThresholdType::ToZeroInverted,
                _ => panic!("unexpected threshold mode"),
            };
            match name {
                "threshold" => img = threshold(&img, t, kind),
                "threshold_mut" => threshold_mut(&mut img, t, kind),
                _ => panic!("unexpected threshold operation"),
            }
            (pack(img).0, 0)
        }
        _ => panic!("bad arity"),
    }
}

fn main() -> io::Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let line = line?;
        let mut fields = line.split_ascii_whitespace();
        let name = fields.next().unwrap();
        let args: Vec<u64> = fields.map(|s| s.parse().unwrap()).collect();
        let (result, shape) = run(name, &args);
        writeln!(out, "{result} {shape}")?;
    }
    out.flush()
}
