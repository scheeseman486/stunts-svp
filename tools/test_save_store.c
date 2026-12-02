#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "save_store.h"
static u8 bytes[SAVE_BYTES],checkpoint[SAVE_BYTES],track[1802],other[1802],loaded[1802],inputs[12000],output[12000];
static int budget=-1,writes;
static unsigned cases;
static u8 read_byte(u16 at) {assert(at<SAVE_BYTES);return bytes[at];}
static u16 write_byte(u16 at,u8 b) {assert(at<SAVE_BYTES);if(budget==0)return 0;if(budget>0)budget--;bytes[at]=b;writes++;return 1;}
static SaveStore store={read_byte,write_byte,{{0}}};
static void scan(void) {
    save_scan(&store);cases++;
#ifdef H40_OPTIONS
    SaveStore prepared={read_byte,write_byte,{{0}}};
    SaveDirectoryScan scan;
    save_directory_begin(&prepared,&scan);
    for(unsigned step=0;scan.record<SAVE_RECORDS;step++){
        assert(step<SAVE_RECORDS*6);
        save_directory_step(&prepared,&scan);
    }
    for(unsigned i=0;i<SAVE_SLOTS;i++){
        const SaveSlot *a=store.slots+i,*b=prepared.slots+i;
        assert(a->state==b->state&&a->physical==b->physical&&a->generation==b->generation);
        assert(a->revision_hi==b->revision_hi&&a->revision_lo==b->revision_lo);
        assert(!memcmp(a->name,b->name,sizeof(a->name)));
    }
#endif
}
static void expect(unsigned slot,const u8 *data) {assert(save_track_read(&store,slot,loaded));assert(!memcmp(data,loaded,1802));cases++;}
static SaveReplay replay(unsigned slot) {
    scan();SaveReplay r={0};r.source=1;r.track=slot;r.rate=20;r.ticks=12000;
    r.revision_hi=store.slots[slot].revision_hi;r.revision_lo=store.slots[slot].revision_lo;
    memcpy(r.name,"FASTLAP1",9);return r;
}
static u8 input_byte(void *context,u16 tick) {return ((const u8 *)context)[tick];}

static void replay_states(void) {
    static u8 states[SAVE_REPLAY_STATES][SAVE_REPLAY_STATE_BYTES];
    u8 restored[SAVE_REPLAY_STATE_BYTES];
    SaveReplayState bookmarks[SAVE_REPLAY_STATES];
    memset(bytes,255,sizeof(bytes));assert(save_migrate(&store));
    for(unsigned slot=0;slot<SAVE_SLOTS;slot++)assert(save_track_write(&store,slot,"TRACK001",track));
    SaveReplay saved=replay(1), info;
    for(unsigned slot=0;slot<SAVE_REPLAY_STATES;slot++){
        bookmarks[slot]=(SaveReplayState){(slot+1)*3000,states[slot]};
        for(unsigned i=0;i<SAVE_REPLAY_STATE_BYTES;i++)states[slot][i]=(slot*197+i*19)^(i>>3);
    }
    assert(save_replay_write_with_states(&store,&saved,input_byte,inputs,bookmarks,SAVE_REPLAY_STATES));
    assert(save_track_write(&store,0,"RENAMED1",track));
    assert(save_track_write(&store,0,"RENAMED2",track));
    assert(save_scores_reset(&store));
    for(unsigned slot=0;slot<SAVE_SLOTS;slot++)expect(slot,track);
    assert(save_replay_info(&store,&info)&&info.state_count==SAVE_REPLAY_STATES);
    assert(save_replay_read(&store,output,SAVE_REPLAY_TICKS)==SAVE_REPLAY_TICKS&&!memcmp(inputs,output,SAVE_REPLAY_TICKS));
    for(unsigned slot=0;slot<SAVE_REPLAY_STATES;slot++){
        assert(info.state_ticks[slot]==bookmarks[slot].tick);
        assert(save_replay_state_read(&store,&info,slot,restored));
        assert(!memcmp(restored,states[slot],SAVE_REPLAY_STATE_BYTES));
    }
    bytes[SAVE_SCORES_START+SAVE_SCORES_BYTES]^=1;
    assert(save_replay_info(&store,&info)&&!save_replay_state_read(&store,&info,0,restored));
    assert(save_replay_state_read(&store,&info,3,restored));
    assert(save_replay_write(&store,&saved,inputs));
    assert(save_replay_info(&store,&info)&&!info.state_count);
}

static unsigned migration_checks(void) {
    static u8 legacy[SAVE_BYTES], v2[SAVE_BYTES], converted[SAVE_BYTES];
    const unsigned used=SAVE_SCORE_JOURNAL+1;
    SaveScoreTrack key={0,0,0};
    SaveScoreTrack keys[SAVE_SCORE_TRACKS];
    SaveScore score={1900,10,1,"ZZZZ9999",6,9,1}, board[SAVE_SCORE_COUNT];
    memset(bytes,255,sizeof(bytes));
    assert(save_migrate(&store));
    for(unsigned slot=0;slot<SAVE_SLOTS;slot++)
        assert(save_track_write(&store,slot,"TRACK001",track));
    assert(save_track_write(&store,1,"TRACK002",other));
    SaveReplay before=replay(1), after;
    assert(save_replay_write(&store,&before,inputs));
    for(unsigned id=0;id<SAVE_SCORE_TRACKS;id++){
        keys[id]=(SaveScoreTrack){id,0,0};
        if(id>=SAVE_SCORE_STOCK_TRACKS){
            const SaveSlot *slot=&store.slots[id-SAVE_SCORE_STOCK_TRACKS];
            keys[id].revision_hi=slot->revision_hi;keys[id].revision_lo=slot->revision_lo;
        }
        score.ticks=1900+id;
        assert(save_score_submit(&store,&keys[id],&score));
    }
    score.ticks=1900;
    memcpy(v2,bytes,sizeof(bytes));
    memset(v2+SAVE_SCORES_START,255,SAVE_BYTES-SAVE_SCORES_START);
    memcpy(v2+SAVE_LAYOUT_TAG_OFFSET,SAVE_LAYOUT_V2_TAG,SAVE_LAYOUT_TAG_BYTES);
    for(unsigned p=0;p<SAVE_RECORDS;p++){
        unsigned start=p?SAVE_LAYOUT_TAG_OFFSET:SAVE_LAYOUT_TAG_OFFSET+SAVE_LAYOUT_TAG_BYTES;
        memset(v2+p*SAVE_RECORD_BYTES+start,0,62-start);
    }
    for(unsigned id=0;id<SAVE_SCORE_TRACKS;id++){
        unsigned bank=2*id+(id&1);
        const u8 *home=bytes+SAVE_SCORES_START+id*SAVE_SCORE_RECORD_BYTES;
        memcpy(v2+SAVE_SCORES_START+bank*SAVE_SCORE_BANK_BYTES,home,SAVE_SCORE_BANK_BYTES);
        memcpy(v2+SAVE_SCORES_START+2*SAVE_SCORE_TRACKS*SAVE_SCORE_BANK_BYTES+bank*SAVE_SCORE_OPPONENT_BYTES,
               home+SAVE_SCORE_BANK_BYTES,SAVE_SCORE_OPPONENT_BYTES);
    }

    memset(legacy,255,sizeof(legacy));
    for(unsigned physical=0;physical<SAVE_RECORDS;physical++)
        memcpy(legacy+physical*SAVE_LEGACY_RECORD_BYTES,
               v2+physical*SAVE_RECORD_BYTES,SAVE_RECORD_BYTES);
    memset(legacy+SAVE_LAYOUT_TAG_OFFSET,0,SAVE_LAYOUT_TAG_BYTES);
    memcpy(legacy+SAVE_LEGACY_REPLAY_START,v2+SAVE_REPLAY_START,SAVE_REPLAY_BYTES);
    memcpy(legacy+SAVE_LEGACY_SCORES_START,v2+SAVE_SCORES_START,SAVE_OLD_SCORES_BYTES);

    memcpy(bytes,legacy,sizeof(bytes));
    int start=writes;
    assert(save_migrate(&store));
    int total=writes-start;
    memcpy(converted,bytes,sizeof(bytes));
    assert(!memcmp(bytes+SAVE_LAYOUT_TAG_OFFSET,SAVE_LAYOUT_TAG,SAVE_LAYOUT_TAG_BYTES));

    /* Cover the setup and publication writes individually, and sample mid-copy
       resets throughout the overlapping records. */
    unsigned interruptions=0;
    for(int cut=0;cut<total;cut+=(cut<32||cut>=total-64)?1:17){
        memcpy(bytes,legacy,sizeof(bytes));budget=cut;
        assert(!save_migrate(&store));budget=-1;
        assert(save_migrate(&store));
        assert(!memcmp(bytes,converted,used));
        interruptions++;
    }
    memcpy(bytes,v2,sizeof(bytes));start=writes;
    assert(save_migrate(&store));
    int v2_writes=writes-start;
    assert(!memcmp(bytes,converted,used));
    for(int cut=0;cut<v2_writes;cut++){
        memcpy(bytes,v2,sizeof(bytes));budget=cut;
        assert(!save_migrate(&store));budget=-1;
        assert(save_migrate(&store));
        assert(!memcmp(bytes,converted,used));
        interruptions++;
    }
    scan();
    for(unsigned slot=0;slot<SAVE_SLOTS;slot++)
        expect(slot,slot==1?other:track);
    assert(save_replay_info(&store,&after));
    assert(after.revision_lo==before.revision_lo&&after.revision_hi==before.revision_hi);
    assert(save_replay_read(&store,output,SAVE_REPLAY_TICKS)==SAVE_REPLAY_TICKS);
    assert(!memcmp(inputs,output,SAVE_REPLAY_TICKS));
    save_scores_read(&store,&key,board);
    assert(board[0].ticks==score.ticks&&board[0].opponent==score.opponent);
    assert(board[0].opponent_car==score.opponent_car&&board[0].won==score.won);
    for(unsigned id=0;id<SAVE_SCORE_TRACKS;id++){
        save_scores_read(&store,&keys[id],board);
        assert(board[0].ticks==1900+id&&board[0].opponent==score.opponent);
    }

    /* A score-only legacy save still needs migration. */
    memset(bytes,255,sizeof(bytes));
    memcpy(bytes+SAVE_LEGACY_SCORES_START,legacy+SAVE_LEGACY_SCORES_START,SAVE_OLD_SCORES_BYTES);
    assert(save_migrate(&store));
    save_scores_read(&store,&key,board);
    assert(board[0].ticks==score.ticks);

    memcpy(bytes,converted,sizeof(bytes));
    memset(bytes+used,0x6a,SAVE_BYTES-used-1);
    start=writes;
    assert(save_migrate(&store)&&writes==start);
    /* Two updates use the stale record and then return to physical zero. */
    assert(save_track_write(&store,0,"RENAMED1",track));
    assert(save_track_write(&store,0,"RENAMED2",track));
    assert(store.slots[0].physical==0);
    assert(!memcmp(bytes+SAVE_LAYOUT_TAG_OFFSET,SAVE_LAYOUT_TAG,SAVE_LAYOUT_TAG_BYTES));
    assert(save_replay_info(&store,&after));
    for(unsigned i=used;i<SAVE_BYTES-1;i++)assert(bytes[i]==0x6a);
    return interruptions;
}
static void format_checks(void) {
    memset(bytes,0x35,sizeof(bytes));
    memcpy(bytes+SAVE_LAYOUT_TAG_OFFSET,SAVE_LAYOUT_TAG,SAVE_LAYOUT_TAG_BYTES);
    memcpy(checkpoint,bytes,sizeof(bytes));
    assert(!save_format_pending(&store));
    budget=0;
    assert(!save_format(&store));
    assert(!memcmp(bytes,checkpoint,sizeof(bytes)));
    budget=-1;
    int start=writes;
    assert(save_format(&store));
    int total=writes-start;
    for(int cut=1;cut<total;cut+=(cut<12||cut>=total-12)?1:257){
        memcpy(bytes,checkpoint,sizeof(bytes));budget=cut;
        assert(!save_format(&store));budget=-1;
        assert(save_format_pending(&store));
        start=writes;
        assert(!save_migrate(&store)&&writes==start);
        assert(save_format(&store));
        assert(!save_format_pending(&store));
        assert(!memcmp(bytes+SAVE_LAYOUT_TAG_OFFSET,SAVE_LAYOUT_TAG,SAVE_LAYOUT_TAG_BYTES));
        for(unsigned i=0;i<SAVE_BYTES;i++){
            if(i>=SAVE_LAYOUT_TAG_OFFSET&&i<SAVE_LAYOUT_TAG_OFFSET+SAVE_LAYOUT_TAG_BYTES)continue;
            assert(bytes[i]==(i==SAVE_SCORE_JOURNAL?0:255));
        }
    }
    scan();
    for(unsigned slot=0;slot<SAVE_SLOTS;slot++)assert(store.slots[slot].state==SAVE_EMPTY);
    SaveReplay info;
    assert(!save_replay_info(&store,&info));
    assert(save_track_write(&store,0,"NEWTRACK",track));
    expect(0,track);
}
int main(void) {
    memset(bytes,255,sizeof(bytes));
    for(unsigned i=0;i<1802;i++){track[i]=(i*7)%186;other[i]=(i*11)%186;}
    for(unsigned i=0;i<12000;i++)inputs[i]=i&63;
    scan();for(unsigned i=0;i<8;i++)assert(store.slots[i].state==SAVE_EMPTY);
    assert(!save_track_write(&store,8,"BAD SLOT",track));assert(!save_track_write(&store,0,"        ",track));
    for(unsigned i=0;i<8;i++){assert(save_track_write(&store,i,"TRACK001",track));expect(i,track);}
    scan();
    /* Reuse the rotating spare repeatedly with all user slots occupied. */
    for(unsigned j=0;j<36;j++) {unsigned slot=j%8;assert(save_track_write(&store,slot,"TRACK002",other));expect(slot,other);}
    SaveReplay r=replay(0),info;
    assert(save_replay_write(&store,&r,inputs));assert(save_replay_info(&store,&info));
    assert(save_replay_read(&store,output,12000)==12000&&!memcmp(inputs,output,12000));
    r.ticks=12001;assert(!save_replay_write(&store,&r,inputs));r.ticks=12000;
    /* Rename keeps the content identity and the replay. */
    assert(save_track_write(&store,0,"RENAMED ",other));assert(save_replay_info(&store,&info));
    /* Every failed byte-write of a replacement must leave old or new intact. */
    memcpy(checkpoint,bytes,sizeof(bytes));
    for(int cut=0;cut<1876;cut++) {
        memcpy(bytes,checkpoint,sizeof(bytes));budget=cut;
        save_track_write(&store,0,"REPLACED",track);budget=-1;
        assert(save_track_read(&store,0,loaded));
        int old=!memcmp(loaded,other,1802),fresh=!memcmp(loaded,track,1802);assert(old||fresh);
        if(old)assert(save_replay_info(&store,&info));else assert(!save_replay_info(&store,&info));
        for(unsigned slot=1;slot<8;slot++)expect(slot,other);
        cases++;
    }
    /* Deletion commits a tombstone, including under every interrupted write. */
    for(int indexed=0;indexed<2;indexed++)for(int cut=0;cut<70;cut++) {
        memcpy(bytes,checkpoint,sizeof(bytes));save_scan(&store);budget=cut;
        if(indexed)save_track_delete_indexed(&store,0);else save_track_delete(&store,0);
        u16 live_state=store.slots[0].state;
        budget=-1;scan();
        if(indexed)assert(live_state==store.slots[0].state);
        if(store.slots[0].state==SAVE_TRACK){expect(0,other);assert(save_replay_info(&store,&info));}
        else {assert(store.slots[0].state==SAVE_DELETED);assert(!save_replay_info(&store,&info));}
        cases++;
    }
    memcpy(bytes,checkpoint,sizeof(bytes));assert(save_track_delete(&store,0));assert(!save_replay_info(&store,&info));
    assert(save_track_write(&store,0,"REUSED  ",other));assert(!save_replay_info(&store,&info));
    assert(store.slots[0].revision_lo!=r.revision_lo);
    r=replay(0);r.ticks=20;assert(save_replay_write(&store,&r,inputs));
    bytes[SAVE_REPLAY_START+128+3]^=1;assert(!save_replay_info(&store,&info));
    /* Corruption cannot make a new parent adopt stale replay bytes. */
    assert(save_replay_write(&store,&r,inputs));
    for(unsigned p=0;p<SAVE_RECORDS;p++)if(bytes[p*SAVE_RECORD_BYTES+5]==0)bytes[p*SAVE_RECORD_BYTES+20]^=1;
    scan();assert(store.slots[0].state==SAVE_DAMAGED);assert(!save_replay_info(&store,&info));
    assert(save_track_write(&store,0,"REPAIR  ",other));assert(!save_replay_info(&store,&info));
    /* Track and replay writes stay below the scores. */
    for(unsigned i=SAVE_SCORES_START;i<SAVE_BYTES;i++)assert(bytes[i]==255);
    /* Fill every table and exercise uncommitted bank writes and revisions. */
    SaveScore board[SAVE_SCORE_COUNT], score={1900,10,1,"ZZZZ9999",6,9,1};
    SaveScoreTrack key={0,0,0};
    memcpy(checkpoint,bytes,sizeof(bytes));
    for(u16 id=0;id<SAVE_SCORE_TRACKS;id++){
        key=(SaveScoreTrack){id,id>=SAVE_SCORE_STOCK_TRACKS?0x12345678:0,id>=SAVE_SCORE_STOCK_TRACKS?1:0};
        for(u16 row=0;row<SAVE_SCORE_COUNT;row++){
            score.ticks=1900-row*30;
            assert(save_score_submit(&store,&key,&score));
        }
        save_scores_read(&store,&key,board);
        for(u16 row=0;row<SAVE_SCORE_COUNT;row++){
            assert(board[row].ticks==1780+row*30&&board[row].car==10&&board[row].manual==1);
            assert(!memcmp(board[row].name,score.name,9));
            assert(board[row].opponent==6&&board[row].opponent_car==9&&board[row].won);
        }
    }
    key.revision_lo++;
    save_scores_read(&store,&key,board);assert(!board[0].ticks);
    key.revision_lo--;
    u8 scores_snapshot[SAVE_SCORES_BYTES];memcpy(scores_snapshot,bytes+SAVE_SCORES_START,sizeof(scores_snapshot));
    score.ticks=1500;
    for(u16 cut=0;cut<2*SAVE_SCORE_RECORD_BYTES+4;cut++){
        memcpy(bytes+SAVE_SCORES_START,scores_snapshot,sizeof(scores_snapshot));
        budget=cut;u16 committed=save_score_submit(&store,&key,&score);budget=-1;
        assert(committed==(cut>=SAVE_SCORE_RECORD_BYTES+3));
        save_scores_read(&store,&key,board);
        assert(board[0].ticks==(committed?1500:1780)&&board[4].ticks==(committed?1870:1900));
    }
    memcpy(bytes+SAVE_SCORES_START,scores_snapshot,sizeof(scores_snapshot));
    assert(save_score_submit(&store,&key,&score));save_scores_read(&store,&key,board);
    assert(board[0].ticks==1500&&board[4].ticks==1870);
    score.ticks=1870;assert(!save_score_submit(&store,&key,&score));
    assert(!memcmp(bytes,checkpoint,SAVE_SCORES_START));
    memset(bytes+SAVE_SCORES_START+SAVE_SCORES_BYTES,0x6a,SAVE_BYTES-SAVE_SCORES_START-SAVE_SCORES_BYTES);
    assert(save_scores_reset(&store));
    for(u16 i=0;i<SAVE_SCORES_BYTES;i++)assert(bytes[SAVE_SCORES_START+i]==0);
    for(u16 i=SAVE_SCORES_START+SAVE_SCORES_BYTES;i<SAVE_BYTES;i++)assert(bytes[i]==0x6a);
    replay_states();
    unsigned migrations=migration_checks();
    format_checks();
    printf("{\"passed\":true,\"cases\":%u,\"interrupted_track_writes\":1876,\"interrupted_deletions\":140,\"migration_interruptions\":%u,\"full_slots\":8,\"replay_ticks\":12000,\"reserve_untouched\":true,\"interrupted_format_recovered\":true}\n",cases,migrations);
}
