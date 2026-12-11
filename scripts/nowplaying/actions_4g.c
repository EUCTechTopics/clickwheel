/* Now Playing menu (hold Center): native Browse for the iPod 4G 3.1.1, the counterpart of actions.c for
 * the iPod Video. Every address is from docs/REVERSE_ENGINEERING.md ("iPod 4G 3.1.1", "Stage 2a") and is
 * checked in the emulator (tests/native/test_4g_native.py).
 *
 * The music screen's four select methods (scripts: MUSIC.0xE8 artist, 0xE9 composer, 0xEA album, 0xEB
 * genre; the native table's words 0x1E0060..6C) are pointed here. Ordinary rows go straight to Apple's
 * select functions. Negative "operations" come only from the added scripts, as on the Video:
 *   -2 is there a name to browse to (nothing changes), -3 browse to it, -8 did that browse find the
 *   name's row (then the title can show the name itself).
 * The browse is what picking the name from Apple's own list does: the music screen's selections are reset
 * (Apple's 0xC6198, the scripts' MUSIC.0xE2), Apple builds the list, the playing song's name is looked up
 * in it, and Apple's own select function gets that row. Nothing is kept between calls.
 * Built by tools/build_nowplaying.py into actions_4g.bin (committed); no data or bss sections.
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
#define W(p,o) (*(u32 *)((u8 *)(p)+(o)))
#define F(a,t) ((t)(a))

enum { ARTIST, COMPOSER, ALBUM, GENRE };

/* Per category: the track's name getter (track, buffer), Apple's count function (builds the list, returns
 * its length), the name of row i (query, i, buffer), Apple's select function (ui, row) and the music
 * screen's field for its selected row. */
struct kind { u32 getter, count, name_at, select, row; };
static const struct kind KIND[4] = {
    {0x785f0, 0x7157c, 0x6e60c, 0xc560c, 0x1828},     /* artist */
    {0x786d4, 0x71680, 0x6e774, 0xc593c, 0x182c},     /* composer */
    {0x785a4, 0x714f8, 0x6e5d0, 0xc5430, 0x1830},     /* album */
    {0x78840, 0x7170c, 0x6e81c, 0xc5ffc, 0x1834},     /* genre (label) */
};

/* The playing track: the playing entry [[query]+4]+0x2A8 holds the playing list (query+0x44) in its first
 * word and the track at +0x20 (as Apple's 0x6BAB4 and 0xA8F1C read them). */
static u8 *playing_track(u8 *query) {
    u8 *list=(u8 *)W(query,0x44), *base=(u8 *)W(query,0);
    if (!list || !base || !W(base,4)) return 0;
    u8 *entry=(u8 *)W((u8 *)W(base,4),0x2a8);
    if (!entry || W(entry,0)!=(u32)list) return 0;
    return (u8 *)W(entry,0x20);
}

/* The row (1-based) of `name` (length-prefixed UTF-16) in Apple's list; 0 if it isn't there. */
static u32 find_row(u8 *query, const struct kind *k, const u16 *name, u16 *scratch) {
    u32 count=F(k->count,u32 (*)(u8 *))(query);
    for (u32 i=0;i<count;++i) {
        scratch[0]=0;
        F(k->name_at,void (*)(u8 *,u32,u16 *))(query,i,scratch);
        if (scratch[0]!=name[0]) continue;
        u32 j=1;
        while (j<=name[0] && scratch[j]==name[j]) ++j;
        if (j>name[0]) return i+1;
    }
    return 0;
}

static int browse(u8 *ui, int operation, int kind) {
    const struct kind *k=&KIND[kind];
    if (operation==-8) return ui && (int)W(ui,k->row)>0;   /* did the browse find the name's row? */
    u8 *query=ui?(u8 *)W(ui,0x1c):0;
    u8 *track=query?playing_track(query):0;
    if (!track) return 0;
    u16 name[256];
    name[0]=0;
    F(k->getter,void (*)(u8 *,u16 *))(track,name);
    if (!name[0] || name[0]>255) return 0;
    if (operation==-2) return 1;
    /* As picking it from Apple's list: no selections first, then the name's row in the whole list. */
    F(0xc6198,void (*)(u8 *))(ui);
    u16 scratch[256];
    u32 row=find_row(query,k,name,scratch);
    if (!row) return 0;
    return F(k->select,int (*)(u8 *,int))(ui,(int)row);
}

int actions4g_artist(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,ARTIST);
    return F(0xc560c,int (*)(u8 *,int))(ui,operation);
}
int actions4g_composer(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,COMPOSER);
    return F(0xc593c,int (*)(u8 *,int))(ui,operation);
}
int actions4g_album(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,ALBUM);
    return F(0xc5430,int (*)(u8 *,int))(ui,operation);
}
int actions4g_genre(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,GENRE);
    return F(0xc5ffc,int (*)(u8 *,int))(ui,operation);
}
