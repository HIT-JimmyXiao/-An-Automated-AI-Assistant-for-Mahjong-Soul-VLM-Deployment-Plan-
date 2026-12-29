// Resolve every live completion of each possible discard at first tenpai.
// No future wall tile may be inspected at this point.
typedef unsigned short Block;
__device__ U completed_faces(const Block *s, const Block *z, int *code,
                              const B *h, bool closed) {
    int flags[4]={s[code[0]],s[code[1]],s[code[2]],z[code[3]]};
    U mask=0;
    #pragma unroll
    for(int i=0;i<4;i++){
        int ok=512,pairs=(flags[i]>>11)&1;
        #pragma unroll
        for(int j=0;j<4;j++) if(j!=i){
            ok &= flags[j]; pairs+=(flags[j]>>10)&1;
        }
        if(ok && pairs==1) mask|=U(flags[i]&511)<<(9*i);
    }
    if(closed){
        U single=0, missing=0, outside=0;
        int pairs=0,ends=0;
        for(int i=0;i<34;i++){
            pairs+=h[i]==2;
            if(h[i]==1)single|=1ull<<i;
            if(terminal(i)){
                outside|=1ull<<i;
                if(!h[i])missing|=1ull<<i;
                ends+=h[i];
            }
        }
        if(pairs==6)mask|=single;
        if(ends==13 && __popcll(missing)<=1)mask|=missing?missing:outside;
    }
    return mask;
}

__device__ int redbit(int t){
    return (t<27 && t%9==4) ? 1<<(t/9) : 0;
}

// info rows are [P(win), gross, lost stick, live tenpai, honitsu win,
// chinitsu win, P(ron), squared net (gross minus lost stick)] summed by the host.
extern "C" __global__ void finish(const Block *s,const Block *z,
        const B *roots,const B *walls,const B *meta,const B *hist,
        const B *trace,const float *release,const float *survive,
        float *info,int trials,int depth,int samples){
    int c=blockIdx.y,j=blockIdx.x*blockDim.x+threadIdx.x;
    if(j>=samples)return;
    float *dst=info+8*(c*samples+j);
    #pragma unroll
    for(int i=0;i<8;i++)dst[i]=0;
    int turn=hist[2*(c*trials+j)+1];
    if(!turn)return;
    const B *m=meta+c*96;
    int elapsed=m[44]+4*(turn-1)+1;
    int left=m[48],extra=300*m[49]+1000*m[50];
    if(elapsed>=left)return;
    int hred=m[45],available=m[46],fixed=m[47];
    U river=0;
    for(int k=0;k<5;k++)river|=U(m[53+k])<<(8*k);
    B h[34],stock[34];
    int code[4]={0};
    for(int i=0;i<34;i++){
        h[i]=roots[35*c+i]; stock[i]=m[58+i];
        code[i/9]+=h[i]*pow5[i%9];
    }
    // Restore only draws/choices through the first ready point. Red fives
    // are retained when a normal five of that face can be discarded.
    for(int k=0;k<turn;k++){
        int face=walls[j*depth+k],q=face&63;
        if(face&64){hred|=redbit(q);available&=~redbit(q);}
        stock[q]--; h[q]++;code[q/9]+=pow5[q%9];
        if(k+1<turn){
            int t=trace[(c*depth+k)*samples+j];
            if(!--h[t])hred&=~redbit(t);
            code[t/9]-=pow5[t%9];river|=1ull<<t;
        }
    }
    int suits[4]={0};
    for(int i=0;i<34;i++)suits[i/9]+=h[i];
    for(int i=0;i<m[36];i++)suits[m[37+2*i]/9]++;
    const float inv=1.f/max(1,int(m[51])-turn);
    float prior=survive[71+elapsed],best=0;
    bool can_declare=m[43] && left-elapsed>=4;
    for(int t=0;t<34;t++){
        if(!h[t])continue;
        --h[t];code[t/9]-=pow5[t%9];
        U mask=completed_faces(s,z,code,h,m[36]==0);
        if(mask){
            bool furi=(mask&(river|(1ull<<t)))!=0;
            int reds=fixed+__popc(hred&~(h[t]?0:redbit(t)));
            // Slots 0..3 are tsumo then each of the three possible discards.
            // Slots 4..7 give the same four opportunities after declaration.
            float p[8]={0},v[8]={0},mixed[8]={0},pure[8]={0};
            while(mask){
                int w=__ffsll(mask)-1;mask&=mask-1;
                if(stock[w]==0 || h[w]==4)continue;
                int red=(available&redbit(w))!=0;
                suits[t/9]--;suits[w/9]++;
                bool flush=(int(suits[0]>0)+int(suits[1]>0)+int(suits[2]>0)==1);
                bool has_honor=suits[3]>0;
                suits[t/9]++;suits[w/9]--;
                ++h[w];
                for(int aka=0;aka<=red;aka++){
                    int n=aka?1:stock[w]-red;
                    if(!n)continue;
                    int pay[4]={0};
                    hand_pay(h,w,m,reds+aka,pay);
                    #pragma unroll
                    for(int a=0;a<8;a++){
                        int r=a&3;
                        if((r && furi) || (a>=4&&!can_declare))continue;
                        int pts=pay[(a>=4)*2+int(r>0)];
                        if(!pts)continue;
                        float rate=n*inv*(r?release[34*(r-1)+w]:1.f);
                        p[a]+=rate;v[a]+=rate*(pts+extra);
                        if(flush && has_honor)mixed[a]+=rate;
                        if(flush && !has_honor)pure[a]+=rate;
                    }
                }
                --h[w];
            }
            for(int ri=0;ri<=int(can_declare);ri++){
                float alive=1.f,ph=0,ev=0,pm=0,pc=0,pr=0;
                for(int slot=elapsed;slot<left;slot++){
                    int a=ri*4+((slot-elapsed+1)&3);
                    ph+=alive*p[a];ev+=alive*v[a];
                    if(a&3)pr+=alive*p[a];
                    pm+=alive*mixed[a];pc+=alive*pure[a];
                    alive*=survive[slot]*max(0.f,1.f-p[a]);
                }
                float cost=ri*1000.f*(1.f-ph);
                // Same choice as offense._consider. Payout moments stay in points.
                float net=ev-cost,merit=net+600.f*ph;
                if(merit>best){
                    best=merit;
                    dst[0]=prior*ph;dst[1]=prior*ev;dst[2]=prior*cost;
                    dst[3]=1;dst[4]=prior*pm;dst[5]=prior*pc;dst[6]=prior*pr;
                    dst[7]=prior*prior*net*net;
                }
            }
        }
        ++h[t];code[t/9]+=pow5[t%9];
    }
}
