/* The Now Playing menu's code, at the start of the extension's payload (scripts/extension.py:
   PAYLOAD = osos 0x736400; the firmware runs osos at its own offsets). Code and read-only data
   only: build_nowplaying.py refuses anything else. */
ENTRY(actions_album)
SECTIONS
{
    . = 0x736400;
    .text : { *(.text*) }
    .rodata : { *(.rodata*) }
    /DISCARD/ : { *(.comment) *(.ARM.attributes) *(.ARM.exidx*) *(.ARM.extab*) }
}
