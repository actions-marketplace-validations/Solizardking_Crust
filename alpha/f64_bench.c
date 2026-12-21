#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <string.h>
#include <math.h>

void alpha_matmul(const double*,const double*,double*,int,int,int);
void alpha_fit(const double*,const double*,double*,double*,int,int,int,int,double);

static unsigned long long now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) abort();
    return (unsigned long long)t.tv_sec*1000000000ULL+(unsigned long long)t.tv_nsec;
}
static void one(int train,int m,int k,int n) {
    double a[4096],b[4096],w[4096],bias[64],w0[4096]={0},b0[64]={0};
    int bn=train?m*n:k*n;
    for(int i=0;i<m*k;i++)a[i]=(i%19-9)/8.0;
    for(int i=0;i<bn;i++)b[i]=(i%13-6)/8.0;
    if(train&&m==4) {
        const double x[]={1,-2,.5,.25,1,-1,-.5,.75,2,1.25,-.25,.75},
          y[]={1,-1,.5,.25,-.75,1.5,.125,-.5},
          z[]={.125,-.25,.375,.5,-.125,.25}, z0[]={.0625,-.125};
        memcpy(a,x,sizeof x);memcpy(b,y,sizeof y);
        memcpy(w0,z,sizeof z);memcpy(b0,z0,sizeof z0);
    }
    for(int q=0;q<10;q++) {
        if(train) {
            memcpy(w,w0,(size_t)(k*n)*sizeof(double));
            memcpy(bias,b0,(size_t)n*sizeof(double));
            alpha_fit(a,b,w,bias,m,k,n,20,.001);
        } else alpha_matmul(a,b,w,m,k,n);
    }
    unsigned count=10; unsigned long long dt=0;
    for(;;) {
        unsigned long long t0=now();
        for(unsigned q=0;q<count;q++) {
            if(train) {
                memcpy(w,w0,(size_t)(k*n)*sizeof(double));
                memcpy(bias,b0,(size_t)n*sizeof(double));
                alpha_fit(a,b,w,bias,m,k,n,20,.001);
            } else alpha_matmul(a,b,w,m,k,n);
        }
        dt=now()-t0;
        if(dt>=50000000)break;
        if(count>(1u<<26))abort();
        count*=2;
    }
    printf("%s %d %d %d %u %llu\n",train?"TRAIN":"SIMD",m,k,n,count,dt);
    for(int i=0;i<(train?k*n:m*n);i++)printf("%a\n",w[i]);
    if(train)for(int i=0;i<n;i++)printf("%a\n",bias[i]);
}
int main(int argc,char **argv) {
    if(argc>2||(argc==2&&strcmp(argv[1],"--reverse")))return 2;
    const int cases[5][4]={{0,13,17,11},{0,32,32,32},{0,64,64,64},{1,4,3,2},{1,32,16,8}};
    for(int i=0;i<5;i++) {
        const int *p=cases[argc==2?4-i:i];
        one(p[0],p[1],p[2],p[3]);
    }
    return 0;
}
