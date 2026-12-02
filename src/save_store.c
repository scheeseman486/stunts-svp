/* Byte-serialized, bounded save records. No struct casts or native-endian data. */
#include "save_store.h"
static u16 get16(const u8 *p) { return ((u16)p[0]<<8)|p[1]; }
static u32 get32(const u8 *p) { return ((u32)get16(p)<<16)|get16(p+2); }
static void put16(u8 *p,u16 n) { p[0]=n>>8;p[1]=n; }
static void put32(u8 *p,u32 n) { put16(p,n>>16);put16(p+2,n); }
/* Reflected CRC-32 (0xedb88320), one update per SRAM byte. */
static const u32 crc_table[256]={
    0x00000000UL,0x77073096UL,0xee0e612cUL,0x990951baUL,0x076dc419UL,0x706af48fUL,0xe963a535UL,0x9e6495a3UL,
    0x0edb8832UL,0x79dcb8a4UL,0xe0d5e91eUL,0x97d2d988UL,0x09b64c2bUL,0x7eb17cbdUL,0xe7b82d07UL,0x90bf1d91UL,
    0x1db71064UL,0x6ab020f2UL,0xf3b97148UL,0x84be41deUL,0x1adad47dUL,0x6ddde4ebUL,0xf4d4b551UL,0x83d385c7UL,
    0x136c9856UL,0x646ba8c0UL,0xfd62f97aUL,0x8a65c9ecUL,0x14015c4fUL,0x63066cd9UL,0xfa0f3d63UL,0x8d080df5UL,
    0x3b6e20c8UL,0x4c69105eUL,0xd56041e4UL,0xa2677172UL,0x3c03e4d1UL,0x4b04d447UL,0xd20d85fdUL,0xa50ab56bUL,
    0x35b5a8faUL,0x42b2986cUL,0xdbbbc9d6UL,0xacbcf940UL,0x32d86ce3UL,0x45df5c75UL,0xdcd60dcfUL,0xabd13d59UL,
    0x26d930acUL,0x51de003aUL,0xc8d75180UL,0xbfd06116UL,0x21b4f4b5UL,0x56b3c423UL,0xcfba9599UL,0xb8bda50fUL,
    0x2802b89eUL,0x5f058808UL,0xc60cd9b2UL,0xb10be924UL,0x2f6f7c87UL,0x58684c11UL,0xc1611dabUL,0xb6662d3dUL,
    0x76dc4190UL,0x01db7106UL,0x98d220bcUL,0xefd5102aUL,0x71b18589UL,0x06b6b51fUL,0x9fbfe4a5UL,0xe8b8d433UL,
    0x7807c9a2UL,0x0f00f934UL,0x9609a88eUL,0xe10e9818UL,0x7f6a0dbbUL,0x086d3d2dUL,0x91646c97UL,0xe6635c01UL,
    0x6b6b51f4UL,0x1c6c6162UL,0x856530d8UL,0xf262004eUL,0x6c0695edUL,0x1b01a57bUL,0x8208f4c1UL,0xf50fc457UL,
    0x65b0d9c6UL,0x12b7e950UL,0x8bbeb8eaUL,0xfcb9887cUL,0x62dd1ddfUL,0x15da2d49UL,0x8cd37cf3UL,0xfbd44c65UL,
    0x4db26158UL,0x3ab551ceUL,0xa3bc0074UL,0xd4bb30e2UL,0x4adfa541UL,0x3dd895d7UL,0xa4d1c46dUL,0xd3d6f4fbUL,
    0x4369e96aUL,0x346ed9fcUL,0xad678846UL,0xda60b8d0UL,0x44042d73UL,0x33031de5UL,0xaa0a4c5fUL,0xdd0d7cc9UL,
    0x5005713cUL,0x270241aaUL,0xbe0b1010UL,0xc90c2086UL,0x5768b525UL,0x206f85b3UL,0xb966d409UL,0xce61e49fUL,
    0x5edef90eUL,0x29d9c998UL,0xb0d09822UL,0xc7d7a8b4UL,0x59b33d17UL,0x2eb40d81UL,0xb7bd5c3bUL,0xc0ba6cadUL,
    0xedb88320UL,0x9abfb3b6UL,0x03b6e20cUL,0x74b1d29aUL,0xead54739UL,0x9dd277afUL,0x04db2615UL,0x73dc1683UL,
    0xe3630b12UL,0x94643b84UL,0x0d6d6a3eUL,0x7a6a5aa8UL,0xe40ecf0bUL,0x9309ff9dUL,0x0a00ae27UL,0x7d079eb1UL,
    0xf00f9344UL,0x8708a3d2UL,0x1e01f268UL,0x6906c2feUL,0xf762575dUL,0x806567cbUL,0x196c3671UL,0x6e6b06e7UL,
    0xfed41b76UL,0x89d32be0UL,0x10da7a5aUL,0x67dd4accUL,0xf9b9df6fUL,0x8ebeeff9UL,0x17b7be43UL,0x60b08ed5UL,
    0xd6d6a3e8UL,0xa1d1937eUL,0x38d8c2c4UL,0x4fdff252UL,0xd1bb67f1UL,0xa6bc5767UL,0x3fb506ddUL,0x48b2364bUL,
    0xd80d2bdaUL,0xaf0a1b4cUL,0x36034af6UL,0x41047a60UL,0xdf60efc3UL,0xa867df55UL,0x316e8eefUL,0x4669be79UL,
    0xcb61b38cUL,0xbc66831aUL,0x256fd2a0UL,0x5268e236UL,0xcc0c7795UL,0xbb0b4703UL,0x220216b9UL,0x5505262fUL,
    0xc5ba3bbeUL,0xb2bd0b28UL,0x2bb45a92UL,0x5cb36a04UL,0xc2d7ffa7UL,0xb5d0cf31UL,0x2cd99e8bUL,0x5bdeae1dUL,
    0x9b64c2b0UL,0xec63f226UL,0x756aa39cUL,0x026d930aUL,0x9c0906a9UL,0xeb0e363fUL,0x72076785UL,0x05005713UL,
    0x95bf4a82UL,0xe2b87a14UL,0x7bb12baeUL,0x0cb61b38UL,0x92d28e9bUL,0xe5d5be0dUL,0x7cdcefb7UL,0x0bdbdf21UL,
    0x86d3d2d4UL,0xf1d4e242UL,0x68ddb3f8UL,0x1fda836eUL,0x81be16cdUL,0xf6b9265bUL,0x6fb077e1UL,0x18b74777UL,
    0x88085ae6UL,0xff0f6a70UL,0x66063bcaUL,0x11010b5cUL,0x8f659effUL,0xf862ae69UL,0x616bffd3UL,0x166ccf45UL,
    0xa00ae278UL,0xd70dd2eeUL,0x4e048354UL,0x3903b3c2UL,0xa7672661UL,0xd06016f7UL,0x4969474dUL,0x3e6e77dbUL,
    0xaed16a4aUL,0xd9d65adcUL,0x40df0b66UL,0x37d83bf0UL,0xa9bcae53UL,0xdebb9ec5UL,0x47b2cf7fUL,0x30b5ffe9UL,
    0xbdbdf21cUL,0xcabac28aUL,0x53b39330UL,0x24b4a3a6UL,0xbad03605UL,0xcdd70693UL,0x54de5729UL,0x23d967bfUL,
    0xb3667a2eUL,0xc4614ab8UL,0x5d681b02UL,0x2a6f2b94UL,0xb40bbe37UL,0xc30c8ea1UL,0x5a05df1bUL,0x2d02ef8dUL
};
static u32 crc_byte(u32 crc,u8 b) {
    return (crc>>8)^crc_table[(u8)(crc^b)];
}
static u32 checksum_header(const u8 *h,u16 header) {
    u32 crc=0xffffffffUL;
    for(u16 i=0;i<header-2;i++)crc=crc_byte(crc,(i>=20&&i<24)?0:h[i]);
    return crc;
}
#ifdef __m68k__
#include "save_crc_pair.inc"
#endif
static u32 checksum_bytes(SaveStore *s,u32 crc,u16 base,u16 length,const u8 *data) {
#ifdef __m68k__
    if(!data&&s->read==cartridge_save_read){
        const volatile u8 *source=cartridge_save_bytes(base);
        /* The two byte contributions are independent. Combining them takes
           one 16-bit shift instead of two long shifts on the 68000. */
        for(u16 pairs=length/2;pairs;pairs--,source+=4){
            u16 low=source[0]^((u8)crc);
            u16 high=source[2]^((u8)(crc>>8));
            crc=(crc>>16)^crc_pair_low[low]^crc_table[high];
        }
        if(length&1)crc=crc_byte(crc,*source);
        return crc;
    }
#endif
    for(u16 i=0;i<length;i++)crc=crc_byte(crc,data?data[i]:s->read(base+i));
    return crc;
}
static u32 checksum(SaveStore *s,const u8 *h,u16 header,u16 base,u16 length,const u8 *data) {
    return checksum_bytes(s,checksum_header(h,header),base+header,length,data)^0xffffffffUL;
}
static void read_bytes(SaveStore *s,u16 base,u8 *p,u16 n) {
#ifdef __m68k__
    if(s->read==cartridge_save_read){
        const volatile u8 *source=cartridge_save_bytes(base);
        for(u16 i=0;i<n;i++,source+=2)p[i]=*source;
        return;
    }
#endif
    for(u16 i=0;i<n;i++)p[i]=s->read(base+i);
}
static u16 write_bytes(SaveStore *s,u16 base,const u8 *p,u16 n) {
    for(u16 i=0;i<n;i++)if(!s->write(base+i,p[i]))return 0;return 1;
}
u16 save_name_valid(const char n[8]) {
    u16 ink=0;for(u16 i=0;i<8;i++) {
        u8 c=n[i];if(c!=' '&&(c<'A'||c>'Z')&&(c<'0'||c>'9'))return 0;
        if(c!=' ')ink=1;
    }return ink;
}
static u16 record_header_valid(const u8 *h,u16 committed) {
    if(h[0]!='S'||h[1]!='T'||h[2]!='R'||h[3]!='K'||h[4]!=1||h[5]>=SAVE_SLOTS)return 0;
    if(h[6]!=SAVE_TRACK&&h[6]!=SAVE_DELETED)return 0;
    if(committed&&(h[62]!=0xa5||h[63]!=0x5a))return 0;
    if(get16(h+32)!=(h[6]==SAVE_TRACK?SAVE_TRACK_BYTES:0))return 0;
    return h[6]!=SAVE_TRACK||save_name_valid((const char *)h+24);
}
static void read_track_header(SaveStore *s,u16 physical,u8 *h) {
    u16 base=physical*SAVE_RECORD_BYTES;
    read_bytes(s,base,h,SAVE_LAYOUT_TAG_OFFSET);
    read_bytes(s,base+62,h+62,2);
    /* The independent replay payload borrows padding that the original
       track CRC always saw as zeros. */
    for(u16 i=SAVE_LAYOUT_TAG_OFFSET;i<62;i++)h[i]=0;
}
static u16 record_valid(SaveStore *s,u16 physical,u8 h[64],u16 committed) {
    u16 base=physical*SAVE_RECORD_BYTES;read_track_header(s,physical,h);
    return record_header_valid(h,committed)&&checksum(s,h,64,base,get16(h+32),0)==get32(h+20);
}
static void clear_directory(SaveStore *s) {
    for(u16 i=0;i<SAVE_SLOTS;i++) {
        SaveSlot *p=s->slots+i;p->state=SAVE_EMPTY;p->physical=255;
        p->generation=p->revision_hi=p->revision_lo=0;
        for(u16 j=0;j<9;j++)p->name[j]=0;
    }
}
static void index_record(SaveStore *s,u16 physical,const u8 *h,u16 valid) {
    if(!valid) {
        /* Do not trust generations or revisions from a damaged record. */
        if(h[0]=='S'&&h[1]=='T'&&h[2]=='R'&&h[3]=='K'&&h[5]<SAVE_SLOTS&&s->slots[h[5]].state==SAVE_EMPTY)
            s->slots[h[5]].state=SAVE_DAMAGED;
        return;
    }
    SaveSlot *p=s->slots+h[5];u32 gen=get32(h+8);
    if(p->physical!=255&&(s32)(gen-p->generation)<=0)return;
    p->state=h[6];p->physical=physical;p->generation=gen;
    p->revision_hi=get32(h+12);p->revision_lo=get32(h+16);
    for(u16 j=0;j<8;j++)p->name[j]=h[24+j];p->name[8]=0;
}
void save_scan(SaveStore *s) {
    u8 h[64];clear_directory(s);
    for(u16 i=0;i<SAVE_RECORDS;i++) {
        u16 valid=record_valid(s,i,h,1);
        index_record(s,i,h,valid);
    }
}
#ifdef H40_OPTIONS
void save_directory_begin(SaveStore *s,SaveDirectoryScan *scan) {
    clear_directory(s);scan->record=scan->offset=0;scan->stamp=0;
}
/* Identify records already checked while Main was visible. Each committed
   header carries the CRC of its metadata and payload. */
static u32 directory_stamp(u32 previous,u32 checksum,u16 commit) {
    return ((previous<<5)|(previous>>27))^checksum^commit;
}
void save_directory_resume(SaveStore *s,SaveDirectoryScan *scan) {
    u32 stamp=0;
    for(u16 i=0;i<scan->record;i++){
        u16 base=i*SAVE_RECORD_BYTES;
        u8 crc[4],commit[2];
        read_bytes(s,base+20,crc,4);
        read_bytes(s,base+62,commit,2);
        stamp=directory_stamp(stamp,get32(crc),get16(commit));
    }
    if(stamp!=scan->stamp)save_directory_begin(s,scan);
    else scan->offset=0;
}
void save_directory_step(SaveStore *s,SaveDirectoryScan *scan) {
    u8 h[64];
    u16 base=scan->record*SAVE_RECORD_BYTES;
    read_track_header(s,scan->record,h);
    u16 valid=record_header_valid(h,1);
    if(valid) {
        u16 length=get16(h+32),count=length-scan->offset;
        if(count>384)count=384;
        if(!scan->offset)scan->crc=checksum_header(h,64);
        scan->crc=checksum_bytes(s,scan->crc,base+64+scan->offset,count,0);
        scan->offset+=count;
        if(scan->offset<length)return;
        valid=(scan->crc^0xffffffffUL)==get32(h+20);
    }
    index_record(s,scan->record,h,valid);
    scan->stamp=directory_stamp(scan->stamp,get32(h+20),get16(h+62));
    scan->record++;scan->offset=0;
}
#endif
u16 save_track_read_indexed(SaveStore *s,u16 slot,u8 *track) {
    if(slot>=SAVE_SLOTS)return 0;
    SaveSlot *p=s->slots+slot;if(p->state!=SAVE_TRACK)return 0;
    read_bytes(s,p->physical*SAVE_RECORD_BYTES+64,track,SAVE_TRACK_BYTES);return 1;
}
u16 save_track_read(SaveStore *s,u16 slot,u8 *track) {
    if(slot>=SAVE_SLOTS)return 0;
    save_scan(s);
    return save_track_read_indexed(s,slot,track);
}
enum { SCORE_LEGACY_MARKER=0xa7, SCORE_MARKER=0xa8 };
static u16 score_clear(SaveStore *,u16 track);
static void unlink_replay(SaveStore *s,u16 slot) {
    u16 a=SAVE_REPLAY_START;
    if(s->read(a)=='S'&&s->read(a+1)=='R'&&s->read(a+2)=='P'&&s->read(a+3)=='L'&&s->read(a+5)==1&&
       s->read(a+6)==0&&s->read(a+7)==slot) {
        s->write(a+126,0);s->write(a+127,0);
    }
}
static u16 update(SaveStore *s,u16 slot,const char *name,const u8 *track,u16 indexed) {
    if(slot>=SAVE_SLOTS||(track&&!save_name_valid(name)))return 0;
    if(!indexed)save_scan(s);
    SaveSlot old=s->slots[slot];u16 physical;
    if(!track&&old.state!=SAVE_TRACK&&old.state!=SAVE_DAMAGED)return 0;
    for(physical=0;physical<SAVE_RECORDS;physical++) {
        u16 used=0;for(u16 j=0;j<SAVE_SLOTS;j++)if(s->slots[j].physical==physical)used=1;
        if(!used)break;
    }
    if(physical==SAVE_RECORDS)return 0;
    /* An absent/corrupt parent has no valid replay to preserve. Clear orphaned
       identity before creating revision one after an untrustworthy history. */
    if(old.physical==255){
        unlink_replay(s,slot);
        if(!score_clear(s,SAVE_SCORE_STOCK_TRACKS+slot))return 0;
    }
    u16 changed=old.state!=SAVE_TRACK||!track;
    if(!changed)for(u16 i=0;i<SAVE_TRACK_BYTES;i++)
        if(s->read(old.physical*SAVE_RECORD_BYTES+64+i)!=track[i]){changed=1;break;}
    u32 hi=old.revision_hi,lo=old.revision_lo;if(changed&&++lo==0)++hi;
    u8 h[64];for(u16 i=0;i<64;i++)h[i]=0;
    h[0]='S';h[1]='T';h[2]='R';h[3]='K';h[4]=1;h[5]=slot;h[6]=track?SAVE_TRACK:SAVE_DELETED;
    put32(h+8,old.generation+1);put32(h+12,hi);put32(h+16,lo);
    for(u16 i=0;i<8;i++)h[24+i]=name?name[i]:' ';
    put16(h+32,track?SAVE_TRACK_BYTES:0);
    put32(h+20,checksum(s,h,64,0,track?SAVE_TRACK_BYTES:0,track));
    u16 base=physical*SAVE_RECORD_BYTES;
    if(!s->write(base+62,0)||!s->write(base+63,0))return 0;
    if(!write_bytes(s,base,h,SAVE_LAYOUT_TAG_OFFSET))return 0;
    if(track&&!write_bytes(s,base+64,track,SAVE_TRACK_BYTES))return 0;
    if(!record_valid(s,physical,h,0))return 0;
    if(!s->write(base+62,0xa5)||!s->write(base+63,0x5a))return 0;
    if(indexed){
        if(!record_valid(s,physical,h,1))return 0;
        index_record(s,physical,h,1);
    }else save_scan(s);
    u16 ok=s->slots[slot].physical==physical;
    if(ok&&changed)unlink_replay(s,slot);
    return ok;
}
u16 save_track_write(SaveStore *s,u16 slot,const char name[8],const u8 *track) { return track&&update(s,slot,name,track,0); }
u16 save_track_delete(SaveStore *s,u16 slot) { return update(s,slot,0,0,0); }
u16 save_track_delete_indexed(SaveStore *s,u16 slot) { return update(s,slot,0,0,1); }

/* Snapshot bytes fill the contiguous reserve first, then independent header
   padding. Tracks and input logs retain their existing physical addresses. */
enum {
    SNAPSHOT_START=SAVE_SCORES_START+SAVE_SCORES_BYTES,
    SNAPSHOT_TAIL=SAVE_BYTES-1-SNAPSHOT_START,
    TRACK_PADDING=62-SAVE_LAYOUT_TAG_OFFSET,
    FIRST_TRACK_PADDING=TRACK_PADDING-SAVE_LAYOUT_TAG_BYTES,
    SNAPSHOT_METADATA=62,
    SNAPSHOT_MARKER=0xd7
};
typedef char snapshots_fit[(SNAPSHOT_TAIL+SAVE_RECORDS*TRACK_PADDING-SAVE_LAYOUT_TAG_BYTES+
    126-SAVE_REPLAY_STATE_HEADER_END>=SAVE_REPLAY_STATES*SAVE_REPLAY_STATE_BYTES)?1:-1];

static u16 snapshot_span(u16 offset,u16 *length) {
    if(offset<SNAPSHOT_TAIL){*length=SNAPSHOT_TAIL-offset;return SNAPSHOT_START+offset;}
    offset-=SNAPSHOT_TAIL;
    if(offset<FIRST_TRACK_PADDING){
        *length=FIRST_TRACK_PADDING-offset;
        return SAVE_LAYOUT_TAG_OFFSET+SAVE_LAYOUT_TAG_BYTES+offset;
    }
    offset-=FIRST_TRACK_PADDING;
    if(offset<(SAVE_RECORDS-1)*TRACK_PADDING){
        u16 record=1+offset/TRACK_PADDING,within=offset%TRACK_PADDING;
        *length=TRACK_PADDING-within;
        return record*SAVE_RECORD_BYTES+SAVE_LAYOUT_TAG_OFFSET+within;
    }
    offset-=(SAVE_RECORDS-1)*TRACK_PADDING;
    *length=126-SAVE_REPLAY_STATE_HEADER_END-offset;
    return SAVE_REPLAY_START+SAVE_REPLAY_STATE_HEADER_END+offset;
}
static u16 snapshot_write(SaveStore *s,u16 slot,const u8 *data) {
    u16 offset=slot*SAVE_REPLAY_STATE_BYTES,remaining=SAVE_REPLAY_STATE_BYTES;
    while(remaining){
        u16 length,base=snapshot_span(offset,&length);
        if(length>remaining)length=remaining;
        if(!write_bytes(s,base,data,length))return 0;
        offset+=length;data+=length;remaining-=length;
    }
    return 1;
}
u16 save_replay_state_read(SaveStore *s,const SaveReplay *r,u16 slot,u8 *data) {
    if(slot>=r->state_count||slot>=SAVE_REPLAY_STATES)return 0;
    u16 offset=slot*SAVE_REPLAY_STATE_BYTES,remaining=SAVE_REPLAY_STATE_BYTES;
    u32 crc=0xffffffffUL;
    while(remaining){
        u16 length,base=snapshot_span(offset,&length);
        if(length>remaining)length=remaining;
        read_bytes(s,base,data,length);
        crc=checksum_bytes(s,crc,0,length,data);
        offset+=length;data+=length;remaining-=length;
    }
    return (crc^0xffffffffUL)==r->state_crc[slot];
}
static u16 replay_header(SaveStore *s,u8 h[128],u16 committed) {
    read_bytes(s,SAVE_REPLAY_START,h,128);
    if(h[0]!='S'||h[1]!='R'||h[2]!='P'||h[3]!='L'||h[4]!=1||h[5]>1)return 0;
    if(committed&&(h[126]!=0xa5||h[127]!=0x5a))return 0;
    u16 n=get16(h+16);if(n>SAVE_REPLAY_TICKS||get16(h+18)!=20||!save_name_valid((const char *)h+24))return 0;
    if(get32(h+58)!=0x00010001UL)return 0;
    if(h[5]) {
        u16 id=get16(h+6);if(id>=SAVE_SLOTS)return 0;
        save_scan(s);SaveSlot *p=s->slots+id;
        if(p->state!=SAVE_TRACK||p->revision_hi!=get32(h+8)||p->revision_lo!=get32(h+12))return 0;
    }
    for(u16 i=SAVE_REPLAY_STATE_HEADER_END;i<126;i++)h[i]=0;
    return checksum(s,h,128,SAVE_REPLAY_START,n,0)==get32(h+20);
}
u16 save_replay_info(SaveStore *s,SaveReplay *r) {
    u8 h[128];if(!replay_header(s,h,1))return 0;
    r->source=h[5];r->track=get16(h+6);r->revision_hi=get32(h+8);r->revision_lo=get32(h+12);
    r->ticks=get16(h+16);r->rate=20;
    for(u16 i=0;i<8;i++)r->name[i]=h[24+i];r->name[8]=0;
    for(u16 i=0;i<26;i++)r->configuration[i]=h[32+i];
    r->state_count=0;
    if(h[SNAPSHOT_METADATA]==SNAPSHOT_MARKER&&h[SNAPSHOT_METADATA+1]<=SAVE_REPLAY_STATES){
        u16 count=h[SNAPSHOT_METADATA+1],previous=0;
        for(u16 i=0;i<count;i++){
            u16 tick=get16(h+64+2*i);
            if(tick<=previous||tick>r->ticks)return 1;
            r->state_ticks[i]=previous=tick;
            r->state_crc[i]=get32(h+72+4*i);
        }
        r->state_count=count;
    }
    return 1;
}
u16 save_replay_write_with_states(SaveStore *s,const SaveReplay *r,SaveReplayInput input,void *context,
                                  const SaveReplayState *states,u16 count) {
    if(r->source>1||r->ticks>SAVE_REPLAY_TICKS||r->rate!=20||!save_name_valid(r->name))return 0;
    if(count>SAVE_REPLAY_STATES)return 0;
    u8 h[128];for(u16 i=0;i<128;i++)h[i]=0;
    h[0]='S';h[1]='R';h[2]='P';h[3]='L';h[4]=1;h[5]=r->source;
    put16(h+6,r->track);put32(h+8,r->revision_hi);put32(h+12,r->revision_lo);
    put16(h+16,r->ticks);put16(h+18,20);
    for(u16 i=0;i<8;i++)h[24+i]=r->name[i];
    for(u16 i=0;i<26;i++)h[32+i]=r->configuration[i];put32(h+58,0x00010001UL);
    if(r->source) {
        save_scan(s);if(r->track>=SAVE_SLOTS)return 0;SaveSlot *p=s->slots+r->track;
        if(p->state!=SAVE_TRACK||p->revision_hi!=r->revision_hi||p->revision_lo!=r->revision_lo)return 0;
    }
    if(count){
        h[SNAPSHOT_METADATA]=SNAPSHOT_MARKER;h[SNAPSHOT_METADATA+1]=count;
        u16 previous=0;
        for(u16 i=0;i<count;i++){
            u16 tick=states[i].tick;
            if(tick<=previous||tick>r->ticks||!states[i].data)return 0;
            put16(h+64+2*i,tick);previous=tick;
            put32(h+72+4*i,checksum_bytes(s,0xffffffffUL,0,SAVE_REPLAY_STATE_BYTES,states[i].data)^0xffffffffUL);
        }
    }
    u32 crc=0xffffffffUL;
    for(u16 i=0;i<126;i++)crc=crc_byte(crc,h[i]);
    for(u16 i=0;i<r->ticks;i++)crc=crc_byte(crc,input(context,i));
    put32(h+20,crc^0xffffffffUL);
    if(!s->write(SAVE_REPLAY_START+126,0)||!s->write(SAVE_REPLAY_START+127,0))return 0;
    if(!write_bytes(s,SAVE_REPLAY_START,h,SAVE_REPLAY_STATE_HEADER_END))return 0;
    for(u16 i=0;i<count;i++)
        if(!snapshot_write(s,i,states[i].data))return 0;
    for(u16 i=0;i<r->ticks;i++)
        if(!s->write(SAVE_REPLAY_START+128+i,input(context,i)))return 0;
    if(!replay_header(s,h,0))return 0;
    return s->write(SAVE_REPLAY_START+126,0xa5)&&s->write(SAVE_REPLAY_START+127,0x5a);
}
u16 save_replay_write_from(SaveStore *s,const SaveReplay *r,SaveReplayInput input,void *context) {
    return save_replay_write_with_states(s,r,input,context,0,0);
}
static u8 replay_array_input(void *context,u16 tick) { return ((const u8 *)context)[tick]; }
u16 save_replay_write(SaveStore *s,const SaveReplay *r,const u8 *inputs) {
    return save_replay_write_from(s,r,replay_array_input,(void *)inputs);
}
u16 save_replay_read(SaveStore *s,u8 *inputs,u16 capacity) {
    SaveReplay r;if(!save_replay_info(s,&r)||capacity<r.ticks)return 0;
    read_bytes(s,SAVE_REPLAY_START+128,inputs,r.ticks);return r.ticks;
}

/* Each track has a home record. One write-ahead record protects all tables:
   a committed update is readable even if power is lost while copying it home. */
static const char score_alphabet[]=" ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
static u16 old_score_bank_at(u16 track,u16 bank) {
    return SAVE_SCORES_START+(track*2+bank)*SAVE_SCORE_BANK_BYTES;
}
static u32 score_group(const char *name) {
    u32 word=0;
    for(u16 i=0;i<4;i++){
        u16 c=0;while(score_alphabet[c]!=name[i])c++;
        word=word*37+c;
    }
    return word;
}
static void score_decode_group(char *name,u32 word) {
    for(u16 i=4;i;i--){name[i-1]=score_alphabet[word%37];word/=37;}
}
static void score_pack(u8 *p,const SaveScore *score) {
    put16(p,score->ticks);
    u32 left=score_group(score->name)|((u32)(score->car&7)<<21);
    u32 right=score_group(score->name+4)|((u32)((score->car>>3)|(score->manual<<1))<<21);
    p[2]=left>>16;put16(p+3,left);p[5]=right>>16;put16(p+6,right);
}
static void score_unpack(SaveScore *score,const u8 *p) {
    u32 left=((u32)p[2]<<16)|get16(p+3),right=((u32)p[5]<<16)|get16(p+6);
    score->ticks=get16(p);
    score->car=(left>>21)|((right>>21&1)<<3);score->manual=(right>>22)&1;
    score_decode_group(score->name,left&0x1fffffUL);
    score_decode_group(score->name+4,right&0x1fffffUL);
    score->name[8]=0;
}
/* Keep the original bank offsets and put the DOS opponent column in a
   sidecar covered by the same commit byte. Existing five-entry saves read
   with an empty opponent field until that table is written again. */
static u16 old_score_opponent_at(u16 track,u16 bank) {
    return SAVE_SCORES_START+2*SAVE_SCORE_TRACKS*SAVE_SCORE_BANK_BYTES+
           (track*2+bank)*SAVE_SCORE_OPPONENT_BYTES;
}
static u16 score_crc(const u8 *bank,const u8 *opponents) {
    u32 crc=0xffffffffUL;
    for(u16 i=1;i<SAVE_SCORE_BANK_BYTES;i++)if(i!=10&&i!=11)crc=crc_byte(crc,bank[i]);
    if(opponents)for(u16 i=0;i<SAVE_SCORE_OPPONENT_BYTES;i++)crc=crc_byte(crc,opponents[i]);
    return (u16)(crc^0xffffffffUL);
}
static u16 old_score_bank(SaveStore *s,const SaveScoreTrack *track,u8 *data,u8 *opponents) {
    u8 other[SAVE_SCORE_BANK_BYTES];u16 selected=2;
    for(u16 bank=0;bank<2;bank++){
        read_bytes(s,old_score_bank_at(track->track,bank),other,SAVE_SCORE_BANK_BYTES);
        u8 extra[SAVE_SCORE_OPPONENT_BYTES]={0};
        if(get32(other+2)!=track->revision_hi||get32(other+6)!=track->revision_lo)continue;
        if(other[0]==SCORE_MARKER)read_bytes(s,old_score_opponent_at(track->track,bank),extra,sizeof(extra));
        else if(other[0]!=SCORE_LEGACY_MARKER)continue;
        if(get16(other+10)!=score_crc(other,other[0]==SCORE_MARKER?extra:0))continue;
        if(selected==2||(s8)(other[1]-data[1])>0){
            for(u16 i=0;i<SAVE_SCORE_BANK_BYTES;i++)data[i]=other[i];
            for(u16 i=0;i<SAVE_SCORE_OPPONENT_BYTES;i++)opponents[i]=extra[i];
            selected=bank;
        }
    }
    return selected;
}
static u16 score_home(u16 track) {
    return SAVE_SCORES_START+track*SAVE_SCORE_RECORD_BYTES;
}
static u16 score_pending(SaveStore *s,u16 journal) {
    u8 marker=s->read(journal);
    if(marker<0xc0||marker>=0xc0+SAVE_SCORE_TRACKS)return SAVE_SCORE_TRACKS;
    u16 track=marker-0xc0;
    return s->read(journal+1)==track?track:SAVE_SCORE_TRACKS;
}
static u16 score_stage(SaveStore *s,u16 journal,u16 track,const u8 *data) {
    return s->write(journal,0)&&s->write(journal+1,track)&&
           write_bytes(s,journal+2,data,SAVE_SCORE_RECORD_BYTES)&&s->write(journal,0xc0+track);
}
static u16 score_finish(SaveStore *s) {
    u16 track=score_pending(s,SAVE_SCORE_JOURNAL);
    if(track==SAVE_SCORE_TRACKS)return 1;
    u8 data[SAVE_SCORE_RECORD_BYTES];
    read_bytes(s,SAVE_SCORE_JOURNAL+2,data,sizeof(data));
    if(data[0]==SCORE_MARKER&&get16(data+10)==score_crc(data,data+SAVE_SCORE_BANK_BYTES)&&
       !write_bytes(s,score_home(track),data,sizeof(data)))return 0;
    return s->write(SAVE_SCORE_JOURNAL,0);
}
static u16 score_clear(SaveStore *s,u16 track) {
    u16 at=score_home(track);
    return score_finish(s)&&(s->read(at)!=SCORE_MARKER||s->write(at,0));
}
static u16 score_read_record(SaveStore *s,const SaveScoreTrack *track,u8 *data) {
    u16 home=score_home(track->track);
    if(score_pending(s,SAVE_SCORE_JOURNAL)==track->track){
        read_bytes(s,SAVE_SCORE_JOURNAL+2,data,SAVE_SCORE_RECORD_BYTES);
        if(data[0]==SCORE_MARKER&&get16(data+10)==score_crc(data,data+SAVE_SCORE_BANK_BYTES))
            return get32(data+2)==track->revision_hi&&get32(data+6)==track->revision_lo;
    }
    read_bytes(s,home,data,SAVE_SCORE_RECORD_BYTES);
    return data[0]==SCORE_MARKER&&get32(data+2)==track->revision_hi&&get32(data+6)==track->revision_lo&&
           get16(data+10)==score_crc(data,data+SAVE_SCORE_BANK_BYTES);
}
void save_scores_read(SaveStore *s,const SaveScoreTrack *track,SaveScore scores[SAVE_SCORE_COUNT]) {
    u8 bank[SAVE_SCORE_RECORD_BYTES];
    u16 valid=track->track<SAVE_SCORE_TRACKS&&score_read_record(s,track,bank);
    for(u16 row=0;row<SAVE_SCORE_COUNT;row++){
        if(valid){
            score_unpack(scores+row,bank+12+8*row);
            u8 match=bank[SAVE_SCORE_BANK_BYTES+row];
            scores[row].opponent=match&7;scores[row].opponent_car=(match>>3)&15;scores[row].won=match>>7;
        }
        else {SaveScore empty={0};scores[row]=empty;}
    }
}
u16 save_score_submit(SaveStore *s,const SaveScoreTrack *track,const SaveScore *score) {
    if(track->track>=SAVE_SCORE_TRACKS||!score->ticks||score->car>=11||score->manual>1||
       score->opponent>6||score->opponent_car>=11||score->won>1||!save_name_valid(score->name))return 0;
    if(!score_finish(s))return 0;
    u8 bank[SAVE_SCORE_RECORD_BYTES],*opponents=bank+SAVE_SCORE_BANK_BYTES;
    if(!score_read_record(s,track,bank))
        for(u16 i=0;i<sizeof(bank);i++)bank[i]=0;
    u16 row=0;
    for(;row<SAVE_SCORE_COUNT;row++){
        u16 ticks=get16(bank+12+row*8);
        if(!ticks||score->ticks<ticks)break;
    }
    if(row==SAVE_SCORE_COUNT)return 0;
    for(u16 i=SAVE_SCORE_BANK_BYTES-1;i>=12+(row+1)*8;i--)bank[i]=bank[i-8];
    for(u16 i=SAVE_SCORE_COUNT-1;i>row;i--)opponents[i]=opponents[i-1];
    opponents[row]=score->opponent?(score->opponent|(score->opponent_car<<3)|(score->won<<7)):0;
    score_pack(bank+12+row*8,score);
    bank[0]=SCORE_MARKER;bank[1]++;
    put32(bank+2,track->revision_hi);put32(bank+6,track->revision_lo);
    put16(bank+10,score_crc(bank,opponents));
    if(!score_stage(s,SAVE_SCORE_JOURNAL,track->track,bank))return 0;
    /* The journal is the commit. A later call can finish a failed writeback. */
    score_finish(s);
    return 1;
}
u16 save_scores_reset(SaveStore *s) {
    if(!score_finish(s))return 0;
    for(u16 i=0;i<SAVE_SCORES_BYTES;i++){
        u16 at=SAVE_SCORES_START+i;
        if(s->read(at)&&!s->write(at,0))return 0;
    }
    return 1;
}

/* Each destination lies below its source. A chunk smaller than the minimum
   move distance can be repeated after power loss without reading any bytes
   it overwrote. The progress byte is committed only after the whole chunk. */
#define MOVE_CHUNK 128u
#define MOVE_COUNT(n) (((n)+MOVE_CHUNK-1u)/MOVE_CHUNK)
#define MOVE_STEPS ((SAVE_RECORDS-1u)*MOVE_COUNT(SAVE_RECORD_BYTES)+ \
                    MOVE_COUNT(SAVE_REPLAY_BYTES)+MOVE_COUNT(SAVE_OLD_SCORES_BYTES))
#define MOVE_PROGRESS (SAVE_BYTES-2u)
static const u8 move_tag[]="SVPMOVE2";
#define MOVE_TAG_ADDRESS (MOVE_PROGRESS-(sizeof(move_tag)-1u))
typedef char move_journal_fits[(MOVE_TAG_ADDRESS>=SAVE_LEGACY_SCORES_START+SAVE_OLD_SCORES_BYTES &&
    MOVE_STEPS<256 && MOVE_CHUNK<=SAVE_LEGACY_RECORD_BYTES-SAVE_RECORD_BYTES)?1:-1];

static u16 matches(SaveStore *s,u16 at,const u8 *tag,u16 size) {
    for(u16 i=0;i<size;i++)if(s->read(at+i)!=tag[i])return 0;
    return 1;
}
u16 save_format_pending(SaveStore *s) {
    return matches(s,SAVE_LAYOUT_TAG_OFFSET,(const u8 *)SAVE_FORMAT_TAG,SAVE_LAYOUT_TAG_BYTES);
}
u16 save_format(SaveStore *s) {
    const u8 *tag=(const u8 *)SAVE_FORMAT_TAG;
    const u16 end=SAVE_LAYOUT_TAG_OFFSET+SAVE_LAYOUT_TAG_BYTES;
    /* Commit the format request before touching data. The format and current
       layout tags share a prefix, so the final byte alone publishes success. */
    for(u16 i=0;i<SAVE_LAYOUT_TAG_BYTES;i++)
        if(s->read(SAVE_LAYOUT_TAG_OFFSET+i)!=tag[i]&&
           !s->write(SAVE_LAYOUT_TAG_OFFSET+i,tag[i]))return 0;
    for(u16 i=0;i<SAVE_BYTES;i++){
        if(i==SAVE_LAYOUT_TAG_OFFSET)i=end;
        u8 empty=i==SAVE_SCORE_JOURNAL?0:0xff;
        if(s->read(i)!=empty&&!s->write(i,empty))return 0;
    }
    return s->write(end-1,SAVE_LAYOUT_TAG[SAVE_LAYOUT_TAG_BYTES-1]);
}
static u16 legacy_save_present(SaveStore *s) {
    for(u16 i=0;i<SAVE_RECORDS;i++)
        if(matches(s,i*SAVE_LEGACY_RECORD_BYTES,(const u8 *)"STRK",4))return 1;
    if(matches(s,SAVE_LEGACY_REPLAY_START,(const u8 *)"SRPL",4))return 1;
    for(u16 i=0;i<SAVE_SCORE_TRACKS*2;i++){
        u8 marker=s->read(SAVE_LEGACY_SCORES_START+i*SAVE_SCORE_BANK_BYTES);
        if(marker==SCORE_MARKER||marker==SCORE_LEGACY_MARKER)return 1;
    }
    return 0;
}
static u16 migrate_region(SaveStore *s,u16 from,u16 to,u16 bytes,u16 progress,u16 *step) {
    for(u16 at=0;at<bytes;at+=MOVE_CHUNK){
        if(++*step<=progress)continue;
        u16 count=bytes-at;
        if(count>MOVE_CHUNK)count=MOVE_CHUNK;
        for(u16 i=0;i<count;i++)
            if(!s->write(to+at+i,s->read(from+at+i)))return 0;
        if(!s->write(MOVE_PROGRESS,*step))return 0;
    }
    return 1;
}
static u16 migrate_v1(SaveStore *s,u16 moving) {
    if(!moving&&(!s->write(MOVE_PROGRESS,0)||
                 !write_bytes(s,MOVE_TAG_ADDRESS,move_tag,sizeof(move_tag)-1)))return 0;
    u16 progress=s->read(MOVE_PROGRESS),step=0;
    if(progress>MOVE_STEPS)return 0;
    for(u16 i=1;i<SAVE_RECORDS;i++)
        if(!migrate_region(s,i*SAVE_LEGACY_RECORD_BYTES,i*SAVE_RECORD_BYTES,
                           SAVE_RECORD_BYTES,progress,&step))return 0;
    if(!migrate_region(s,SAVE_LEGACY_REPLAY_START,SAVE_REPLAY_START,SAVE_REPLAY_BYTES,progress,&step)||
       !migrate_region(s,SAVE_LEGACY_SCORES_START,SAVE_SCORES_START,SAVE_OLD_SCORES_BYTES,progress,&step))return 0;
    return write_bytes(s,SAVE_LAYOUT_TAG_OFFSET,(const u8 *)SAVE_LAYOUT_V2_TAG,SAVE_LAYOUT_TAG_BYTES);
}

/* Between layouts, use the old free tail for this journal. The new journal
   would overlap unread opponents' records until migration is finished. */
static const u8 score_move_tag[]="SVPSCOR3";
#define SCORE_MOVE_TAG (MOVE_TAG_ADDRESS-(sizeof(score_move_tag)-1u))
#define SCORE_MOVE_PROGRESS (SCORE_MOVE_TAG-1u)
#define SCORE_MOVE_JOURNAL (SCORE_MOVE_PROGRESS-2u-SAVE_SCORE_RECORD_BYTES)
typedef char score_move_journal_fits[(SCORE_MOVE_JOURNAL>=SAVE_SCORES_START+SAVE_OLD_SCORES_BYTES)?1:-1];
static u16 migrate_scores(SaveStore *s) {
    if(!matches(s,SCORE_MOVE_TAG,score_move_tag,sizeof(score_move_tag)-1u)&&
       (!s->write(SCORE_MOVE_PROGRESS,0)||!s->write(SCORE_MOVE_JOURNAL,0)||
        !write_bytes(s,SCORE_MOVE_TAG,score_move_tag,sizeof(score_move_tag)-1u)))return 0;
    u16 start=s->read(SCORE_MOVE_PROGRESS);
    if(start>SAVE_SCORE_TRACKS)return 0;
    if(start<SAVE_SCORE_TRACKS)save_scan(s);
    for(u16 track=start;track<SAVE_SCORE_TRACKS;track++){
        u8 data[SAVE_SCORE_RECORD_BYTES];
        if(score_pending(s,SCORE_MOVE_JOURNAL)==track)
            read_bytes(s,SCORE_MOVE_JOURNAL+2,data,sizeof(data));
        else {
            for(u16 i=0;i<sizeof(data);i++)data[i]=0;
            SaveScoreTrack key={track,0,0};
            SaveSlot *slot=track<SAVE_SCORE_STOCK_TRACKS?0:&s->slots[track-SAVE_SCORE_STOCK_TRACKS];
            if(!slot||slot->state==SAVE_TRACK){
                if(slot){key.revision_hi=slot->revision_hi;key.revision_lo=slot->revision_lo;}
                if(old_score_bank(s,&key,data,data+SAVE_SCORE_BANK_BYTES)<2){
                    data[0]=SCORE_MARKER;
                    put16(data+10,score_crc(data,data+SAVE_SCORE_BANK_BYTES));
                }
            }
            if(!score_stage(s,SCORE_MOVE_JOURNAL,track,data))return 0;
        }
        if(!write_bytes(s,score_home(track),data,sizeof(data))||
           !s->write(SCORE_MOVE_PROGRESS,track+1))return 0;
    }
    /* Layout tags differ only in the final byte. Publish after all homes
       and the normal journal are safe to use. */
    return s->write(SAVE_SCORE_JOURNAL,0)&&
           s->write(SAVE_LAYOUT_TAG_OFFSET+SAVE_LAYOUT_TAG_BYTES-1,SAVE_LAYOUT_TAG[SAVE_LAYOUT_TAG_BYTES-1]);
}
u16 save_migrate(SaveStore *s) {
    const u8 *tag=(const u8 *)SAVE_LAYOUT_TAG;
    if(matches(s,SAVE_LAYOUT_TAG_OFFSET,tag,SAVE_LAYOUT_TAG_BYTES))return 1;
    if(save_format_pending(s))return 0;
    if(!matches(s,SAVE_LAYOUT_TAG_OFFSET,(const u8 *)SAVE_LAYOUT_V2_TAG,SAVE_LAYOUT_TAG_BYTES)){
        u16 moving=matches(s,MOVE_TAG_ADDRESS,move_tag,sizeof(move_tag)-1);
        if(!moving&&!legacy_save_present(s))
            return s->write(SAVE_SCORE_JOURNAL,0)&&write_bytes(s,SAVE_LAYOUT_TAG_OFFSET,tag,SAVE_LAYOUT_TAG_BYTES);
        if(!migrate_v1(s,moving))return 0;
    }
    return migrate_scores(s);
}
