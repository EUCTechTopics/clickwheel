"""Dark mode for the iPod Video (5G and 5.5G, firmware 1.3): new colours for the layouts and fonts.

Experimental. Ported from a community iPodWizard dark theme for firmware 1.2.1 (reddit, 2020): the
theme was compared with Apple's 1.2.1, and each change it makes outside the pictures was carried over
to the same resource in 1.3 (resources matched by their order and content; IDs translated). Nothing
of the theme's own artwork is used: no picture changes.
tools/darkmode_port.py rebuilds the tables below from the theme file and the two Apple firmwares.

Offsets are in osos (the 5G's partition offset = +0x4600, the 5.5G's = +0x5000). All edits keep the
size of what they change, so nothing in the firmware moves.

- GRADIENT: every layout element carries a two-colour gradient, Apple's blue (RGBA 28 64 D0 FF and
  58 98 E8 FF); the dark mode puts the accent colours there. Offset = the first colour's word.
- TEXT_FLAGS: text elements with a gradient: low byte of the flags word at +92 becomes 0x0C (as in
  the theme; the old byte is checked).
- WORDS: the font colours (black text becomes white) and the theme's few layout changes (a
  full-screen 'Draw' element of picture 21997 behind the menus, heights, font types), as
  (offset, Apple's word, new word).
- Not yet: the theme also turns picture 21997 (an 18x25 shadow in Apple's firmware) into a 320x240
  black picture, the background the 'Draw' element shows. That needs room (the extension) and a way
  to put Apple's picture back, so this first version leaves the picture as Apple's.
"""

APPLE_GRADIENT = bytes.fromhex('2864d0ff5898e8ff')

# Accent colours (the gradient pair, RGBA as stored), from the theme's colour versions.
ACCENTS = {
    'blue': bytes.fromhex('0f30a0ff1f30b0ff'),
    'red': bytes.fromhex('9f0f0aff9f0f0aff'),
    'darkred': bytes.fromhex('701010ff701010ff'),
    'purple': bytes.fromhex('b434deffbd34e6ff'),   # the scroll bar's purple of #D23CFF (user, 2026-12-08:
                                                   # #BF00FF too dark, #B54CFA bluish, #D23CFF pale on the iPod)
    # almost no green (as the orange has almost no blue): the iPod 5G's screen shows low values lighter,
    # which makes a purple with some green pale there (the 5.5G's screen shows them as they are)
    'violet': bytes.fromhex('a800e8ffb414f0ff'),   # (user, 2026-12-08)
    'magenta': bytes.fromhex('d000d8ffdc14e4ff'),
    'green': bytes.fromhex('108c2cff18a038ff'),    # (user, 2026-12-08)
    'orange': bytes.fromhex('e0680cfff0781cff'),
}
# Earlier colours of an accent (an iPod may still have them): read as that accent, and Apply brings
# them up to date.
EARLIER_ACCENTS = {
    'purple': [bytes.fromhex('50148cff5a23aaff'), bytes.fromhex('781896ff8824aaff'),    # until 2026-12-07
               bytes.fromhex('bf00ffffc828ffff'), bytes.fromhex('b54cfaffc55cffff'),    # until 2026-12-08
               bytes.fromhex('d23cffffe04cffff')],
}
# Accents no longer offered (an iPod may still have them): the dark mode reads as outdated, and Apply
# gives it an accent from ACCENTS (the one chosen, else blue).
RETIRED_ACCENTS = [
    bytes.fromhex('252525ff343434ff'),      # gray, until 2026-12-08 (user)
]


def earlier_colours():
    """Every accent colour an iPod may still have that isn't a current one."""
    return [c for cs in EARLIER_ACCENTS.values() for c in cs] + RETIRED_ACCENTS


def accent_on(buf, osos_start=0):
    """The accent the layouts of this firmware have (a name in ACCENTS), or None (Apple's or other)."""
    at = osos_start + GRADIENT[0]
    have = bytes(buf[at:at + 8])
    return next((n for n, c in ACCENTS.items() if c == have),
                next((n for n, cs in EARLIER_ACCENTS.items() if have in cs), None))

GRADIENT = [   # 1649 elements
    0x4CB45C, 0x4CB4B4, 0x4CB50C, 0x4CB564, 0x4CB5C4, 0x4CB624, 0x4CB68C, 0x4CB6F4, 0x4CB760, 0x4CB7CC,
    0x4CB830, 0x4CB894, 0x4CB8F8, 0x4CB964, 0x4CB9C8, 0x4CBA3C, 0x4CBAA0, 0x4CBB0C, 0x4CBB70, 0x4CBBE4,
    0x4CBC48, 0x4CBCB4, 0x4CBD18, 0x4CBD8C, 0x4CBDF0, 0x4CBE5C, 0x4CBEC0, 0x4CBF28, 0x4CBF88, 0x4CBFE8,
    0x4CC048, 0x4CC0A8, 0x4CC108, 0x4CC168, 0x4CC1CC, 0x4CC238, 0x4CC29C, 0x4CC310, 0x4CC374, 0x4CC3DC,
    0x4CC440, 0x4CC4A0, 0x4CC50C, 0x4CC578, 0x4CC5DC, 0x4CC650, 0x4CC6B4, 0x4CC720, 0x4CC784, 0x4CC7EC,
    0x4CC858, 0x4CC8BC, 0x4CC930, 0x4CC994, 0x4CCA00, 0x4CCA64, 0x4CCACC, 0x4CCB30, 0x4CCB94, 0x4CCBF4,
    0x4CCC58, 0x4CCCBC, 0x4CCD14, 0x4CCD68, 0x4CCDBC, 0x4CCE10, 0x4CCE64, 0x4CCEB8, 0x4CCF0C, 0x4CCF60,
    0x4CCFB4, 0x4CD008, 0x4CD05C, 0x4CD0B0, 0x4CD104, 0x4CD158, 0x4CD1AC, 0x4CD210, 0x4CD274, 0x4CD2CC,
    0x4CD324, 0x4CD384, 0x4CD3E8, 0x4CD44C, 0x4CD4B8, 0x4CD51C, 0x4CD58C, 0x4CD5E4, 0x4CD648, 0x4CD6B8,
    0x4CD71C, 0x4CD784, 0x4CD7EC, 0x4CD854, 0x4CD8BC, 0x4CD924, 0x4CD98C, 0x4CD9F4, 0x4CDA60, 0x4CDAC4,
    0x4CDB28, 0x4CDB94, 0x4CDBF8, 0x4CDC64, 0x4CDCC8, 0x4CDD3C, 0x4CDDA0, 0x4CDE00, 0x4CDE6C, 0x4CDED8,
    0x4CDF3C, 0x4CDFB0, 0x4CE014, 0x4CE074, 0x4CE0E0, 0x4CE14C, 0x4CE1B0, 0x4CE218, 0x4CE27C, 0x4CE2E0,
    0x4CE34C, 0x4CE3B0, 0x4CE418, 0x4CE47C, 0x4CE4E0, 0x4CE53C, 0x4CE5A0, 0x4CE600, 0x4CE664, 0x4CE6C8,
    0x4CE734, 0x4CE798, 0x4CE808, 0x4CE860, 0x4CE8C4, 0x4CE928, 0x4CE988, 0x4CE9E8, 0x4CEA48, 0x4CEAA8,
    0x4CEB08, 0x4CEB68, 0x4CEBCC, 0x4CEC2C, 0x4CEC8C, 0x4CECEC, 0x4CED50, 0x4CEDB4, 0x4CEE18, 0x4CEE7C,
    0x4CEEE0, 0x4CEF44, 0x4CEFB4, 0x4CF00C, 0x4CF070, 0x4CF0D0, 0x4CF140, 0x4CF1A0, 0x4CF1FC, 0x4CF26C,
    0x4CF2CC, 0x4CF330, 0x4CF390, 0x4CF3F0, 0x4CF450, 0x4CF4B4, 0x4CF518, 0x4CF57C, 0x4CF5E0, 0x4CF640,
    0x4CF6B0, 0x4CF70C, 0x4CF76C, 0x4CF7DC, 0x4CF838, 0x4CF89C, 0x4CF900, 0x4CF958, 0x4CF9B0, 0x4CFA08,
    0x4CFA68, 0x4CFACC, 0x4CFB2C, 0x4CFB8C, 0x4CFBEC, 0x4CFC4C, 0x4CFCAC, 0x4CFD10, 0x4CFD7C, 0x4CFDE0,
    0x4CFE38, 0x4CFE90, 0x4CFEE8, 0x4CFF48, 0x4CFFAC, 0x4D001C, 0x4D007C, 0x4D00E0, 0x4D0140, 0x4D01A0,
    0x4D01F8, 0x4D025C, 0x4D02BC, 0x4D031C, 0x4D037C, 0x4D03DC, 0x4D0440, 0x4D04A4, 0x4D0510, 0x4D0574,
    0x4D05E8, 0x4D0654, 0x4D06B8, 0x4D072C, 0x4D0790, 0x4D07FC, 0x4D0860, 0x4D08D4, 0x4D0940, 0x4D09A4,
    0x4D0A18, 0x4D0A74, 0x4D0AD4, 0x4D0B34, 0x4D0B98, 0x4D0BF8, 0x4D0C5C, 0x4D0CB8, 0x4D0D14, 0x4D0D70,
    0x4D0DCC, 0x4D0E3C, 0x4D0E94, 0x4D0EF8, 0x4D0F68, 0x4D0FC0, 0x4D1024, 0x4D1084, 0x4D10E4, 0x4D1144,
    0x4D11A4, 0x4D120C, 0x4D1274, 0x4D12D8, 0x4D1334, 0x4D1390, 0x4D13EC, 0x4D1444, 0x4D14B8, 0x4D1514,
    0x4D1578, 0x4D15DC, 0x4D1640, 0x4D16A4, 0x4D1708, 0x4D176C, 0x4D17D0, 0x4D183C, 0x4D18A0, 0x4D1914,
    0x4D1974, 0x4D19E0, 0x4D1A44, 0x4D1AA4, 0x4D1B10, 0x4D1B6C, 0x4D1BC8, 0x4D1C20, 0x4D1C7C, 0x4D1CEC,
    0x4D1D44, 0x4D1DA8, 0x4D1E10, 0x4D1E7C, 0x4D1EE0, 0x4D1F54, 0x4D1FB8, 0x4D2028, 0x4D2094, 0x4D2100,
    0x4D2164, 0x4D21D8, 0x4D223C, 0x4D22AC, 0x4D2318, 0x4D237C, 0x4D23E0, 0x4D2440, 0x4D24A4, 0x4D2508,
    0x4D256C, 0x4D25D0, 0x4D2634, 0x4D2698, 0x4D2704, 0x4D2768, 0x4D27D4, 0x4D2838, 0x4D28AC, 0x4D290C,
    0x4D2978, 0x4D29E4, 0x4D2A48, 0x4D2ABC, 0x4D2B24, 0x4D2B88, 0x4D2BF4, 0x4D2C58, 0x4D2CCC, 0x4D2D2C,
    0x4D2D98, 0x4D2E04, 0x4D2E68, 0x4D2EDC, 0x4D2F3C, 0x4D2FA8, 0x4D3014, 0x4D3078, 0x4D30EC, 0x4D3158,
    0x4D31BC, 0x4D3230, 0x4D3298, 0x4D32FC, 0x4D335C, 0x4D33BC, 0x4D3420, 0x4D347C, 0x4D34EC, 0x4D354C,
    0x4D35AC, 0x4D360C, 0x4D3670, 0x4D36C8, 0x4D3738, 0x4D3794, 0x4D37EC, 0x4D3860, 0x4D38BC, 0x4D3924,
    0x4D398C, 0x4D39E4, 0x4D3A4C, 0x4D3AB8, 0x4D3B20, 0x4D3B88, 0x4D3BE0, 0x4D3C48, 0x4D3CB0, 0x4D3D08,
    0x4D3D70, 0x4D3DDC, 0x4D3E44, 0x4D3EAC, 0x4D3F04, 0x4D3F6C, 0x4D3FD4, 0x4D4030, 0x4D4098, 0x4D4100,
    0x4D4158, 0x4D41C0, 0x4D4228, 0x4D4280, 0x4D42E8, 0x4D4350, 0x4D43AC, 0x4D4414, 0x4D4478, 0x4D44D8,
    0x4D453C, 0x4D4598, 0x4D4608, 0x4D4668, 0x4D46C8, 0x4D4728, 0x4D478C, 0x4D47E4, 0x4D4854, 0x4D48B0,
    0x4D4908, 0x4D4970, 0x4D49D8, 0x4D4A40, 0x4D4AAC, 0x4D4B04, 0x4D4B6C, 0x4D4BD4, 0x4D4C3C, 0x4D4CA4,
    0x4D4D0C, 0x4D4D78, 0x4D4DD0, 0x4D4E38, 0x4D4EA0, 0x4D4F08, 0x4D4F74, 0x4D4FCC, 0x4D5034, 0x4D509C,
    0x4D5104, 0x4D516C, 0x4D51D4, 0x4D5240, 0x4D52AC, 0x4D5310, 0x4D5374, 0x4D53E0, 0x4D5444, 0x4D54A0,
    0x4D550C, 0x4D5570, 0x4D55E4, 0x4D5648, 0x4D56AC, 0x4D5704, 0x4D5764, 0x4D57C4, 0x4D582C, 0x4D5894,
    0x4D58F4, 0x4D595C, 0x4D59C4, 0x4D5A2C, 0x4D5A84, 0x4D5ADC, 0x4D5B3C, 0x4D5B9C, 0x4D5BFC, 0x4D5C54,
    0x4D5CAC, 0x4D5D04, 0x4D5D6C, 0x4D5DD4, 0x4D5E3C, 0x4D5E9C, 0x4D5F04, 0x4D5F6C, 0x4D5FD0, 0x4D6034,
    0x4D60A8, 0x4D6108, 0x4D6168, 0x4D61C8, 0x4D6228, 0x4D6288, 0x4D62E8, 0x4D6348, 0x4D63A8, 0x4D6408,
    0x4D6468, 0x4D64C8, 0x4D6528, 0x4D6588, 0x4D65E8, 0x4D664C, 0x4D66B0, 0x4D6714, 0x4D6778, 0x4D67D8,
    0x4D683C, 0x4D6894, 0x4D68EC, 0x4D6944, 0x4D699C, 0x4D69F4, 0x4D6A4C, 0x4D6AA4, 0x4D6B00, 0x4D6B58,
    0x4D6BAC, 0x4D6C0C, 0x4D6C6C, 0x4D6CD4, 0x4D6D3C, 0x4D6DA0, 0x4D6DF8, 0x4D6E58, 0x4D6EBC, 0x4D6F14,
    0x4D6F74, 0x4D6FD4, 0x4D7030, 0x4D709C, 0x4D7100, 0x4D7164, 0x4D71C8, 0x4D7238, 0x4D7290, 0x4D72F4,
    0x4D734C, 0x4D73B4, 0x4D740C, 0x4D746C, 0x4D74D0, 0x4D7528, 0x4D7590, 0x4D75F8, 0x4D7658, 0x4D76BC,
    0x4D771C, 0x4D777C, 0x4D77DC, 0x4D7840, 0x4D78A0, 0x4D7900, 0x4D7968, 0x4D79C8, 0x4D7A30, 0x4D7A94,
    0x4D7AF8, 0x4D7B58, 0x4D7BBC, 0x4D7C14, 0x4D7C7C, 0x4D7CE4, 0x4D7D4C, 0x4D7DAC, 0x4D7E0C, 0x4D7E74,
    0x4D7ED8, 0x4D7F40, 0x4D7FA8, 0x4D8008, 0x4D8074, 0x4D80D8, 0x4D814C, 0x4D81BC, 0x4D822C, 0x4D828C,
    0x4D82F4, 0x4D8364, 0x4D83CC, 0x4D8430, 0x4D8494, 0x4D84FC, 0x4D8560, 0x4D85C8, 0x4D8620, 0x4D8678,
    0x4D86D0, 0x4D8728, 0x4D8790, 0x4D87F8, 0x4D8860, 0x4D88C8, 0x4D8930, 0x4D8B14, 0x4D8B74, 0x4D8BD4,
    0x4D8C34, 0x4D8C94, 0x4D8CF4, 0x4D8D54, 0x4D8DB4, 0x4D8E14, 0x4D8E74, 0x4D8ED8, 0x4D8F3C, 0x4D8FA0,
    0x4D8FF8, 0x4D9050, 0x4D90A8, 0x4D9100, 0x4D9170, 0x4D91C8, 0x4D9224, 0x4D927C, 0x4D92D4, 0x4D932C,
    0x4D9384, 0x4D93F4, 0x4D944C, 0x4D94A8, 0x4D9504, 0x4D9560, 0x4D95C0, 0x4D9620, 0x4D9680, 0x4D96E0,
    0x4D9740, 0x4D97A0, 0x4D9800, 0x4D9860, 0x4D98C0, 0x4D9920, 0x4D9980, 0x4D99E0, 0x4D9A40, 0x4D9AA0,
    0x4D9B00, 0x4D9B60, 0x4D9BC0, 0x4D9C20, 0x4D9C80, 0x4D9CE0, 0x4D9D40, 0x4D9DA0, 0x4D9E00, 0x4D9E60,
    0x4D9EC0, 0x4D9F20, 0x4D9F80, 0x4D9FE0, 0x4DA040, 0x4DA0A0, 0x4DA100, 0x4DA160, 0x4DA1C0, 0x4DA220,
    0x4DA280, 0x4DA2E0, 0x4DA340, 0x4DA3A0, 0x4DA400, 0x4DA460, 0x4DA4C0, 0x4DA520, 0x4DA580, 0x4DA5E0,
    0x4DA640, 0x4DA6A0, 0x4DA700, 0x4DA760, 0x4DA7C0, 0x4DA820, 0x4DA880, 0x4DA8E0, 0x4DA940, 0x4DA9A0,
    0x4DAA00, 0x4DAA60, 0x4DAAC0, 0x4DAB20, 0x4DAB80, 0x4DABE0, 0x4DAC40, 0x4DACA0, 0x4DAD00, 0x4DAD60,
    0x4DADC0, 0x4DAE20, 0x4DAE80, 0x4DAEE0, 0x4DAF40, 0x4DAFA0, 0x4DB000, 0x4DB060, 0x4DB0C0, 0x4DB120,
    0x4DB180, 0x4DB1E0, 0x4DB240, 0x4DB2A0, 0x4DB300, 0x4DB360, 0x4DB3C0, 0x4DB420, 0x4DB480, 0x4DB4E0,
    0x4DB540, 0x4DB5A0, 0x4DB600, 0x4DB654, 0x4DB6A8, 0x4DB708, 0x4DB768, 0x4DB7C8, 0x4DB828, 0x4DB888,
    0x4DB8E8, 0x4DB948, 0x4DB9A8, 0x4DBA08, 0x4DBA68, 0x4DBAC8, 0x4DBB28, 0x4DBB88, 0x4DBBE8, 0x4DBC48,
    0x4DBCA8, 0x4DBD08, 0x4DBD68, 0x4DBDC8, 0x4DBE28, 0x4DBE88, 0x4DBEE8, 0x4DBF48, 0x4DBFA8, 0x4DC008,
    0x4DC068, 0x4DC0C8, 0x4DC128, 0x4DC188, 0x4DC1E8, 0x4DC248, 0x4DC2A8, 0x4DC308, 0x4DC368, 0x4DC3C8,
    0x4DC428, 0x4DC488, 0x4DC4E8, 0x4DC548, 0x4DC5A8, 0x4DC60C, 0x4DC670, 0x4DC6D4, 0x4DC734, 0x4DC79C,
    0x4DC808, 0x4DC874, 0x4DC8D8, 0x4DC944, 0x4DC9A8, 0x4DCA14, 0x4DCA78, 0x4DCAE4, 0x4DCB48, 0x4DCBB4,
    0x4DCC18, 0x4DCC7C, 0x4DCCE0, 0x4DCD44, 0x4DCDA8, 0x4DCE0C, 0x4DCE78, 0x4DCEDC, 0x4DCF48, 0x4DCFAC,
    0x4DD018, 0x4DD07C, 0x4DD0E8, 0x4DD14C, 0x4DD1B8, 0x4DD218, 0x4DD274, 0x4DD2E0, 0x4DD344, 0x4DD3B0,
    0x4DD414, 0x4DD480, 0x4DD4E4, 0x4DD550, 0x4DD5B4, 0x4DD620, 0x4DD684, 0x4DD6F0, 0x4DD754, 0x4DD7B8,
    0x4DD81C, 0x4DD880, 0x4DD8E4, 0x4DD958, 0x4DD9C4, 0x4DDA28, 0x4DDA88, 0x4DDAEC, 0x4DDB44, 0x4DDBA4,
    0x4DDC04, 0x4DDC5C, 0x4DDCB4, 0x4DDD18, 0x4DDD70, 0x4DDDC8, 0x4DDE2C, 0x4DDE84, 0x4DDEE4, 0x4DDF44,
    0x4DDFA8, 0x4DE008, 0x4DE06C, 0x4DE0D0, 0x4DE134, 0x4DE198, 0x4DE204, 0x4DE268, 0x4DE2D0, 0x4DE328,
    0x4DE384, 0x4DE3DC, 0x4DE440, 0x4DE498, 0x4DE4F0, 0x4DE554, 0x4DE5AC, 0x4DE610, 0x4DE67C, 0x4DE6E0,
    0x4DE748, 0x4DE7A8, 0x4DE808, 0x4DE868, 0x4DE8C8, 0x4DE928, 0x4DE988, 0x4DE9E8, 0x4DEA48, 0x4DEAA8,
    0x4DEB08, 0x4DEB68, 0x4DEBC8, 0x4DEC28, 0x4DEC88, 0x4DECE8, 0x4DED48, 0x4DEDA8, 0x4DEE08, 0x4DEE68,
    0x4DEEC8, 0x4DEF2C, 0x4DEF94, 0x4DF004, 0x4DF06C, 0x4DF0D0, 0x4DF128, 0x4DF190, 0x4DF200, 0x4DF268,
    0x4DF2C4, 0x4DF31C, 0x4DF384, 0x4DF3F8, 0x4DF460, 0x4DF4BC, 0x4DF51C, 0x4DF584, 0x4DF5F4, 0x4DF65C,
    0x4DF6C0, 0x4DF720, 0x4DF788, 0x4DF7F0, 0x4DF850, 0x4DF8B4, 0x4DF91C, 0x4DF978, 0x4DF9E0, 0x4DFA4C,
    0x4DFAB0, 0x4DFB14, 0x4DFB80, 0x4DFBE4, 0x4DFC50, 0x4DFCB4, 0x4DFD18, 0x4DFD84, 0x4DFDE8, 0x4DFE54,
    0x4DFEB8, 0x4DFF1C, 0x4DFF80, 0x4DFFE4, 0x4E0050, 0x4E00B4, 0x4E0118, 0x4E0184, 0x4E01E8, 0x4E024C,
    0x4E02B8, 0x4E031C, 0x4E0380, 0x4E03EC, 0x4E0450, 0x4E04B4, 0x4E0520, 0x4E0584, 0x4E05E8, 0x4E0654,
    0x4E06B8, 0x4E0724, 0x4E0788, 0x4E07EC, 0x4E084C, 0x4E08AC, 0x4E090C, 0x4E0964, 0x4E09CC, 0x4E0A3C,
    0x4E0AA4, 0x4E0AFC, 0x4E0B68, 0x4E0BD8, 0x4E0C30, 0x4E0C94, 0x4E0CF8, 0x4E0D50, 0x4E0DB8, 0x4E0E2C,
    0x4E0E94, 0x4E0EEC, 0x4E0F50, 0x4E0FBC, 0x4E1020, 0x4E1084, 0x4E10E4, 0x4E1148, 0x4E11A0, 0x4E1200,
    0x4E125C, 0x4E12B4, 0x4E1314, 0x4E1370, 0x4E13C8, 0x4E1428, 0x4E1484, 0x4E14DC, 0x4E153C, 0x4E1598,
    0x4E15F0, 0x4E1650, 0x4E16AC, 0x4E1704, 0x4E1764, 0x4E17C0, 0x4E1824, 0x4E1890, 0x4E18F0, 0x4E194C,
    0x4E19B8, 0x4E1A1C, 0x4E1A8C, 0x4E1AE8, 0x4E1B4C, 0x4E1BB8, 0x4E1C1C, 0x4E1C90, 0x4E1CF4, 0x4E1D60,
    0x4E1DC4, 0x4E1E38, 0x4E1E98, 0x4E1EFC, 0x4E1F68, 0x4E1FCC, 0x4E2040, 0x4E20A0, 0x4E2104, 0x4E2178,
    0x4E21DC, 0x4E2250, 0x4E22B4, 0x4E2318, 0x4E2370, 0x4E23D0, 0x4E242C, 0x4E2484, 0x4E24E4, 0x4E2540,
    0x4E2598, 0x4E25F8, 0x4E2654, 0x4E26B4, 0x4E2718, 0x4E2778, 0x4E27DC, 0x4E283C, 0x4E28A0, 0x4E2900,
    0x4E2964, 0x4E29C4, 0x4E2A28, 0x4E2A88, 0x4E2AEC, 0x4E2B4C, 0x4E2BB0, 0x4E2C10, 0x4E2C74, 0x4E2CD4,
    0x4E2D38, 0x4E2DA4, 0x4E2E10, 0x4E2E7C, 0x4E2EE8, 0x4E2F48, 0x4E2FAC, 0x4E3018, 0x4E307C, 0x4E30E8,
    0x4E314C, 0x4E31AC, 0x4E3210, 0x4E3274, 0x4E32E0, 0x4E3344, 0x4E33B0, 0x4E3414, 0x4E3474, 0x4E34D8,
    0x4E3538, 0x4E3590, 0x4E35F0, 0x4E3648, 0x4E36A0, 0x4E36F8, 0x4E3758, 0x4E37B8, 0x4E381C, 0x4E3880,
    0x4E38E4, 0x4E393C, 0x4E3998, 0x4E39FC, 0x4E3A54, 0x4E3AB0, 0x4E3B20, 0x4E3B80, 0x4E3BE4, 0x4E3C44,
    0x4E3CB4, 0x4E3D14, 0x4E3D78, 0x4E3DE8, 0x4E3E48, 0x4E3EAC, 0x4E3F0C, 0x4E3F7C, 0x4E3FDC, 0x4E4040,
    0x4E40A0, 0x4E4100, 0x4E4168, 0x4E41D0, 0x4E4238, 0x4E42A0, 0x4E4308, 0x4E4370, 0x4E43D8, 0x4E4440,
    0x4E44A8, 0x4E4510, 0x4E4578, 0x4E45E0, 0x4E4648, 0x4E46B0, 0x4E4718, 0x4E4780, 0x4E47E8, 0x4E4850,
    0x4E48B8, 0x4E4920, 0x4E4988, 0x4E49F0, 0x4E4A58, 0x4E4AC0, 0x4E4B28, 0x4E4B8C, 0x4E4BEC, 0x4E4C4C,
    0x4E4CB4, 0x4E4D1C, 0x4E4D84, 0x4E4DEC, 0x4E4E54, 0x4E4EBC, 0x4E4F24, 0x4E4F8C, 0x4E4FF4, 0x4E505C,
    0x4E50C4, 0x4E512C, 0x4E5194, 0x4E51FC, 0x4E5264, 0x4E52CC, 0x4E5334, 0x4E539C, 0x4E5404, 0x4E546C,
    0x4E54D4, 0x4E553C, 0x4E55A4, 0x4E560C, 0x4E5674, 0x4E56D8, 0x4E5738, 0x4E5798, 0x4E57F4, 0x4E5858,
    0x4E58C4, 0x4E5928, 0x4E599C, 0x4E59FC, 0x4E5A68, 0x4E5AC4, 0x4E5B20, 0x4E5B80, 0x4E5BE0, 0x4E5C44,
    0x4E5CA4, 0x4E5D04, 0x4E5D68, 0x4E5DC8, 0x4E5E28, 0x4E5E8C, 0x4E5EEC, 0x4E5F4C, 0x4E5FB0, 0x4E6014,
    0x4E6078, 0x4E60D4, 0x4E6134, 0x4E6194, 0x4E61F8, 0x4E6264, 0x4E62C8, 0x4E632C, 0x4E6398, 0x4E63FC,
    0x4E6460, 0x4E64D4, 0x4E653C, 0x4E65A0, 0x4E6600, 0x4E6664, 0x4E66D8, 0x4E674C, 0x4E67AC, 0x4E6810,
    0x4E6870, 0x4E68D4, 0x4E6934, 0x4E6998, 0x4E69F8, 0x4E6A5C, 0x4E6ABC, 0x4E6B20, 0x4E6B78, 0x4E6BD8,
    0x4E6C30, 0x4E6C88, 0x4E6CE8, 0x4E6D48, 0x4E6DAC, 0x4E6E0C, 0x4E6E6C, 0x4E6ECC, 0x4E6F30, 0x4E6F94,
    0x4E6FF8, 0x4E7058, 0x4E70BC, 0x4E711C, 0x4E7190, 0x4E71FC, 0x4E7260, 0x4E72C0, 0x4E7324, 0x4E7390,
    0x4E73F4, 0x4E7454, 0x4E74B8, 0x4E7518, 0x4E757C, 0x4E75DC, 0x4E7640, 0x4E76A0, 0x4E7704, 0x4E7764,
    0x4E77C8, 0x4E7828, 0x4E788C, 0x4E78EC, 0x4E7950, 0x4E79B0, 0x4E7A14, 0x4E7A74, 0x4E7AE8, 0x4E7B48,
    0x4E7BAC, 0x4E7C0C, 0x4E7C70, 0x4E7CD0, 0x4E7D34, 0x4E7D8C, 0x4E7DEC, 0x4E7E4C, 0x4E7EAC, 0x4E7F10,
    0x4E7F74, 0x4E7FD4, 0x4E8034, 0x4E8094, 0x4E80F4, 0x4E8158, 0x4E81B8, 0x4E8218, 0x4E8278, 0x4E82D8,
    0x4E839C, 0x4E8400, 0x4E8460, 0x4E84C4, 0x4E8524, 0x4E8590, 0x4E85F8, 0x4E8658, 0x4E86BC, 0x4E871C,
    0x4E8790, 0x4E87F0, 0x4E8854, 0x4E88B8, 0x4E891C, 0x4E8984, 0x4E89E4, 0x4E8A58, 0x4E8AB8, 0x4E8B1C,
    0x4E8B7C, 0x4E8BE8, 0x4E8C50, 0x4E8CB0, 0x4E8D14, 0x4E8D74, 0x4E8DD4, 0x4E8E3C, 0x4E8E9C, 0x4E8EFC,
    0x4E8F5C, 0x4E8FBC, 0x4E9028, 0x4E909C, 0x4E9104, 0x4E9164, 0x4E91C8, 0x4E9228, 0x4E9294, 0x4E92FC,
    0x4E935C, 0x4E93C0, 0x4E9424, 0x4E948C, 0x4E94FC, 0x4E9568, 0x4E95D0, 0x4E9630, 0x4E969C, 0x4E9710,
    0x4E9768, 0x4E97D0, 0x4E9840, 0x4E98AC, 0x4E9904, 0x4E996C, 0x4E99CC, 0x4E9A38, 0x4E9AAC, 0x4E9B0C,
    0x4E9B64, 0x4E9BC4, 0x4E9C1C, 0x4E9C7C, 0x4E9CD4, 0x4E9D34, 0x4E9D8C, 0x4E9DEC, 0x4E9E44, 0x4E9EA4,
    0x4E9EFC, 0x4E9F60, 0x4E9FC0, 0x4EA024, 0x4EA084, 0x4EA0E8, 0x4EA148, 0x4EA1A8, 0x4EA208, 0x4EA268,
    0x4EA2C8, 0x4EA328, 0x4EA388, 0x4EA3EC, 0x4EA44C, 0x4EA4B8, 0x4EA520, 0x4EA588, 0x4EA5E8, 0x4EA648,
    0x4EA6AC, 0x4EA714, 0x4EA77C, 0x4EA7F0, 0x4EA858, 0x4EA8C0, 0x4EA924, 0x4EA998, 0x4EAA04, 0x4EAA64,
    0x4EAAC8, 0x4EAB38, 0x4EABA4, 0x4EAC04, 0x4EAC70, 0x4EACE4, 0x4EAD50, 0x4EADB0, 0x4EAE14, 0x4EAE74,
    0x4EAED4, 0x4EAF34, 0x4EAF94, 0x4EAFF4, 0x4EB054, 0x4EB0B4, 0x4EB114, 0x4EB174, 0x4EB1D4, 0x4EB234,
    0x4EB294, 0x4EB2F4, 0x4EB354, 0x4EB3B4, 0x4EB414, 0x4EB474, 0x4EB4D8, 0x4EB538, 0x4EB598, 0x4EB5F8,
    0x4EB658, 0x4EB6B8, 0x4EB718, 0x4EB778, 0x4EB7D8, 0x4EB838, 0x4EB898, 0x4EB8F8, 0x4EB958, 0x4EB9B8,
    0x4EBA18, 0x4EBA78, 0x4EBAD8, 0x4EBB38, 0x4EBB98, 0x4EBBF8, 0x4EBC5C, 0x4EBCBC, 0x4EBD20, 0x4EBD80,
    0x4EBDE0, 0x4EBE40, 0x4EBEA0, 0x4EBF00, 0x4EBF60, 0x4EBFC0, 0x4EC020, 0x4EC080, 0x4EC0E4, 0x4EC13C,
    0x4EC1A0, 0x4EC200, 0x4EC260, 0x4EC2C0, 0x4EC320, 0x4EC380, 0x4EC3E0, 0x4EC440, 0x4EC4A0, 0x4EC500,
    0x4EC560, 0x4EC5C0, 0x4EC620, 0x4EC684, 0x4EC6E4, 0x4EC744, 0x4EC7A4, 0x4EC804, 0x4EC864, 0x4EC8C4,
    0x4EC924, 0x4EC984, 0x4EC9E4, 0x4ECA44, 0x4ECAA4, 0x4ECB04, 0x4ECB68, 0x4ECBC0, 0x4ECC20, 0x4ECC84,
    0x4ECCE4, 0x4ECD44, 0x4ECDA4, 0x4ECE04, 0x4ECE64, 0x4ECEC8, 0x4ECF2C, 0x4ECF8C, 0x4ECFF0, 0x4ED054,
    0x4ED0B8, 0x4ED118, 0x4ED184, 0x4ED1F8, 0x4ED25C, 0x4ED2C4, 0x4ED324, 0x4ED390, 0x4ED3F4, 0x4ED468,
    0x4ED4D0, 0x4ED530, 0x4ED590, 0x4ED5F4, 0x4ED65C, 0x4ED6D0, 0x4ED744, 0x4ED7A8, 0x4ED80C, 0x4ED864,
    0x4ED8C8, 0x4ED92C, 0x4ED98C, 0x4ED9EC, 0x4EDA4C, 0x4EDAB0, 0x4EDB10, 0x4EDB70, 0x4EDBD0, 0x4EDC30,
    0x4EDC90, 0x4EDCF4, 0x4EDD58, 0x4EDDBC, 0x4EDE1C, 0x4EDE88, 0x4EDEFC, 0x4EDF60, 0x4EDFC4, 0x4EE028,
    0x4EE088, 0x4EE0F4, 0x4EE168, 0x4EE1C8, 0x4EE230, 0x4EE294, 0x4EE308, 0x4EE368, 0x4EE3C8, 0x4EE428,
    0x4EE488, 0x4EE4E8, 0x4EE548, 0x4EE5A8, 0x4EE608, 0x4EE668, 0x4EE6C8, 0x4EE728, 0x4EE788, 0x4EE7E8,
    0x4EE84C, 0x4EE8B0, 0x4EE914, 0x4EE978, 0x4EE9D8, 0x4EEA44, 0x4EEAB8, 0x4EEB20, 0x4EEB84, 0x4EEBE8,
    0x4EEC4C, 0x4EECB0, 0x4EED18, 0x4EED7C, 0x4EEDE0, 0x4EEE48, 0x4EEEAC, 0x4EEF10, 0x4EEF84, 0x4EEFE8,
    0x4EF05C, 0x4EF0C0, 0x4EF134, 0x4EF198, 0x4EF1FC, 0x4EF270, 0x4EF2E4, 0x4EF34C, 0x4EF3AC, 0x4EF410,
    0x4EF484, 0x4EF4F8, 0x4EF55C, 0x4EF5D0, 0x4EF634, 0x4EF6A8, 0x4EF71C, 0x4EF790, 0x4EF804, 0x4EF878,
    0x4EF8E0, 0x4EF944, 0x4EF9B4, 0x4EFA14, 0x4EFA74, 0x4EFAD8, 0x4EFB3C, 0x4EFBA0, 0x4EFC00, 0x4EFC64,
    0x4EFCC8, 0x4EFD20, 0x4EFD78, 0x4EFDDC, 0x4EFE34, 0x4EFE94, 0x4EFEEC, 0x4EFF4C, 0x4EFFA8, 0x4F0008,
    0x4F006C, 0x4F00E0, 0x4F0140, 0x4F01A4, 0x4F0204, 0x4F0264, 0x4F02C4, 0x4F0324, 0x4F0388, 0x4F03E8,
    0x4F044C, 0x4F04AC, 0x4F0510, 0x4F0570, 0x4F05D0, 0x4F0630, 0x4F0690, 0x4F06F0, 0x4F0750, 0x4F07B4,
    0x4F0814, 0x4F0874, 0x4F08D4, 0x4F0938, 0x4F09A8, 0x4F0A14, 0x4F0A74, 0x4F0AE0, 0x4F0B54, 0x4F0BC4,
    0x4F0C30, 0x4F0C90, 0x4F0CFC, 0x4F0D70, 0x4F0DE0, 0x4F0E4C, 0x4F0EAC, 0x4F0F18, 0x4F0F8C, 0x4F0FEC,
    0x4F1044, 0x4F10AC, 0x4F110C, 0x4F1180, 0x4F11E0, 0x4F1238, 0x4F12A0, 0x4F1300, 0x4F1364, 0x4F13D8,
    0x4F1438, 0x4F14A0, 0x4F1514, 0x4F1574, 0x4F15DC, 0x4F1640, 0x4F16B4, 0x4F1710, 0x4F1770, 0x4F17E0,
    0x4F184C, 0x4F18AC, 0x4F190C, 0x4F1978, 0x4F19EC, 0x4F1A5C, 0x4F1AC8, 0x4F1B28, 0x4F1B94, 0x4F1C08,
    0x4F1C70, 0x4F1CD8, 0x4F1D4C, 0x4F1DB4, 0x4F1E1C, 0x4F1E80, 0x4F1EF4, 0x4F1F68, 0x4F1FD0, 0x4F2038,
    0x4F20AC, 0x4F2114, 0x4F217C, 0x4F21E0, 0x4F2254, 0x4F22B4, 0x4F2320, 0x4F2394, 0x4F23F8, 0x4F2460,
    0x4F24C8, 0x4F2530, 0x4F25A4, 0x4F260C, 0x4F2674, 0x4F26D8, 0x4F274C, 0x4F27BC, 0x4F2828, 0x4F2888,
    0x4F28F4, 0x4F2968, 0x4F29C0, 0x4F2A18, 0x4F2A7C, 0x4F2AE0, 0x4F2B40, 0x4F2BA4, 0x4F2C0C, 0x4F2C70,
    0x4F2CD4, 0x4F2D34, 0x4F2D9C, 0x4F2E00, 0x4F2E74, 0x4F2ED4, 0x4F2F40, 0x4F2FB4, 0x4F3014, 0x4F307C,
    0x4F30E8, 0x4F315C, 0x4F31D0, 0x4F3230, 0x4F3294, 0x4F32F4, 0x4F3354, 0x4F33B4, 0x4F3418, 0x4F3478,
    0x4F34DC, 0x4F353C, 0x4F359C, 0x4F35FC, 0x4F365C, 0x4F36BC, 0x4F371C, 0x4F377C, 0x4F37DC,
]

TEXT_FLAGS = [   # 424 (offset of the flags word)
    0x4CB5D4, 0x4CC450, 0x4CCBA4, 0x4CCC04, 0x4CCC68, 0x4CD220, 0x4CD658, 0x4CD6C8, 0x4CDDB0, 0x4CE024,
    0x4CE54C, 0x4CE5B0, 0x4CE610, 0x4CEBDC, 0x4CEC3C, 0x4CEC9C, 0x4CECFC, 0x4CED60, 0x4CEDC4, 0x4CEE28,
    0x4CEE8C, 0x4CEEF0, 0x4CF080, 0x4CF27C, 0x4CF340, 0x4CF3A0, 0x4CF400, 0x4CF460, 0x4CF4C4, 0x4CF528,
    0x4CFA78, 0x4CFADC, 0x4CFB3C, 0x4CFB9C, 0x4CFBFC, 0x4CFC5C, 0x4CFCBC, 0x4CFF58, 0x4D002C, 0x4D008C,
    0x4D0150, 0x4D026C, 0x4D02CC, 0x4D032C, 0x4D038C, 0x4D03EC, 0x4D073C, 0x4D1034, 0x4D1284, 0x4D1924,
    0x4D19F0, 0x4D1D54, 0x4D1FC8, 0x4D224C, 0x4D2644, 0x4D28BC, 0x4D2B34, 0x4D2CDC, 0x4D2EEC, 0x4D5658,
    0x4D5714, 0x4D5774, 0x4D5AEC, 0x4D5B4C, 0x4D5BAC, 0x4D5E4C, 0x4D5F7C, 0x4D5FE0, 0x4D6118, 0x4D6178,
    0x4D61D8, 0x4D6238, 0x4D6298, 0x4D62F8, 0x4D6358, 0x4D63B8, 0x4D6418, 0x4D6478, 0x4D64D8, 0x4D6538,
    0x4D6598, 0x4D65F8, 0x4D66C0, 0x4D6788, 0x4D67E8, 0x4D6BBC, 0x4D6C1C, 0x4D6E68, 0x4D6F84, 0x4D83DC,
    0x4D8440, 0x4DC6E4, 0x4DD890, 0x4DDA38, 0x4DDA98, 0x4DDE94, 0x4DDEF4, 0x4DDF54, 0x4DE3EC, 0x4DE500,
    0x4DE5BC, 0x4DE758, 0x4DE7B8, 0x4DE818, 0x4DE878, 0x4DE8D8, 0x4DE938, 0x4DE998, 0x4DE9F8, 0x4DEA58,
    0x4DEAB8, 0x4DEB18, 0x4DEB78, 0x4DEBD8, 0x4DEC38, 0x4DEC98, 0x4DECF8, 0x4DED58, 0x4DEDB8, 0x4DEE18,
    0x4DEE78, 0x4DEED8, 0x4E07FC, 0x4E085C, 0x4E08BC, 0x4E0EFC, 0x4E11B0, 0x4E12C4, 0x4E13D8, 0x4E14EC,
    0x4E1600, 0x4E1714, 0x4E2380, 0x4E2494, 0x4E25A8, 0x4E315C, 0x4E34E8, 0x4E35A0, 0x4E3708, 0x4E3890,
    0x4E3AC0, 0x4E3B30, 0x4E3B90, 0x4E3C54, 0x4E3CC4, 0x4E3D24, 0x4E3D88, 0x4E3DF8, 0x4E3E58, 0x4E3F1C,
    0x4E3F8C, 0x4E3FEC, 0x4E4B38, 0x4E5684, 0x4E59AC, 0x4E5B30, 0x4E5B90, 0x4E5BF0, 0x4E5C54, 0x4E5CB4,
    0x4E5D14, 0x4E5D78, 0x4E5DD8, 0x4E5E38, 0x4E5E9C, 0x4E5EFC, 0x4E5F5C, 0x4E65B0, 0x4E6610, 0x4E675C,
    0x4E67BC, 0x4E6820, 0x4E6880, 0x4E6944, 0x4E6A08, 0x4E6A6C, 0x4E6ACC, 0x4E6CF8, 0x4E7650, 0x4E76B0,
    0x4E7714, 0x4E7774, 0x4E77D8, 0x4E7838, 0x4E789C, 0x4E78FC, 0x4E7960, 0x4E79C0, 0x4E7A24, 0x4E7AF8,
    0x4E7B58, 0x4E7BBC, 0x4E7C1C, 0x4E7C80, 0x4E7CE0, 0x4E7D9C, 0x4E7DFC, 0x4E7E5C, 0x4E7EBC, 0x4E83AC,
    0x4E8410, 0x4E8470, 0x4E84D4, 0x4E8608, 0x4E8668, 0x4E86CC, 0x4E872C, 0x4E87A0, 0x4E8800, 0x4E8994,
    0x4E89F4, 0x4E8A68, 0x4E8AC8, 0x4E8B2C, 0x4E8C60, 0x4E8CC0, 0x4E8D84, 0x4E8E4C, 0x4E8EAC, 0x4E8F0C,
    0x4E8F6C, 0x4E9114, 0x4E9174, 0x4E91D8, 0x4E930C, 0x4E93D0, 0x4E9ABC, 0x4E9B74, 0x4E9C2C, 0x4E9CE4,
    0x4E9D9C, 0x4E9F0C, 0x4E9F70, 0x4E9FD0, 0x4EA034, 0x4EA094, 0x4EA598, 0x4EA5F8, 0x4EA658, 0x4EA78C,
    0x4EA8D0, 0x4EAAD8, 0x4EABB4, 0x4EAE24, 0x4EAE84, 0x4EAEE4, 0x4EAF44, 0x4EAFA4, 0x4EB004, 0x4EB064,
    0x4EB0C4, 0x4EB124, 0x4EB184, 0x4EB1E4, 0x4EB244, 0x4EB2A4, 0x4EB304, 0x4EB364, 0x4EB3C4, 0x4EB424,
    0x4EB484, 0x4EB4E8, 0x4EB548, 0x4EB5A8, 0x4EB608, 0x4EB668, 0x4EB6C8, 0x4EB728, 0x4EB788, 0x4EB7E8,
    0x4EB848, 0x4EB8A8, 0x4EB908, 0x4EB968, 0x4EB9C8, 0x4EBA28, 0x4EBA88, 0x4EBAE8, 0x4EBB48, 0x4EBBA8,
    0x4EBC08, 0x4EBD30, 0x4EBD90, 0x4EBDF0, 0x4EBE50, 0x4EBEB0, 0x4EBF10, 0x4EBF70, 0x4EBFD0, 0x4EC030,
    0x4EC090, 0x4EC1B0, 0x4EC210, 0x4EC270, 0x4EC2D0, 0x4EC330, 0x4EC390, 0x4EC3F0, 0x4EC450, 0x4EC4B0,
    0x4EC510, 0x4EC570, 0x4EC5D0, 0x4EC630, 0x4EC694, 0x4EC6F4, 0x4EC754, 0x4EC7B4, 0x4EC814, 0x4EC874,
    0x4EC8D4, 0x4EC934, 0x4EC994, 0x4EC9F4, 0x4ECA54, 0x4ECAB4, 0x4ECB14, 0x4ECC94, 0x4ECCF4, 0x4ECDB4,
    0x4ECE14, 0x4ECE74, 0x4ED000, 0x4ED064, 0x4ED0C8, 0x4ED2D4, 0x4ED66C, 0x4ED754, 0x4ED7B8, 0x4ED874,
    0x4ED8D8, 0x4EDAC0, 0x4EDB20, 0x4EDB80, 0x4EDBE0, 0x4EDC40, 0x4EDCA0, 0x4EDD04, 0x4EDD68, 0x4EDDCC,
    0x4EDF70, 0x4EDFD4, 0x4EE038, 0x4EE178, 0x4EE240, 0x4EE318, 0x4EE378, 0x4EE3D8, 0x4EE438, 0x4EE498,
    0x4EE4F8, 0x4EE558, 0x4EE5B8, 0x4EE618, 0x4EE678, 0x4EE6D8, 0x4EE738, 0x4EE798, 0x4EE7F8, 0x4EE85C,
    0x4EE8C0, 0x4EE924, 0x4EE988, 0x4EEB30, 0x4EEB94, 0x4EEE58, 0x4EEF94, 0x4EF06C, 0x4EF144, 0x4EF1A8,
    0x4EF35C, 0x4EF3BC, 0x4EF508, 0x4EF5E0, 0x4EF954, 0x4EF9C4, 0x4EFA24, 0x4EFA84, 0x4EFBB0, 0x4EFC10,
    0x4EFD88, 0x4EFE44, 0x4EFEFC, 0x4F00F0, 0x4F0150, 0x4F0398, 0x4F03F8, 0x4F045C, 0x4F04BC, 0x4F0948,
    0x4F0A24, 0x4F0B64, 0x4F0C40, 0x4F0D80, 0x4F0E5C, 0x4F10BC, 0x4F111C, 0x4F12B0, 0x4F1310, 0x4F14B0,
    0x4F15EC, 0x4F1780, 0x4F18BC, 0x4F19FC, 0x4F1AD8, 0x4F1CE8, 0x4F1E2C, 0x4F2048, 0x4F218C, 0x4F2264,
    0x4F23A4, 0x4F2540, 0x4F2684, 0x4F275C, 0x4F2838, 0x4F2A28, 0x4F2AF0, 0x4F2B50, 0x4F2C1C, 0x4F2C80,
    0x4F2CE4, 0x4F2DAC, 0x4F2E84, 0x4F2FC4,
]

TEXT_FLAGS_APPLE = bytes.fromhex(
    '00080808080004040404080000000000000000000000000000000000000000000000000000080000'
    '00000000000004000104000004040804040404040808000000080804000000000000000000000000'
    '00000400000808080800000000000000040400000004000400040004000400040004040004000400'
    '04000000000000000000000000000000000000000404040404040404040404040000040808080808'
    '08080808080808080808080808080800000808080808080808080808080808080808080000000400'
    '04040404040004040400040404040404040404040404040069082c2c2c2c2c080808080800000004'
    '04040408080808080808080808080808080808081808080808080808080808080808080808080808'
    '08080808080808080808080808080808080808080808080808080808080808080808080808088888'
    '88880000000004000000000000000000000000040000000000040004000400040004000400040000'
    '04040000000404000000040404040400000000000000000004000000000404040404040004000404'
    '040404040404040404040004040404080000000000040000')

WORDS = [   # 111
    (0x4CAA64, '000000ff', 'ffffff00'),
    (0x4CAA74, '4c4c4cff', '80808000'),
    (0x4CAA84, '4c4c4cff', 'ffffffff'),
    (0x4CAAB4, '666666ff', 'ffffff00'),
    (0x4CAAC4, '000000ff', 'ffffff00'),
    (0x4CAACC, '3c5e0000', '2f5e0000'),
    (0x4CAAD0, '10000000', '0e000000'),
    (0x4CAAD4, '000000ff', 'ffffff00'),
    (0x4CAB24, 'c8c8ffff', 'ffffff00'),
    (0x4CAB74, '2a2d1cff', 'ffffff00'),
    (0x4CAFC4, '000000ff', 'ffffff00'),
    (0x4CAFD4, '000000ff', 'ffffff00'),
    (0x4CAFE4, 'ffffffff', 'ffffff00'),
    (0x4CAFF4, '000000ff', 'ffffff00'),
    (0x4CB094, '000000ff', 'ffffff00'),
    (0x4CB214, '000000ff', 'ffffff00'),
    (0x4CB2E4, '000000ff', 'ffffff00'),
    (0x4CB2F4, 'ccccccff', '80808000'),
    (0x4CB304, '29292aff', '29292a00'),
    (0x4CB314, '29292aff', '29292a00'),
    (0x4CB32C, '3c5e0000', '365e0000'),
    (0x4CB330, '12000000', '0a000000'),
    (0x4CB33C, '3c5e0000', '365e0000'),
    (0x4CB340, '12000000', '0a000000'),
    (0x4CB34C, '3c5e0000', '365e0000'),
    (0x4CB350, '12000000', '0a000000'),
    (0x4CB364, '002c5bff', '00000000'),
    (0x4CB59C, '00000000', '24ffffff'),
    (0x4CCC88, '010a0000', '010a0100'),
    (0x4CFA40, '00000000', '24ffffff'),
    (0x4CFF20, '00000000', '24ffffff'),
    (0x4D730C, '0a580000', '00000000'),
    (0x4D7374, 'c35f0000', '00000000'),
    (0x4D73CC, 'fe630000', '00000000'),
    (0x4D7444, '00000000', '10ffffff'),
    (0x4D8B04, '18000000', 'f0000000'),
    (0x4D8B64, '18000000', 'f0000000'),
    (0x4D8C24, '18000000', 'f0000000'),
    (0x4D8C84, '18000000', 'f0000000'),
    (0x4D8CE4, '18000000', 'f0000000'),
    (0x4D8D44, '18000000', 'f0000000'),
    (0x4D8DA4, '18000000', 'f0000000'),
    (0x4D8E04, '18000000', 'f0000000'),
    (0x4D8E64, '18000000', 'f0000000'),
    (0x4DDAA8, '70614d42', '77617244'),
    (0x4DDAAC, '3b5f0000', 'ed550000'),
    (0x4DDADC, '18000000', 'f0000000'),
    (0x4DDB04, 'e3fe0000', '04580000'),
    (0x4DDB28, '28000000', '00000000'),
    (0x4DDB34, '00000000', '18000000'),
    (0x4DDB40, 'd8ffffff', '00000000'),
    (0x4DDE44, '90500000', '00000000'),
    (0x4DDEA4, '8f500000', '00000000'),
    (0x4DDF04, '8e500000', '00000000'),
    (0x4DE29C, '00080100', '00080000'),
    (0x4DE350, '00080100', '00080000'),
    (0x4DE3E8, '02000000', '00000000'),
    (0x4DE40C, '00080100', '00080000'),
    (0x4DE4FC, '02000000', '00000000'),
    (0x4DE520, '00080100', '00080000'),
    (0x4DE5B8, '02000000', '00000000'),
    (0x4DEEEC, '1c5f0000', '00000000'),
    (0x4DEEF0, '08000000', '00000000'),
    (0x4DEEF8, '000a0000', '00000000'),
    (0x4DEFC4, '1d5f0000', '00000000'),
    (0x4DEFC8, '08000000', '00000000'),
    (0x4DEFD0, '000a0000', '00000000'),
    (0x4DF0E8, '1c5f0000', '00000000'),
    (0x4DF0EC, '08000000', '00000000'),
    (0x4DF0F4, '000a0000', '00000000'),
    (0x4DF1C0, '1d5f0000', '00000000'),
    (0x4DF1C4, '08000000', '00000000'),
    (0x4DF1CC, '000a0000', '00000000'),
    (0x4DF2DC, '1c5f0000', '00000000'),
    (0x4DF2E0, '08000000', '00000000'),
    (0x4DF2E8, '000a0000', '00000000'),
    (0x4DF3B8, '1d5f0000', '00000000'),
    (0x4DF3BC, '08000000', '00000000'),
    (0x4DF3C4, '000a0000', '00000000'),
    (0x4DF4DC, '1c5f0000', '00000000'),
    (0x4DF4E0, '08000000', '00000000'),
    (0x4DF4E8, '000a0000', '00000000'),
    (0x4DF5B4, '1d5f0000', '00000000'),
    (0x4DF5B8, '08000000', '00000000'),
    (0x4DF5C0, '000a0000', '00000000'),
    (0x4E3908, '000a1000', '000a0400'),
    (0x4E3A20, '000a1000', '000a0400'),
    (0x4E9304, '0000defd', '00009e5e'),
    (0x4E9364, '0000dcfd', '00009f5e'),
    (0x4E9AB4, '0000ddfd', '00009e5e'),
    (0x4E9B6C, '0000ddfd', '00009e5e'),
    (0x4E9C24, '0000ddfd', '00009e5e'),
    (0x4E9CDC, '0000ddfd', '00009e5e'),
    (0x4E9D94, '0000ddfd', '00009e5e'),
    (0x4E9E4C, '0000ddfd', '00009e5e'),
    (0x4E9F04, '0000d8fd', '00009e5e'),
    (0x4ECD54, '88000000', '0c0c0000'),
    (0x4EF064, '00000000', '875e9e5e'),
    (0x4EFDA8, '00080100', '00080000'),
    (0x4EFE40, '02000000', '00000000'),
    (0x4EFE60, '00080100', '00080000'),
    (0x4EFEF8, '02000000', '00000000'),
    (0x4EFF18, '00080100', '00080000'),
    (0x4F04DC, '000a0100', '000a0000'),
    (0x4F053C, '00020100', '00020000'),
    (0x4F059C, '00020100', '00020000'),
    (0x4F05FC, '00020100', '00020000'),
    (0x4F065C, '00020100', '00020000'),
    (0x4F06BC, '00020100', '00020000'),
    (0x4F071C, '00020100', '00020000'),
    (0x4F3450, '00000000', '28ffffff'),
]

# The picture the full-screen 'Draw' element shows (its ID, a u16 in the word at DRAW_PICTURE). The
# theme used 21997 after making it a 320x240 black picture; Apple's 21997 is a small shadow, which
# showed nothing (device test 2026-12-07). 25024 is one of Apple's black 45x45 clock faces (a few
# pixels of hands): the test of whether the element stretches its picture over the screen.
# Version 2 (device test 2026-12-07): the element draws its picture at its own size, in its top left
# corner (no stretching). Version 3: back to 21997, which the extension feature exp-darkbg replaces
# with a 320x240 picture (BACKGROUND below).
DRAW_PICTURE = 0x4DDAAC
PICTURES = {1: 21997, 2: 25024, 3: 21997, 4: 21997, 5: 21997, 6: 21997, 7: 21997, 8: 21997}
VERSION = 8
# Version 7 (user, 2026-12-07: dark mode felt slower): the full-screen background was a picture element
# (class 0x1280, Apple's title bar element in layout 24506, made 240 rows high by the theme) showing
# the 320x240 picture 21997, copied on every redraw. Now that element is a 'Draw' element (class
# 0x5B80, same 84-byte record) with fill style 1, the firmware's black (see ART_FILL): a plain fill.
BACKGROUND_FILL = [(DRAW_PICTURE - 8, '80120000', '805b0000'),     # class: picture -> Draw
                   (DRAW_PICTURE + 12, '000a0000', '008a0000')]    # flags: fill style 1 (black)
# Version 8: the "Do not disconnect" / "OK to disconnect" picture (25561 / 25562, chosen by the code at
# 0x1E9A28) is the 100x100 picture element 0x643B (class 0x1280) of layout -353. That class's paint
# (0x139418) draws in mode 0x20 (multiplied: invisible on black) unless flags bit 0x2000000 (copy);
# the pictures themselves are made light on dark in the extension (RECOLOUR, 'negative-grey').
DND_COPY = [(0x4EFC94, '010a0000', '010a0002')]
# Version 4: Now Playing's album art box no longer shows white while the art loads. The art is a
# 'Draw' element (0x63C7 in layout 25525, 0x63C8 in 25528); without a picture its paint (0x12F21C ->
# 0x21ACAC -> 0x2193E0) fills it with fill style (flags bits 15-17) 2 = the colour at 0x10823394,
# which startup (0x25E7A8) sets to white; style 1 is the black one (0x108233A4: white, light grey,
# grey, dark grey, black). Version 4 set style 1 (black): the box stayed black and the art never
# showed (device test 2026-12-07): the fill is combined with the art by multiplying (white x art = art),
# as the scrub diamond. Version 5: style 0, no fill (0x2193E0 skips it): still black, art never showed:
# the art itself is drawn in mode 1 (0x12F270: flags bit 0x2000000 -> mode 0, else bit 3 -> 3, else 1),
# which multiplies it with what is under it (the black background). Version 6: no fill and mode 0
# (copy), as Apple's own third art element (0x63C8 in layout 24556: 01 0a 00 02).
ART_FILL = {4: [(0x4E38B0, '000a0100', '008a0000'),     # layout 25525, element 0x63C7
                (0x4E39C8, '010a0100', '018a0000')],    # layout 25528, element 0x63C8
            5: [(0x4E38B0, '000a0100', '000a0000'),
                (0x4E39C8, '010a0100', '010a0000')],
            6: [(0x4E38B0, '000a0100', '000a0002'),
                (0x4E39C8, '010a0100', '010a0002')]}

# The background picture (extension feature exp-darkbg): 4 bits a pixel (picture format 4, as Apple's
# own 4-bit pictures), 15 = black in iPodWizard's reading. Picture header (28 bytes): u32 format,
# u16 row bytes, u16 bits a pixel, u32 0, u32 0, u32 height, u32 width, u32 data length.
BACKGROUND_ID = 21997
BACKGROUND_SIZE = (320, 240)
BACKGROUND_LEVEL = 15


# Apple's pictures that stay light otherwise, recoloured when the extension is built, from the
# firmware's own pixels (nothing of Apple's is kept here). 'dark': a dark grey that keeps the picture's
# shading; 'flat': one dark grey (FLAT), so icons drawn on it match it exactly (device test
# 2026-12-07: on a shaded title bar their squares showed); 'accent': the accent colour with the
# picture's shading. All are RGB565 (format 0x565). The iPod's screen shows dark greys much lighter
# than a computer screen does, so the greys are darker than looks right on a Mac.
FLAT = 34        # (a neutral grey in RGB565 too: 4, 8, 4; and the 4-bit FLAT_LEVEL's grey)
FLAT_LEVEL = 13  # FLAT as a 4-bit level (255 - 17 * 13 = 34), for one-grey pictures
ICON_BRIGHT = 210     # the brightest channel of an accent-coloured icon (play state, scrub diamond)
RECOLOUR = {
    24379: 'dark',      # the title bar (320x24)
    24342: 'flat',      # the progress bar's track (316x20), also the scrub screen's (SCRUB_EDITS)
    24343: 'accent',    # the progress bar's fill (316x20)
    24375: 'accent',    # a light-blue fill (222x23)
    24350: 'dark',      # the scroll bar's track (11x157)
    24351: 'accent',    # the scroll bar's thumb (11x11)
}
# Small icons drawn on a white square: their white (and the white in their soft edges) becomes the
# colour of the dark picture they sit on ('on': the middle of that picture, once recoloured).
# Title bar icons: the background of each row gets the title bar's colour of the row it is drawn on.
# Their places in the title bar (24 rows) are in the layouts: the play state picture (element 25550)
# 4 rows down, the battery (group 25598/25599) 5, the Hold lock (element 24515) 4.
ICON_TOP = {**{k: 5 for k in range(24310, 24337)}, 24517: 5, 24518: 5,      # the battery
            24263: 4, 24264: 4,                                             # the Hold lock
            **{k: 4 for k in range(25552, 25560)}}                          # play, pause, ff, rewind
ICONS_ON_TITLE = sorted(ICON_TOP)
for _k in ICONS_ON_TITLE:
    RECOLOUR[_k] = ('icon', 24379, ICON_TOP[_k])
# The Hold lock (dark grey on white): light on the dark title bar (user, 2026-12-08), its shading kept
for _k in (24263, 24264):
    RECOLOUR[_k] = ('negative-icon', 24379, ICON_TOP[_k])
# The play state icons have soft edges blended into white: 'alpha' takes the white out of every pixel
# (colour to alpha) and blends what is left onto the dark colour, so the edges stay smooth (device
# test 2026-12-07: with 'icon' their edges looked jagged); 'accent-alpha' also turns their blue into
# the accent, as the selection bar (user, 2026-12-07). The battery keeps 'icon': its light grey body
# would turn see-through.
for _k in range(25552, 25560):
    RECOLOUR[_k] = ('accent-alpha', 24379, ICON_TOP[_k])
# The busy spinner (a ring of grey dashes on white, 16x16) the code draws in the play state's place
# while syncing (user's photo 2026-12-07): 'alpha-negative' takes the white out as 'alpha' and turns
# the dashes light, so they show on the dark title bar.
ICON_TOP[25565] = 4
# The rating row in Now Playing (user's photo 2026-12-07): a blue star (24279) and an empty dot (24280),
# 35x31 each on white, drawn on the black background: the star in the accent, the dot light.
RECOLOUR[24279] = ('accent-alpha', 'black')
RECOLOUR[24280] = ('alpha-disc', 'black')      # (pale on white: its highlight would turn see-through)
RECOLOUR[25565] = ('spinner', 24379, ICON_TOP[25565])   # (Apple's is pale and blocky: grainy on dark)
# "Do not disconnect" (the user's own picture or Apple's) and "OK to disconnect": light on dark (DND_COPY)
RECOLOUR[25561] = 'negative-grey'
RECOLOUR[25562] = 'negative-grey'
# The scrub diamond (only on the scrub screen, layout 24547). Apple's scrub control (class 0x3080, paint
# 0x1CF8DC) draws the diamond in 0x1CF208 with the blend mode the layout gives it (the record's byte
# +0x68, copied to the object's +0x154 by the constructor 0x1CFCDC, set with 0x210290): Apple's 1
# multiplies it with the track (device test 2026-12-07: over a white track it showed red, over a dark
# one black; until 2026-12-08 the scrub screen therefore kept Apple's light track). SCRUB_EDITS: mode
# 0 (copy, as the album art and "Do not disconnect"), and the fill on the dark track picture too, so the
# bar is one dark grey (FLAT) under the diamond, which is the accent on exactly that grey.
RECOLOUR[24355] = ('accent-alpha', 'flat')
# Apple's track and fill are 20 rows: the bar itself (rows 0-14, as high as the diamond) and a grey
# shadow under it for a white background (rows 15-19). On black the shadow rows are black (device test
# 2026-12-08: as dark grey they made the bar look taller, the diamond too high in it).
BAR_PICTURES, BAR_ROWS = (24342, 24343), 15
SCRUB_RECORD = 0x4DF538     # osos offset of that control's record (ID 0x63C2) in View 24547
SCRUB_EDITS = [(SCRUB_RECORD + 4 + 0x66, bytes.fromhex('175f'), bytes.fromhex('165f')),  # fill: 24343 -> 24342
               (SCRUB_RECORD + 4 + 0x68, bytes.fromhex('01'), bytes.fromhex('00'))]       # diamond: copy
# Black icons drawn on white, on the (black) background: shuffle, repeat (all, one) in Now Playing and
# the two speakers next to the volume bar. 'negative': inverted, so they are white lines and their
# white square becomes the background's black exactly (soft edges become the greys between).
for _k in (24265, 24266, 24267, 24282, 24283):
    RECOLOUR[_k] = 'negative'

# Where the recoloured pictures go (2026-12-08: the extension was 99% full). INPLACE: over Apple's own
# pictures, at Apple's place (each is exactly as long as Apple's, with the same header: only pixels
# change), so they take no room in the extension. Apple's pictures are saved first, on the iPod
# (.clickwheel/originals, scripts/originals.py) and the Mac, so switching dark mode off puts them back.
# EXTENSION_PICTURES stay in the extension: "Do not disconnect" (25561), because the dnd patch puts the
# user's own picture in that place (the extension recolours whichever is there). (Until 2026-12-08
# also the progress bar's track, while the scrub screen showed Apple's light one.)
EXTENSION_PICTURES = (25561,)
INPLACE = sorted(k for k in RECOLOUR if k not in EXTENSION_PICTURES)
# sha256 of Apple's INPLACE pictures (header included; iPod Video 1.3, the same on the 5G and 5.5G):
# tells Apple's from recoloured ones, and checks saved originals.
APPLE_SHA256 = {
    24263: '4a89f8b8d71d0146cd28f05217ebe1c4cd977fa069608a2da26eefe68d26e2ee',
    24264: 'cc6708c034ec96f3d780541c57bdfd51b39179af281c2d30b82e56039082801d',
    24265: 'e1df53cd1dd209a253aa5ac909bcf5a0780754e65c3a7ffedb968efc3873ee04',
    24266: 'f4aefce37a48599199ee2f74f862b89faa925736096f2fd81713a0bcadbaac6f',
    24267: '7af670a161e649c8cc12551a3b4b15960ce9224f4bb572c093ac3da7ff384efe',
    24279: 'bd4909832dcdebee2d8074ec8b9be4152aea88772eb81fa8a90276dcb0683029',
    24280: 'fd3ccace4c74836acaff54059334a9a77545ae9374f9369aeb51f67ebc18a254',
    24282: '0d53b7574803996f43426937431651642feddf874b7772c0d745834afc81a5e2',
    24283: '3842483313c1a9838afc34464f299e2ed27b36fd233eeb1f58b729056caf884c',
    24310: '39c8b46d192a68213f9adac6b4f21b7a45eb6262f67cbfb76e85bb8bce8c6234',
    24311: 'ec3d1ec99477df1ad39d2169c4a6868a2b8d32605b53c86c978ade33ab9798f6',
    24312: '04d5c16ce9c888397a0ca7b08231f954b3862ff460528e0e26c6df75c7aa936b',
    24313: 'cae15b55434476077c1a638ce48677c598febc133356aa0758484209e53a71bf',
    24314: '1a14069834ec7b9959372675f27e484f08d8abcbf5a38bc19c68464288dbb74e',
    24315: 'cd8ae80500a56f72febb64d9821d5144f2fb259c8f5529453f0713951a1fd420',
    24316: '45425f23c5c806a3b4e310494828beaca0112961d493df64bbcc9d40dc71852a',
    24317: 'fae1cf35bf727714beab3e278b5e7bd81670e9e6df4bd63354fd59fd2a499e41',
    24318: 'cd944a584114fcdf0217172469ca6c0805fb9a8949a8c22bc62c9befdc47eb0a',
    24319: '8a68698c4233f2d67324bc998220e58730d1300139447089cdeef082a6ccfd53',
    24320: '59ba3c83028b2b22ebe051d361a1cd8824a45dae3cd3afe9c3be91bf44bb04b8',
    24321: 'a5711c207a9dfa49fc15c3889a069001cf4311852a3e626b82bb8274c8b70629',
    24322: '054d020285a6a8175224a1f393687ec6725536ee7e6436f76ae61d230c865e1f',
    24323: 'a08b1cfac05d3c31e45948bb792880b7859ae46e3317e00059a6d31afc37b958',
    24324: 'cfd18983720469ea7ab61f6db41175ac8eb088672bbaa213119b9254f8cd237b',
    24325: '2185e0614979148b259ed7651f10143e3f8ddd66a2b93c4ea517dbcdb4f55983',
    24326: '9e0c35ec6ca8d7ab3f23dc4ec75b1c964b3c381407718eb7184c3088bca92ee0',
    24327: 'f9c145cce5a2d086ac0ca7f736523f60207f9c547895606ef215e71c3d3973ba',
    24328: '4f8858cf75460aeb36a6c7f3c085ae46d18fadfcb9ca5d55e8bc5d7965204bd3',
    24329: '9e44d4c8e4364ce2f40319688e74a0db632f666680c8606937f0bb40eba6a5e4',
    24330: '335346e3e96b6604c8cdf3a92bd2560af58ff85b56a7e1d619016d81004d784e',
    24331: 'e5e1df3b2bd718d845db866049f5bd3d0a5048e0491de53d0c11c0d88de46e36',
    24332: '6087f1554aea9d4ddaa3fb657bc3b700f90be1af87d9d4d257b1cab13836dbae',
    24333: '805580320b30bb2352cb13818f6c627c909ca2fed7b6d9929a02544a72690bc0',
    24334: '6bad4143a2b223b68aec06d739ee8596a5b7d3ea96bb4d0b5ecf24e2bd774642',
    24335: '17af5439fa723b074dc1939442893e3aa101413bc9662150121e508cf10ec451',
    24336: 'ec3d1ec99477df1ad39d2169c4a6868a2b8d32605b53c86c978ade33ab9798f6',
    24342: '4e071cc5df16ef3a713db967fa8fb98f0da1f1424ffbbd5050bf54cd4f06cd9b',
    24343: '78859e79c640b14c9728f96acbacac93b99a109c97dc6681c465ac0b82e30a25',
    24350: 'bd03120e2de5587484bb60ef32e13412aca76dc8a969ca3a0015aa7a8cf21957',
    24351: '03d6d5a0a75b6cef8fe1613991e607d808d0edecc864741ec9d7c058cd496b02',
    24355: '690cb0e525846b8afb18d6cad4c7c6099e490f64b9924182c64467cf228a9d84',
    24375: 'e0302292b8080e4b02e455550b6513a5378644a181a77011b8166a1f24e88734',
    24379: 'd1f42f4ed6b454c9bbcd44f81618fb2a61c79d7e4cefeaf1ec46293314139423',
    24517: '41a239d53cd4dceb88fa4f6761980dc6d0810f3ffa1ee86b28b11602964eaf4e',
    24518: '03ab995eb81256c468232ece939848389a99a25f4fb013174f32aa654f300b01',
    25552: '656ec40f8050de4f189681d114fea2b97b2cf001d3fd39262cccf31fb24f1dd0',
    25553: '74b1e61569cc8e8733d7c652e3fbf4690e704530502f963c5827449669d7ec88',
    25554: '8c01a7d0d44370d408d896e24ed5df296a363c229bcc0e543b8db9afaf665953',
    25555: 'a0ff85ff36c1e7848b90e8d038aa4aab3d7d140ec18135a4c471c915e80f4032',
    25556: '2e6dd10ad1f8c10f956f9ac1bf752cb52c0444d83d6978a99a998e200bc9bc0a',
    25557: 'f334cfc139c0904c33edc9810a18dd285a578fd959884fabda42926bb7f059dc',
    25558: 'ffd38dd48f5388976347917131d0c8c56ef62a776fad2e6226ab4444de46359b',
    25559: '464d1ce1f6360a445a8c5b2da0e5afdc800c2a2363d6838dccef332171aa3a17',
    25562: '4b71712c38f969a024d6a212d6d17465fc7c9b0c393c2978163a397f68f6af55',
    25565: '65fd370bfdcd8d9107785bc901359a6e2110088591c1e4e82610c70ee360046f',
}
def _row(picture, y):
    """The colour in the middle of row y of a picture: (r, g, b, its RGB565 value)."""
    import struct
    _, row, _, _, _, h, w, _ = struct.unpack_from('<IHHIIIII', picture)
    v = struct.unpack_from('<H', picture, 28 + min(y, h - 1) * row + w)[0]       # x = w // 2
    return (v >> 11) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v & 31) * 255 // 31, v


def _middle(picture):
    """The most common colour of a picture's middle rows: (r, g, b, its RGB565 value)."""
    import collections
    import struct
    _, row, _, _, _, h, w, _ = struct.unpack_from('<IHHIIIII', picture)
    v = collections.Counter(struct.unpack_from('<H', picture, 28 + y * row + 2 * x)[0]
                            for y in range(h // 3, h - h // 3) for x in range(w)).most_common(1)[0][0]
    return (v >> 11) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v & 31) * 255 // 31, v


def recolour(picture, mode, accent='blue', under=None):
    """Apple's RGB565 picture (header included) -> the same picture in the dark mode's colours.
    mode 'icon': white becomes `under` (r, g, b, RGB565), the colour the icon is drawn on, or
    under(y) for row y."""
    import struct
    fmt, row, bpp, _, _, h, w, n = struct.unpack_from('<IHHIIIII', picture)
    if fmt != 0x565 or bpp != 16 or len(picture) != 28 + n:
        raise ValueError(f'not an RGB565 picture: format 0x{fmt:x}')
    ar, ag, ab = ACCENTS[accent][:3]
    out = bytearray(picture)
    solid = set()
    if mode in ('alpha', 'accent-alpha', 'alpha-negative', 'alpha-disc'):
        # white highlights inside an icon are part of it, not see-through: a pixel whose eight
        # neighbours are all mostly icon stays solid
        def opacity(x, y):
            v = struct.unpack_from('<H', picture, 28 + y * row + 2 * x)[0]
            return max(255 - (v >> 11) * 255 // 31, 255 - (v >> 5 & 63) * 255 // 63, 255 - (v & 31) * 255 // 31) / 255
        op = [[opacity(x, y) for x in range(w)] for y in range(h)]
        solid = {(x, y) for y in range(1, h - 1) for x in range(1, w - 1)
                 if all(op[y + j][x + i] >= 0.5 for j in (-1, 0, 1) for i in (-1, 0, 1) if i or j)}
        if mode == 'alpha-disc':        # inside the disc is solid (its white highlight too)
            pts = [(x, y) for y in range(h) for x in range(w) if op[y][x] > 0]
            cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
            rad = max(((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 for x, y in pts)
            solid = {(x, y) for y in range(h) for x in range(w)
                     if ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 <= rad - 1.5}
    for y in range(h):
        und = under(y) if callable(under) else under
        for x in range(w):
            at = 28 + y * row + 2 * x
            v = struct.unpack_from('<H', picture, at)[0]
            r, g, b = (v >> 11) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v & 31) * 255 // 31
            lum = (299 * r + 587 * g + 114 * b) / 255000              # 0 .. 1
            if mode == 'dark':
                r = g = b = round(12 + 36 * lum)
            elif mode == 'flat':
                r = g = b = FLAT
            elif mode == 'negative-grey':   # grey pixels flip (black lines white, white black); colours stay
                sat = max(r, g, b) - min(r, g, b)
                if sat < 40:
                    r, g, b = 255 - r, 255 - g, 255 - b
            elif mode == 'negative':
                if v == 0xFFFF:                 # the white square: exactly the background
                    struct.pack_into('<H', out, at, 0)
                    continue
                r, g, b = 255 - r, 255 - g, 255 - b
            elif mode == 'accent-solid':
                # white stays white (multiplied, it vanishes); every other pixel is the accent with
                # Apple's shading. A grey accent is drawn dark: light grey wouldn't show on the track
                if v == 0xFFFF:
                    continue
                if max(ar, ag, ab) - min(ar, ag, ab) < 16:
                    r = g = b = round(40 + 60 * lum)
                else:
                    s = ICON_BRIGHT / max(ar, ag, ab, 1)
                    r, g, b = (min(255, round(c * s * (0.55 + 0.6 * lum))) for c in (ar, ag, ab))
            elif mode in ('alpha', 'accent-alpha', 'alpha-negative', 'alpha-disc'):
                # pixel = a * colour + (1 - a) * white: the least a that explains it (as GIMP's
                # "colour to alpha"), the colour that goes with it, then a * colour + (1 - a) * under
                a = 1.0 if (x, y) in solid else max(255 - r, 255 - g, 255 - b) / 255
                if a <= 0:
                    struct.pack_into('<H', out, at, und[3])
                    continue
                col = [255 - (255 - c) / a for c in (r, g, b)]
                if mode == 'alpha-disc':        # a pale disc: one mid-light grey, nearly opaque inside
                    col = [150, 150, 150]
                    a = min(1.0, a * 4)
                if mode == 'alpha-negative':    # dark becomes light: white, a little more opaque
                    col = [255, 255, 255]           # (Apple's dashes are mid-grey: half see-through)
                    a = min(1.0, a * 1.5)
                if mode == 'accent-alpha':      # the icon's colour becomes the accent, shading kept
                    cl = (299 * col[0] + 587 * col[1] + 114 * col[2]) / 255000
                    if max(col) - min(col) > 38:   # (brighter than the bars: it is small)
                        # the accent brought to one brightness, hue kept: dark accents (dark red,
                        # gray) would vanish on the dark bars
                        s = ICON_BRIGHT / max(ar, ag, ab, 1)
                        col = [min(255, c * s * (0.7 + 0.6 * cl)) for c in (ar, ag, ab)]
                r, g, b = (min(255, max(0, round(a * c + (1 - a) * u))) for c, u in zip(col, und[:3]))
            elif mode in ('icon', 'accent-icon', 'negative-icon'):
                if mode == 'accent-icon':       # the icon's own colours: the accent, with its shading
                    sat = (max(r, g, b) - min(r, g, b)) / 255
                    if sat > 0.15:
                        k = 0.55 + 0.6 * lum
                        r, g, b = (min(255, round(c * k)) for c in (ar, ag, ab))
                # how much white is mixed into this pixel: 0 for coloured or dark pixels, 1 for white
                # by brightness (near-white, 230 and up, counts as white: Apple's squares are not always
                # 255), less for coloured pixels: the icons' light shadows have a slight tint
                sat = max(r, g, b) - min(r, g, b)
                t = min(1.0, max(0.0, (lum * 255 - 120) / 110)) * (1 - min(1.0, max(0, sat - 40) / 60))
                if t >= 1:                      # all background: exactly the colour underneath
                    struct.pack_into('<H', out, at, und[3])
                    continue
                if mode == 'negative-icon':     # pixel = (1-t) icon + t white -> (1-t) inverted icon + t under
                    r, g, b = (min(255, max(0, round(255 - c + t * u))) for c, u in zip((r, g, b), und[:3]))
                else:
                    r, g, b = (min(255, max(0, round(c + t * (u - 255)))) for c, u in zip((r, g, b), und[:3]))
            else:
                k = 0.55 + 0.6 * lum
                r, g, b = (min(255, round(c * k)) for c in (ar, ag, ab))
            struct.pack_into('<H', out, at, (r * 31 // 255) << 11 | (g * 63 // 255) << 5 | b * 31 // 255)
    return bytes(out)


def pictures(apple, accent='blue', only=None):
    """{picture ID: picture bytes}: the recoloured pictures (only: just these IDs, e.g. INPLACE or
    EXTENSION_PICTURES). (Until 2026-12-07 also the 320x240 black background(); since dark mode
    version 7 the background is a black fill.) apple(ID) gives Apple's picture."""
    import struct
    out = {}
    for k, mode in RECOLOUR.items():
        if only is not None and k not in only:
            continue
        if isinstance(mode, tuple) and mode[0] == 'grey':
            # one grey: a 4-bit picture (as the background), a quarter of the room of Apple's 16-bit
            _, _, _, _, _, h, w, _ = struct.unpack_from('<IHHIIIII', apple(mode[2]))
            out[k] = grey_picture(w, h, FLAT_LEVEL)
        elif isinstance(mode, tuple) and mode[1] in ('white', 'black', 'flat'):
            under = {'white': (255, 255, 255, 0xFFFF), 'black': (0, 0, 0, 0),
                     'flat': (FLAT, FLAT, FLAT, rgb565(FLAT, FLAT, FLAT))}[mode[1]]
            out[k] = recolour(apple(k), mode[0], accent, under)
        elif isinstance(mode, tuple) and mode[0] == 'spinner':
            base = recolour(apple(mode[1]), RECOLOUR[mode[1]], accent)
            out[k] = spinner(apple(k), lambda y, base=base, top=mode[2]: _row(base, top + y))
        elif isinstance(mode, tuple):
            base = recolour(apple(mode[1]), RECOLOUR[mode[1]], accent)
            if len(mode) > 2:           # its place in that picture is known: row by row
                under = lambda y, base=base, top=mode[2]: _row(base, top + y)
            else:
                under = _middle(base)
            out[k] = recolour(apple(k), mode[0], accent, under)
        else:
            out[k] = recolour(apple(k), mode, accent)
        if k in BAR_PICTURES:                  # the shadow under the bar: black, as the background
            _, row, _, _, _, h, _, _ = struct.unpack_from('<IHHIIIII', out[k])
            out[k] = out[k][:28 + BAR_ROWS * row] + bytes((h - BAR_ROWS) * row)
    return out


def spinner(picture, under, spokes=8):
    """A busy spinner of the size of Apple's picture (header kept): `spokes` rounded white spokes with
    smooth edges (36x supersampled), on
    under(y) (r, g, b, RGB565), the title bar row it is drawn on. (2026-12-07: 12 thin spokes looked
    grainy on the iPod: at 16x16 a slanted spoke of one pixel breaks up.)"""
    import math
    import struct
    fmt, row, bpp, _, _, h, w, n = struct.unpack_from('<IHHIIIII', picture)
    out = bytearray(picture)
    cx, cy = (w - 1) / 2, (h - 1) / 2
    r0, r1, half = w * 0.21, w * 0.40, w * 0.078         # spoke centre line from r0 to r1, half width
    spk = [(math.cos(2 * math.pi * i / spokes - math.pi / 2), math.sin(2 * math.pi * i / spokes - math.pi / 2),
            1.0) for i in range(spokes)]          # (one brightness: a fade looked muddy at 16x16)
    for y in range(h):
        und = under(y)
        for x in range(w):
            cov = 0.0
            for sy in range(6):
                for sx in range(6):
                    px, py = x + (sx + 0.5) / 6 - 0.5 - cx, y + (sy + 0.5) / 6 - 0.5 - cy
                    for dx, dy, lum in spk:
                        t = min(max(px * dx + py * dy, r0), r1)
                        if math.hypot(px - t * dx, py - t * dy) <= half:
                            cov += lum
                            break
            a = cov / 36
            r, g, b = (round(a * 245 + (1 - a) * u) for u in und[:3])
            v = und[3] if a == 0 else (r * 31 // 255) << 11 | (g * 63 // 255) << 5 | b * 31 // 255
            struct.pack_into('<H', out, 28 + y * row + 2 * x, v)
    return bytes(out)


def rgb565(r, g, b):
    """As recolour() stores a pixel."""
    return (r * 31 // 255) << 11 | (g * 63 // 255) << 5 | b * 31 // 255


def grey_picture(w, h, level):
    """A w x h picture of one grey: 4 bits a pixel (format 4), level 0 white .. 15 black."""
    import struct
    row = (w * 4 + 31) // 32 * 4
    data = bytes([(level & 15) * 0x11]) * (row * h)
    return struct.pack('<IHHIIIII', 4, row, 4, 0, 0, h, w, len(data)) + data


def background():
    """{picture ID: picture bytes} for the extension."""
    return {BACKGROUND_ID: grey_picture(*BACKGROUND_SIZE, BACKGROUND_LEVEL)}


def edits(accent='blue', osos_start=0x4600, version=VERSION):
    """[(partition offset, Apple's bytes, new bytes)] for a model whose osos starts at osos_start.
    accent: a name in ACCENTS, or the colour bytes themselves (an earlier colour)."""
    new = accent if isinstance(accent, bytes) else ACCENTS[accent]
    out = []
    for o in GRADIENT:
        out.append((osos_start + o, APPLE_GRADIENT, new))
    for o, old in zip(TEXT_FLAGS, TEXT_FLAGS_APPLE):
        out.append((osos_start + o, bytes([old]), b'\x0c'))
    for o, old, nw in WORDS:
        nw = bytes.fromhex(nw)
        if o == DRAW_PICTURE:
            nw = PICTURES[version].to_bytes(2, 'little') + nw[2:]
        out.append((osos_start + o, bytes.fromhex(old), nw))
    if version >= 4:
        out += [(osos_start + o, bytes.fromhex(old), bytes.fromhex(nw))
                for o, old, nw in ART_FILL[min(version, 6)]]
    if version >= 7:
        out += [(osos_start + o, bytes.fromhex(old), bytes.fromhex(nw)) for o, old, nw in BACKGROUND_FILL]
    if version >= 8:
        out += [(osos_start + o, bytes.fromhex(old), bytes.fromhex(nw)) for o, old, nw in DND_COPY]
    return out
