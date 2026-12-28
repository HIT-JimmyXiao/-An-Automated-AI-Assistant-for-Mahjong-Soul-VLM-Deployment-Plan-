// One CUDA thread follows one sampled, physical, no-replacement draw path.
// All alternatives in the same decision share the same wall permutations.
typedef unsigned long long U;
typedef unsigned char B;
__device__ __constant__ int pow5[9]={1,5,25,125,625,3125,15625,78125,390625};

__device__ int part(U x,int k){ return int(x>>(4*k))&15; }

__device__ void merge(U x, U y, int *out) {
    #pragma unroll
    for (int n=0;n<=4;n++) {
        int a=15,b=15;
        #pragma unroll
        for(int k=0;k<=n;k++){
            int v=part(x,k), w=part(y,n-k);
            a=min(a,v+w);
            b=min(b,min(part(x,k+5)+w, v+part(y,n-k+5)));
        }
        out[n]=a; out[n+5]=b;
    }
}

__device__ int distance(const U *s, const U *z, int *code, int needed, int special) {
    int l[10],r[10];
    merge(s[code[0]],s[code[1]],l);
    merge(s[code[2]],z[code[3]],r);
    int best=15;
    #pragma unroll
    for(int i=0;i<5;i++) if(i<=needed)
        best=min(best,min(l[i]+r[needed-i+5],l[i+5]+r[needed-i]));
    return min(best-1,special);
}

__device__ int terminal(int t){return t>=27 || t%9==0 || t%9==8;}
__device__ int special(int distinct,int pairs,int ends,int endpairs){
    return min(6-pairs+max(0,7-distinct),13-ends-int(endpairs>0));
}

__device__ int keep(const B *h, const B *bonus, int t) {
    int n=h[t], r=t%9, v=bonus[t]+(n>=3?105:n==2?48:0);
    if (t<27) {
        v+=min(r,8-r)*2;
        if(r && h[t-1])v+=25;
        if(r<8 && h[t+1])v+=25;
        if(r>1 && h[t-2])v+=13;
        if(r<7 && h[t+2])v+=13;
    }
    return v;
}

extern "C" __global__ void simulate(const U *s,const U *z,const B *roots,
    const B *walls,const B *bonus,const U *first,B *out,int trials,int depth,
    B *trace, int samples, const B *state) {
    int c=blockIdx.y, j=blockIdx.x*blockDim.x+threadIdx.x;
    if(j>=trials)return;
    int code[4]={0},distinct=0,pairs=0,ends=0,endpairs=0,n=0;
    B h[34],tiles[14];
    const B *root=roots+c*35;
    const B *ctx=state+c*96;
    unsigned red=ctx[45];
    int focus=int(ctx[52])-1;
    B *dst=out+2*(c*trials+j);
    for(int t=0;t<34;t++){
        int cnt=h[t]=root[t]; code[t/9]+=cnt*pow5[t%9];
        distinct+=cnt>0; pairs+=cnt>1;
        if(terminal(t)){ends+=cnt>0;endpairs+=cnt>1;}
        for(int k=0;k<cnt;k++) tiles[n++]=t;
    }
    int needed=(n-1)/3;
    int sh=distance(s,z,code,needed,n==13?special(distinct,pairs,ends,endpairs):15);
    dst[0]=sh+1;dst[1]=0;
    if(sh<=0)return;
    for(int turn=1;turn<=root[34];turn++){
        int face=walls[j*depth+turn-1],q=face&63, prev=h[q]++;
        if(face&64) red|=1u<<(q/9);
        tiles[n]=q;code[q/9]+=pow5[q%9];
        distinct+=prev==0;pairs+=prev==1;
        if(terminal(q)){ends+=prev==0;endpairs+=prev==1;}
        int sh14=distance(s,z,code,needed,n==13?special(distinct,pairs,ends,endpairs):15);
        if(sh14<=0){dst[1]=turn;break;}
        // Reuse the exact CPU enumeration on the first draw. Sample ties
        // across the paired trials, so a gapped neighbor cannot override
        // a larger live improvement set with the same shanten.
        int drop=n;
        U allowed=turn==1 && focus<0 ? first[c*34+q] : 0;
        if(allowed){
            int skip=j % __popcll(allowed);
            while(skip-- > 0) allowed &= allowed-1;
            int face=__ffsll(allowed)-1;
            for(int k=0;k<=n;k++) if(tiles[k]==face){drop=k;break;}
        }else{
        // Deeper draws use a bounded heuristic preserving best shanten.
        unsigned int tested=0;
        for(int attempt=0;attempt<=n;attempt++){
            int best=10000;
            for(int k=0;k<=n;k++){
                if(tested & (1u<<k))continue;
                int tt=tiles[k];
                int val=keep(h,bonus,tt);
                if(tt<27 && tt%9==4 && h[tt]==1 && (red&(1u<<(tt/9))))val+=25;
                if(focus>=0)val+=tt/9==focus ? 58 : (tt>=27?16:0);
                if(val<=best){best=val;drop=k;}
            }
            int t=tiles[drop],m=h[t],e=terminal(t);
            if(t==q && sh14==sh)break;
            code[t/9]-=pow5[t%9];
            int sp=n==13?special(distinct-(m==1),pairs-(m==2),ends-e*(m==1),endpairs-e*(m==2)):15;
            int after=distance(s,z,code,needed,sp);
            code[t/9]+=pow5[t%9];
            if(after==sh14)break;
            tested|=1u<<drop;
        }
        }
        int t=tiles[drop],m=--h[t];
        if(j<samples) trace[(c*depth+turn-1)*samples+j]=t;
        if(!m && t<27 && t%9==4)red&=~(1u<<(t/9));
        code[t/9]-=pow5[t%9];
        distinct-=m==0; pairs-=m==1;
        if(terminal(t)){ends-=m==0;endpairs-=m==1;}
        tiles[drop]=q;
        sh=sh14;
    }
}
