//! Offline reference. All operations read metadata only, never image storage.
use image::flat::SampleLayout;
use std::io::{self, BufRead};

fn pair(value: Option<usize>) -> (usize, usize) {
    (usize::from(value.is_some()), value.unwrap_or_default())
}

fn main() {
    assert_eq!(usize::BITS, 64);
    for line in io::stdin().lock().lines() {
        let row = line.unwrap();
        let mut values = row.split_whitespace().map(|s| s.parse::<usize>().unwrap());
        let layout = SampleLayout {
            channels: values.next().unwrap().try_into().unwrap(),
            width: values.next().unwrap().try_into().unwrap(),
            height: values.next().unwrap().try_into().unwrap(),
            channel_stride: values.next().unwrap(),
            width_stride: values.next().unwrap(),
            height_stride: values.next().unwrap(),
        };
        let channel = values.next().unwrap().try_into().unwrap();
        let x = values.next().unwrap().try_into().unwrap();
        let y = values.next().unwrap().try_into().unwrap();
        let length = values.next().unwrap();
        let raw = layout.index_ignoring_bounds(
            values.next().unwrap(),
            values.next().unwrap(),
            values.next().unwrap(),
        );
        assert!(values.next().is_none());
        let (sc, sx, sy) = layout.strides_cwh();
        let (nc, nx, ny) = layout.bounds();
        let (ec, ex, ey) = layout.extents();
        let inside = usize::from(layout.in_bounds(channel, x, y));
        let (rt, rv) = pair(raw);
        let (it, iv) = pair(layout.index(channel, x, y));
        let (mt, mv) = pair(layout.min_length());
        let fits = usize::from(layout.fits(length));
        println!("{sc} {sx} {sy} {nc} {nx} {ny} {ec} {ex} {ey} {inside} {rt} {rv} {it} {iv} {mt} {mv} {fits}");
    }
}
