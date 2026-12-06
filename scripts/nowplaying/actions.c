/* Now Playing menu (hold Center): native helpers for the iPod Video 1.3 firmware (5G and 5.5G).
 *
 * Ported from iPod Enhanced (github.com/sd-zhang/ipod-enhanced, targets/ipod55g/actions.c),
 * Copyright (c) 2026 sd-zhang, MIT License (see THIRD_PARTY_NOTICES.txt). Clickwheel adds Browse
 * Label (genre: field +0x40, getter 0x9FB8C, filter +0x28, mode 3; select 0x1E8E80, setter 0xB2810)
 * and Browse Composer: the composer of the playing track (record field +0x3C, getter 0x9F9D4), the query's
 * composer filter (+0x428) and mode 7, next to artist (+0x2C, 0x9F8F0, +0x228, 5) and album
 * (+0x34, 0x9F8A4, +0x628, 9); found in the track filter at 0x1142A8 and the select handlers
 * 0x1E969C / 0x1EA5EC / 0x1E8E04 (docs/REVERSE_ENGINEERING.md).
 *
 * The four music-screen select methods (selectors 0x10F artist, 0x110 composer, 0x111 album, 0x112
 * genre) are
 * pointed here. Ordinary (non-negative) rows go straight to Apple's methods. Negative "operations"
 * come only from the added scripts:
 *   -2 is there a name to browse to (nothing changes), -3 browse to it, -8 did that browse find the
 *   name's row in Apple's list (then the title can show the name itself),
 *   -4 are the parents (Actions -> Now Playing -> Home) the plain ones (no rebuild needed),
 *   -5 which actions view (Add / Remove / no On-The-Go), -6 add to On-The-Go, -7 remove.
 * Nothing is kept between calls: no pointers to tracks, queries, playlists or menus.
 * Built by tools/build_nowplaying.py into actions.bin (committed); no data or bss sections.
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
#define W(p,o) (*(u32 *)((u8 *)(p)+(o)))
#define H(p,o) (*(u16 *)((u8 *)(p)+(o)))
#define F(a,t) ((t)(a))

enum { ARTIST, COMPOSER, ALBUM, GENRE };

/* Per category: the track field (a name id), its getter, Apple's count function (builds the list of
 * name ids), the list's array and count in the query, the selected row in the music screen (its title
 * property shows that row's name), the query's name filter and the mode. */
struct kind { u32 field, getter, count, array, size, name_at, row, filter, mode; };
static const struct kind KIND[4] = {
    {0x2c, 0x9f8f0, 0x9dec4, 0xc48, 0xc50, 0x9cabc, 0x3f0, 0x228, 5},     /* artist */
    {0x3c, 0x9f9d4, 0x9df68, 0xc54, 0xc5c, 0x9ccc4, 0x3f4, 0x428, 7},     /* composer */
    {0x34, 0x9f8a4, 0x9de88, 0xc60, 0xc6c, 0x9c9fc, 0x3f8, 0x628, 9},     /* album */
    {0x40, 0x9fb8c, 0x9df94, 0xc3c, 0xc44, 0x9ce04, 0x3fc, 0x28, 3},      /* genre (label) */
};

/* The row of `name` (length-prefixed UTF-16) in Apple's list for this category, 0 (All) if absent.
 * The list holds one name id per distinct name: first the track's own id, else the same name. */
static int find_row(u8 *query, const struct kind *k, u32 id, const u16 *name, u16 *scratch) {
    u32 count=F(k->count,u32 (*)(u8 *))(query);
    u32 *ids=(u32 *)W(query,k->array);
    if (!ids || count!=W(query,k->size)) return 0;
    for (u32 i=0;i<count;++i) if (ids[i]==id) return (int)i+1;
    for (u32 i=0;i<count;++i) {
        if (F(k->name_at,int (*)(u8 *,u32,u16 *))(query,i,scratch) || scratch[0]!=name[0]) continue;
        u32 j=1;
        while (j<=name[0] && scratch[j]==name[j]) ++j;
        if (j>name[0]) return (int)i+1;
    }
    return 0;
}

static int safe_parents(void) {
    u8 *app=F(0x1d30d8,u8 *(*)(void))();
    if (!app) return 0;
    u8 *history=(u8 *)W(app,0xe0);
    if (!history || W(history,0)!=0x6670b4 || history[8]) return 0;
    u8 *node=(u8 *)W(history,4);
    /* Reuse only the complete, ordinary Actions -> NP -> Home chain.
     * Old library parents still require the stock unwind/cleanup path. */
    for (u32 i=0;i<3;++i) {
        u32 script=i==0?5094:i==1?4244:4002;
        if (!node || W(node,0)!=0x66dbf0 || node[0x1c] || node[0x1d] ||
            W(node,0x24)!=script*4+2) return 0;
        node=(u8 *)W(node,0x10);
    }
    return !node;
}

static int browse(u8 *ui, int operation, int kind) {
    const struct kind *k=&KIND[kind];
    if (operation==-8) return ui && (int)W(ui,k->row)>0;   /* did the browse find the name's row? */
    if (!ui || !W(ui,0x1c) || W(ui,0x28)!=0x676608 ||
        !F(0x255c60,int (*)(u8 *))(ui+0x28)) return 0;
    u16 name[256];
    u8 *track=(u8 *)W(ui,0x2c), *query=(u8 *)W(ui,0x1c);
    if (F(k->getter,int (*)(u8 *,u16 *))(track,name) || !name[0] || name[0]>255) return 0;
    if (operation==-2) return 1;
    /* Native source selection clears all browse filters/indexes. Playback has
     * its own SPlaylist (ui+0x20), never replaced by this browse operation. */
    if (F(0xb29b0,int (*)(u8 *,int))(query,0)) return 0;
    F(0xb2894,void (*)(u8 *,int,int))(query,1,3);
    F(0x1e7628,void (*)(u8 *,int))(ui,3);
    /* The name's row in Apple's own list (no filters now), as when it is picked there: Apple's count
     * function builds the list of name ids, the track holds the same id. Not found: row -1. */
    u16 scratch[256];
    int row=find_row(query,k,W(track,k->field),name,scratch);   /* row 0 is All: not found */
    if (!row) row=-1;
    if (kind==GENRE && row>0) {
        /* Found: Apple's own genre setter, as when the label is picked from its list (it copies the
         * row's name into the filter, records the row and drops the lists built without it). */
        if (F(0xb2810,int (*)(u8 *,int))(query,row-1)) return 0;
    } else {
        u16 *filter=(u16 *)(query+k->filter);
        for (u32 i=0;i<=name[0];++i) filter[i]=name[i];
        /* After a new filter, Apple's setters (0xB2620 artist, 0xB26CC composer, 0xB25A8 album,
         * 0xB2810 genre) drop the lists and caches built without it: the same calls, so the
         * album/song lists use the filter. The genre setter also drops the artist and composer lists. */
        if (kind==GENRE) {
            F(0xa34b8,void (*)(u8 *))(query);
            F(0xa3504,void (*)(u8 *))(query);
        }
        if (kind!=ALBUM) F(0xa3450,void (*)(u8 *))(query);
        F(0xa36b4,void (*)(u8 *))(query);
        F(0xa376c,void (*)(u8 *))(query);
        F(0xa37a8,void (*)(u8 *))(query);
    }
    for (u32 o=0xc0;o<=0xd0;o+=4) W(ui,o)=~0u;
    for (u32 o=0x3ec;o<=0x404;o+=4) W(ui,o)=~0u;
    W(ui,k->row)=(u32)row;
    ui[0x48d]=(u8)k->mode;
    return 1;
}

struct context { u8 *query,*base,*playing,*queue,*otg,*item; int removing; };
static int current(u8 *ui, struct context *c) {
    if (!ui || !(c->query=(u8 *)W(ui,0x1c)) ||
        !(c->playing=(u8 *)W(ui,0x20))) return 0;
    c->base=F(0x9bc6c,u8 *(*)(u8 *))(c->query);
    if (!c->base || !(c->queue=(u8 *)W(c->playing,4)) ||
        !(c->otg=(u8 *)W(c->base,0xce0)) ||
        !F(0xad56c,int (*)(u8 *))(c->queue) ||
        !F(0xad56c,int (*)(u8 *))(c->otg) ||
        W(c->queue,0xc)!=W(c->otg,0xc) || !W(c->otg,0x28) ||
        (int)W(c->playing,0x14)<0) return 0;
    /* The exact playing list entry is essential: duplicate songs are distinct.
     * Match the native SPlaylist accessor's shuffle and podcast order flags. */
    c->item=F(0x9c838,u8 *(*)(u8 *,int,int,u32))(c->queue,
        (c->queue[0xec]&1)?2:1,(c->queue[0xed]>>1)&1,W(c->playing,0x14));
    if (!c->item || W(c->item,0)!=(u32)c->queue ||
        !W(c->item,0x10) || !W(c->item,0x20) || (c->item[0x1d]&1)) return 0;
    c->removing=c->queue==c->otg;
    return 1;
}

static int otg(u8 *ui,int operation) {
    u32 scope[2];
    F(0x17ca6c,void (*)(u32 *))(scope);
    struct context c;
    int valid=current(ui,&c), success=0;
    if (operation==-5) {
        int view=valid?(c.removing?0x7107:0x7100):0x710a;
        F(0x17ca8c,void (*)(u32 *))(scope);
        return view;
    }
    if (!valid || c.removing!=(operation==-7) || !W(c.base,0xca0)) goto end;
    if (operation==-6) {
        if (H((u8 *)W(c.otg,0x28),0x32)>=1000) goto end;
        if (!F(0x93504,u8 *(*)(u8 *,u8 *,int,int))(c.item,c.otg,0,0)) goto end;
    } else {
        /* dpli notification runs before unlink/free. Do not touch item after. */
        if (F(0x95958,int (*)(u8 *))(c.item)) goto end;
        F(0xad504,void (*)(u8 *))(c.otg);
        F(0xa376c,void (*)(u8 *))(c.query);
        F(0xa37a8,void (*)(u8 *))(c.query);
    }
    ((u8 *)W(c.base,0xca0))[0xb76]=1;
    success=1;
end:
    F(0x17ca8c,void (*)(u32 *))(scope);
    if (success) {
        if (operation==-6) F(0x1ea6f8,void (*)(u8 *))(ui);
        else F(0x1e7f08,void (*)(u8 *))(ui);
    }
    return success;
}

int actions_artist(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,ARTIST);
    return F(0x1e969c,int (*)(u8 *,int))(ui,operation);
}
int actions_composer(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,COMPOSER);
    return F(0x1ea5ec,int (*)(u8 *,int))(ui,operation);
}
int actions_genre(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,GENRE);
    return F(0x1e8e80,int (*)(u8 *,int))(ui,operation);
}
int actions_album(u8 *ui,int operation) {
    if (operation==-2 || operation==-3 || operation==-8) return browse(ui,operation,ALBUM);
    if (operation==-4) return safe_parents();
    if (operation>=-7 && operation<=-5) return otg(ui,operation);
    return F(0x1e8e04,int (*)(u8 *,int))(ui,operation);
}
