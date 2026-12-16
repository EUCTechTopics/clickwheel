/* Now Playing menu (hold Center): native Browse for the iPod 4G 3.1.1, the counterpart of actions.c for
 * the iPod Video. Every address is from docs/REVERSE_ENGINEERING.md ("iPod 4G 3.1.1", "Stage 2a") and is
 * checked in the emulator (tests/native/test_4g_native.py).
 *
 * The music screen's four select methods (scripts: MUSIC.0xE8 artist, 0xE9 composer, 0xEA album, 0xEB
 * genre; the native table's words 0x1E0060..6C) are pointed here. Ordinary rows go straight to Apple's
 * select functions. Negative "operations" come only from the added scripts, as on the Video:
 *   -2 is there a name to browse to (nothing changes), -3 browse to it, -8 did that browse find the
 *   name's row (then the title can show the name itself),
 *   -16 - n (album method only) select row n of the Now Playing menu, if it is the list in focus: the
 *   screen a Browse goes back to shows the menu on that Browse's row,
 *   -5 (album method) which copy of the menu shows: with Add to On-The-Go, with Remove from On-The-Go (the
 *   song plays from On-The-Go) or without either; -6 add the playing song to On-The-Go, -7 remove it.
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

/* The Now Playing menu's list (Menu 0x7102, nowplaying.MENU) in focus: the renderer (Apple's 0x6C280: the
 * object of group 0x2500) holds it at +0x24 once its screen script has shown it (0x74A: the renderer's
 * 0xDD19C gives the new view's first list the focus). A list (class 0x1800; Apple's 0x5D4E4 checks the
 * class) holds its menu's id at +0x1C and its rows' widget at +0x90; slot 0x140 of its table is Apple's
 * 0xC60AC: the row widget's setter (0xC6070, clamped to the rows there are), then the list's update. */
static int select_menu_row(int row) {
    u8 *renderer=F(0x6c280,u8 *(*)(void))();
    u8 *list=renderer?(u8 *)W(renderer,0x24):0;
    if (!list || !F(0x5d4e4,u8 *(*)(u8 *,u32))(list,0x1800)) return 0;
    u16 menu=*(u16 *)(list+0x1c);              /* the menu's three copies: Add, Remove, neither */
    if ((menu!=0x7102 && menu!=0x7109 && menu!=0x710c) || !W(list,0x90)) return 0;
    u8 *table=(u8 *)W(list,0);
    F(table+W(table,0x140),void (*)(u8 *,int))(list,row);
    return 1;
}

/* On-The-Go, as Apple's own "add the selected row" (0xB1C0C) does it: the On-The-Go playlist is query+0x48
 * (the playing list +0x44); a playlist is valid when Apple's 0xAA4F4 says so (its tag 'plst'); its entries
 * counted at [+0x24]+0x2E, at most 1000; Apple's 0x47EA4(entry, playlist, 0, 0) adds a copy of an entry
 * (the Video's 0x93504), 0x515E0(entry) removes one (the Video's 0x95958: it tells the player first), then
 * 0xAA490(playlist) (the Video's 0xAD504) and the lists built from it are dropped (0x9129C, 0x912C4). After
 * a change [[query]]+0xB46 = 1, so the iPod saves it; 0xE0DE4(ui) updates Now Playing (its "n of m").
 * The song is the playing entry (playing_track's), not a copy: duplicates are distinct entries. */
struct context { u8 *query,*list,*otg,*entry; int removing; };
static int current(u8 *ui, struct context *c) {
    if (!ui || !(c->query=(u8 *)W(ui,0x1c))) return 0;
    u8 *base=(u8 *)W(c->query,0);
    c->list=(u8 *)W(c->query,0x44);
    c->otg=(u8 *)W(c->query,0x48);
    if (!base || !W(base,4) || !c->list || !c->otg) return 0;
    if (!F(0xaa4f4,int (*)(u8 *))(c->list) || !F(0xaa4f4,int (*)(u8 *))(c->otg) || !W(c->otg,0x24)) return 0;
    c->entry=(u8 *)W((u8 *)W(base,4),0x2a8);
    if (!c->entry || W(c->entry,0)!=(u32)c->list || !W(c->entry,0x20) || (c->entry[0x1d]&1)) return 0;
    c->removing=c->list==c->otg;
    return 1;
}

static int otg(u8 *ui,int operation) {
    struct context c;
    int valid=current(ui,&c);
    if (operation==-5) return valid?(c.removing?0x7107:0x7100):0x710a;
    if (!valid || c.removing!=(operation==-7)) return 0;
    if (operation==-6) {
        if (*(u16 *)((u8 *)W(c.otg,0x24)+0x2e)>=1000) return 0;
        if (!F(0x47ea4,u8 *(*)(u8 *,u8 *,int,int))(c.entry,c.otg,0,0)) return 0;
    } else {
        if (F(0x515e0,int (*)(u8 *))(c.entry)) return 0;          /* (the entry is gone after this) */
        F(0xaa490,void (*)(u8 *))(c.otg);
        F(0x9129c,void (*)(u8 *))(c.query);
        F(0x912c4,void (*)(u8 *))(c.query);
    }
    ((u8 *)W(c.query,0))[0xb46]=1;
    F(0xe0de4,void (*)(u8 *))(ui);
    return 1;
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
    if (operation<=-16 && operation>-32) return select_menu_row(-16-operation);
    if (operation>=-7 && operation<=-5) return otg(ui,operation);
    return F(0xc5430,int (*)(u8 *,int))(ui,operation);
}
int actions4g_genre(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,GENRE);
    return F(0xc5ffc,int (*)(u8 *,int))(ui,operation);
}

/* The catalog order (patch.py --catalog on the 4G, an extension feature): a label's albums by catalog
 * number, as the iPod Video's (docs/DEVELOPERS.md, "--catalog"). Finder's sorted lists load into the
 * playlist at +0x264 + slot * 4; scripts/catalog_list.py adds sort number 24, which the 4G's loader puts in
 * slot 0x24 (+0x2F4), as the Video's. A label is selected when the query's genre filter (+0x70, u16 length)
 * isn't empty. */

/* Apple's browse-list builder (0x4A1D0) picks the album list with mov r11, #6 at 0x4A224; that
 * instruction calls this instead (r5 the query, r8 the playlist; only r11 and the flags change, and the
 * builder sets its flags again right after). */
__attribute__((naked)) void catalog4g_albums(void) {
    __asm__ volatile(
        "ldrh   r11, [r5, #0x70]\n"     /* a label is selected? */
        "cmp    r11, #0\n"
        "ldrne  r11, [r8, #0x2f4]\n"    /* and the catalog list (slot 0x24) is there? */
        "cmpne  r11, #0\n"
        "movne  r11, #0x24\n"           /* then the catalog list */
        "moveq  r11, #6\n"              /* else the album list, as before */
        "mov    pc, lr\n");
}

/* Song lists (a label's albums' songs, and what plays from them) take their list from Apple's category
 * switch (0x79418: query+0xA74, category 3 = albums -> slot 6); its first instruction jumps here. For
 * albums with a label selected and the catalog list there: slot 0x24; otherwise Apple's switch, from its
 * first instruction. Every register but r0 is kept (callers keep values in r1-r3 across it). */
__attribute__((naked)) void catalog4g_songs(void) {
    __asm__ volatile(
        "push   {r1, r2, r3, r4, r12, lr}\n"
        "mov    r4, r0\n"               /* the query */
        "ldr    r1, [r4, #0xa74]\n"
        "cmp    r1, #3\n"               /* albums? */
        "bne    1f\n"
        "ldrh   r1, [r4, #0x70]\n"      /* a label selected? */
        "cmp    r1, #0\n"
        "beq    1f\n"
        "bl     apple_playlist\n"       /* the playlist the lists come from (0x6BDAC(query)) */
        "cmp    r0, #0\n"
        "ldrne  r0, [r0, #0x2f4]\n"
        "cmpne  r0, #0\n"
        "beq    1f\n"
        "mov    r0, #0x24\n"
        "pop    {r1, r2, r3, r4, r12, pc}\n"
        "1:\n"
        "mov    r0, r4\n"
        "pop    {r1, r2, r3, r4, r12, lr}\n"
        "ldr    r0, [r0, #0xa74]\n"     /* Apple's first instruction */
        "b      apple_category_switch\n");   /* and the rest of Apple's switch (0x7941C) */
}
