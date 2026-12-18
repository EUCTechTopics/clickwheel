/* Now Playing menu (hold Center): native Browse for the iPod 1G 1.5, the counterpart of actions_4g.c (the 4G's
 * Browse, which this follows line by line). Every address is from docs/REVERSE_ENGINEERING.md ("iPod 1G") and
 * is checked in the emulator (tests/native/test_1g_native.py).
 *
 * The music screen's four select methods (scripts: MUSIC.0xD0 artist, 0xD1 composer, 0xD2 album, 0xD3 genre;
 * the method table's words 0x2164D4..E0) are pointed here. Ordinary rows go straight to Apple's select
 * functions. Negative "operations" come only from the added scripts:
 *   -2 is there a name to browse to (nothing changes), -3 browse to it, -8 did that browse find the
 *   name's row (then the title can show the name itself); -16 the menu's top row (album only).
 * The browse is what picking the name from Apple's own list does: the music screen's selections are reset
 * (Apple's 0x5BB2C), Apple builds the list, the playing song's name is looked up in it, and Apple's own select
 * function gets that row. Nothing is kept between calls.
 * Built by tools/build_nowplaying.py into actions_1g.bin (committed); no data or bss sections.
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
#define W(p,o) (*(u32 *)((u8 *)(p)+(o)))
#define F(a,t) ((t)(a))

enum { ARTIST, COMPOSER, ALBUM, GENRE };

/* Per category: the track's name getter (track, buffer), Apple's count function (builds the list, returns
 * its length), the name of row i (query, i, buffer), Apple's select function (ui, row) and the music
 * screen's field for its selected row (the 4G's - 0x214). */
struct kind { u32 getter, count, name_at, select, row; };
static const struct kind KIND[4] = {
    {0x6f494, 0x35b68, 0x35ca8, 0x5bd10, 0x1614},     /* artist (track +0x28) */
    {0x6f444, 0x35b98, 0x35ce4, 0x5bd84, 0x1618},     /* composer (track +0x34) */
    {0x6f480, 0x35bc8, 0x35d20, 0x5bdf8, 0x161c},     /* album (track +0x30) */
    {0x6f46c, 0x35b38, 0x35c6c, 0x5be74, 0x1620},     /* genre / label (track +0x38) */
};

/* The playing track: the playing entry [[query]+4]+0x2AC holds the playing list (query+0x48) in its first
 * word and the track at +0x20 (as Apple's position function 0x364A8 reads them). */
static u8 *playing_track(u8 *query) {
    u8 *list=(u8 *)W(query,0x48), *base=(u8 *)W(query,0);
    if (!list || !base || !W(base,4)) return 0;
    u8 *entry=(u8 *)W((u8 *)W(base,4),0x2ac);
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
    F(0x5bb2c,void (*)(u8 *))(ui);
    u16 scratch[256];
    u32 row=find_row(query,k,name,scratch);
    if (!row) return 0;
    return F(k->select,int (*)(u8 *,int))(ui,(int)row);
}

int actions1g_artist(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,ARTIST);
    return F(0x5bd10,int (*)(u8 *,int))(ui,operation);
}
int actions1g_composer(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,COMPOSER);
    return F(0x5bd84,int (*)(u8 *,int))(ui,operation);
}
/* The Now Playing menu's list in focus gets its top row (the 4G's select_menu_row): the renderer (the object of
 * group 0x2500: Apple's lookup 0x14CCC, then the class check 0x12D030) holds the focused list at +0x24 (its
 * setter 0x23B28, slot 0x16C); a list (class 0x1800) has its rows' widget at +0x90, and slot 0x140 of its
 * table is Apple's 0x9FFB4: the row widget's setter (slot 0x110, clamped), then the list's update. The 1G's
 * menu loader keeps no menu id (the 4G checks it), so this is only called right after the menu is shown. */
static int select_top_row(void) {
    u8 *(*cast)(u8 *,u32)=F(0x12d030,u8 *(*)(u8 *,u32));
    u8 *renderer=cast(F(0x14ccc,u8 *(*)(u32))(0x2500),0x2500);
    u8 *list=renderer?(u8 *)W(renderer,0x24):0;
    if (!list || !cast(list,0x1800) || !W(list,0x90)) return 0;
    u8 *table=(u8 *)W(list,0);
    F(table+W(table,0x140),void (*)(u8 *,int))(list,0);
    return 1;
}

int actions1g_album(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,ALBUM);
    if (operation==-16) return select_top_row();
    return F(0x5bdf8,int (*)(u8 *,int))(ui,operation);
}
int actions1g_genre(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,GENRE);
    return F(0x5be74,int (*)(u8 *,int))(ui,operation);
}
