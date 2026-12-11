/* The iPod 4G's Now Playing code, at the start of its extension's payload (scripts/extension.py, profile
   4g: payload = osos 0x357400; the firmware runs osos at its own offsets). Code and read-only data only:
   build_nowplaying.py refuses anything else. */
ENTRY(actions4g_album)
SECTIONS
{
    . = 0x357400;
    .text : { *(.text*) }
    .rodata : { *(.rodata*) }
    /DISCARD/ : { *(.comment) *(.ARM.attributes) *(.ARM.exidx*) *(.ARM.extab*) }
}
