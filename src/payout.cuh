// Completed four-player riichi hand. Caller defines B = unsigned char.
// h includes win but excludes fixed groups. No honba, deposits or situational yaku.
// Pack (han, fu) to match HandCalculator's best-interpretation order. Zero fu
// denotes true yakuman, not kazoe. Common dora and riichi are applied last.
typedef unsigned long long hp_mask;

__device__ __forceinline__ int hp_pay(int score,int bonus,bool dealer,bool tsumo,bool riichi){
    if(!score)return 0;
    int fu=score&255, han=(score>>8)+int(riichi);
    if(!han)return 0; // Dora alone is never a yaku.
    int base;
    if(!fu) base=8000*((score>>8)/13);
    else{
        han+=bonus;
        base=han>=13?8000:han>=11?6000:han>=8?4000:han>=6?3000:han>=5?2000:
             min(2000,fu<<(han+2));
    }
    if(!tsumo)return ((dealer?6:4)*base+99)/100*100;
    int big=(2*base+99)/100;
    return 100*(dealer?3*big:big+2*((base+99)/100));
}

__device__ void hand_pay(const B *h,int win,const B *meta,int reds,int *out){
    // Unary bit planes: a tile occurs in layer j iff its multiplicity exceeds j.
    // This avoids mutable 34-byte copies and an explicit decomposition stack.
    const hp_mask one=1ULL, suited=(one<<27)-1, winds=15ULL<<27, dragons=7ULL<<31;
    const hp_mask honors=winds|dragons;
    const unsigned suits=1u|(1u<<9)|(1u<<18);
    const hp_mask terminals=suits*257u, outside=terminals|honors;
    const hp_mask green=(7ULL<<19)|(one<<23)|(one<<25)|(one<<32);
    hp_mask a=0,b=0,c=0,d=0;
    int bonus=reds;
    #pragma unroll 1
    for(int i=0;i<34;i++){
        int n=h[i];
        hp_mask bit=one<<i;
        if(n>0)a|=bit;
        if(n>=2)b|=bit;
        if(n>=3)c|=bit;
        if(n==4)d|=bit;
        bonus+=n*meta[i];
    }
    const int fixed=meta[36], seat=meta[34], roundwind=meta[35];
    const hp_mask sw=one<<(27+seat), rw=one<<(27+roundwind), winning=one<<win;
    int open=0,kans=0,ankans=0,fixed_fu=0;
    hp_mask all=a, fixed_trips=0;
    unsigned fixed_runs=0;
    #pragma unroll 1
    for(int j=0;j<fixed;j++){
        int t=meta[37+2*j], kind=meta[38+2*j];
        hp_mask bit=one<<t;
        open|=kind!=4;
        if(kind==1){
            fixed_runs|=1u<<t;
            all|=7ULL<<t;
            bonus+=meta[t]+meta[t+1]+meta[t+2];
        }else{
            fixed_trips|=bit;
            all|=bit;
            kans+=kind>=3;
            ankans+=kind==4;
            fixed_fu+=(kind==4?16:kind==3?8:2)*((bit&outside)?2:1);
            bonus+=meta[t]*(kind>=3?4:3);
        }
    }
    const bool closed=!open;
    bool honors_present=(all&honors)!=0;
    int suit_count=int((all&511)!=0)+int((all&(511ULL<<9))!=0)+int((all&(511ULL<<18))!=0);
    int base_han=int(!(all&outside))+2*int(!(all&~outside));
    if(suit_count==1)base_han+=(honors_present?3:6)-open;
    int common=int(!(all&suited))+int(!(all&~terminals))+int(!(all&~green))+int(kans==4);
    int ts=0,rs=0;
    if(!fixed){
        if(a==outside){
            common=1+int((b&winning)!=0); // kokushi, including 13-way wait
        }else if(!honors_present && suit_count==1 && __popcll(a)==9 &&
                 __popcll(c&terminals)==2){
            common=1+int(h[win]==2 || h[win]==4); // nine gates
        }
        if(__popcll(b)==7){
            ts=common?common*13*256:(base_han+3)*256+25;
            rs=common?common*13*256:(base_han+2)*256+25;
        }
        if(common && (a==outside || (!honors_present && __popcll(a)==9))){
            ts=rs=common*13*256;
            b=0; // no other stackable yakuman on these two forms
        }
    }
    // A triplet can be taken at most once per face. For each head, enumerate
    // subsets of the remaining triplet faces (at most 2^4), then runs from
    // the lowest occupied tile are forced. Honor triplets are mandatory.
    for(hp_mask heads=b;heads;heads&=heads-1){
        hp_mask head=heads&(-heads);
        hp_mask x=(a&~head)|(c&head), y=(b&~head)|(d&head);
        hp_mask z=c&~head, w=d&~head;
        if((x&honors)!=(z&honors) || (w&honors))continue;
        const hp_mask choices=z&suited;
        hp_mask sub=choices;
        do {
            hp_mask trips=sub|(z&honors);
            hp_mask p0=(x&~trips)|(w&trips), p1=y&~trips, p2=z&~trips, p3=w&~trips;
            unsigned runs=0,odd=0;
            bool valid=true;
            #pragma unroll 1
            while(p0){
                int t=__ffsll(p0)-1;
                hp_mask mask=7ULL<<t;
                if(t%9>6 || (p0&mask)!=mask){valid=false;break;}
                runs|=1u<<t;
                odd^=1u<<t;
                p0=(p0&~mask)|(p1&mask);
                p1=(p1&~mask)|(p2&mask);
                p2=(p2&~mask)|(p3&mask);
                p3&=~mask;
            }
            if(valid){
                const hp_mask all_trips=trips|fixed_trips;
                unsigned seq=runs|fixed_runs;
                int winds_n=__popcll(all_trips&winds), dragons_n=__popcll(all_trips&dragons);
                int yak=common+int(dragons_n==3)+2*int(winds_n==4)+int(winds_n==3 && (head&winds));
                int han=base_han+dragons_n+int((all_trips&sw)!=0)+int((all_trips&rw)!=0);
                han+=2*int(dragons_n==2 && (head&dragons))+2*int(kans==3)+2*int(!seq);
                if((all_trips&suited)&(all_trips>>9)&(all_trips>>18)&511)han+=2;
                if(seq){
                    if((head&outside) && !(all_trips&~outside) && !(seq&~(65u*suits)))
                        han+=(honors_present?2:3)-open;
                    if(seq&(seq>>3)&(seq>>6)&suits)han+=2-open;
                    if(seq&(seq>>9)&(seq>>18))han+=2-open;
                    if(closed){
                        int doubles=(4-__popcll(all_trips)-__popc(odd))/2;
                        han+=doubles==2?3:doubles;
                    }
                }
                // Multiple possible winning groups: prefer a two-sided wait
                // for pinfu. Otherwise maximize wait fu, and assign ron to
                // any eligible run before turning a concealed triplet open.
                int r=win%9;
                bool start=(runs&winning)!=0, middle=((runs<<1)&winning)!=0;
                bool end=((runs<<2)&winning)!=0, tanki=(head&winning)!=0;
                bool wide=(start && r!=6)||(end && r!=2);
                bool narrow=tanki || middle || (start && r==6) || (end && r==2);
                bool ron_trip=!(start || middle || end) && (trips&winning);
                int concealed=__popcll(trips)+ankans;
                int ron_concealed=concealed-int(ron_trip);
                int fu=fixed_fu+4*(__popcll(trips)+__popcll(trips&outside))
                       +2*(int((head&sw)!=0)+int((head&rw)!=0)+int((head&dragons)!=0));
                bool pinfu=closed && !fu && wide;
                han+=int(pinfu);
                if(!pinfu && narrow)fu+=2;
                int tf=pinfu?20:((22+fu+9)/10)*10;
                int rf=max(30,((30-10*open+fu-(ron_trip?((winning&outside)?4:2):0)+9)/10)*10);
                int yt=yak+int(concealed==4)*(1+int(tanki));
                int yr=yak+int(ron_concealed==4)*(1+int(tanki));
                ts=max(ts,yt?yt*13*256:(han+int(closed)+2*int(concealed==3))*256+tf);
                rs=max(rs,yr?yr*13*256:(han+2*int(ron_concealed==3))*256+rf);
            }
            if(!sub)break;
            sub=(sub-1)&choices;
        }while(true);
    }
    out[0]=hp_pay(ts,bonus,seat==0,true,false);
    out[1]=hp_pay(rs,bonus,seat==0,false,false);
    out[2]=closed?hp_pay(ts,bonus,seat==0,true,true):0;
    out[3]=closed?hp_pay(rs,bonus,seat==0,false,true):0;
}
