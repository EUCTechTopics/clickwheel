/* The iPod 1G's Now Playing code, at the start of its extension's payload (scripts/extension.py, profile
   1g: payload = osos 0x316400; the firmware runs osos at its own offsets, as the 4G's). Code and read-only
   data only: build_nowplaying.py refuses anything else. */
ENTRY(actions1g_album)
SECTIONS
{
    . = 0x316400;
    .text : { *(.text*) }
    .rodata : { *(.rodata*) }
    /DISCARD/ : { *(.comment) *(.ARM.attributes) *(.ARM.exidx*) *(.ARM.extab*) }
}
