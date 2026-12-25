/* Synthetic host input only. No headers, runtime, clock or embedded paths. */
struct packing {
    unsigned full_cartons;
    unsigned loose_items;
};

struct packing pack_by_six(unsigned items)
{
    return (struct packing){items / 6u, items % 6u};
}
