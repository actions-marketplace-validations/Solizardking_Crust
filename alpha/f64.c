/* Ordered binary64 kernels. Compile without contraction or fast-math. */
#include <math.h>
#include <stddef.h>

/* Vectorize columns, never the reduction axis. Unaligned loads use
   memcpy so the native candidate has no alias or alignment dependency. */
#include <string.h>
typedef double v4 __attribute__((vector_size(32)));
typedef double v2 __attribute__((vector_size(16)));

#define BLOCK(W, V) do { \
    V u0={0},u1={0},u2={0},u3={0}; \
    for(int t=0;t<k;t++){ \
        const double x=a[i*k+t],*q=b+t*n+j; V v; \
        memcpy(&v,q,sizeof v); u0=u0+v*x; \
        if(W>=8){memcpy(&v,q+4,sizeof v);u1=u1+v*x;} \
        if(W>=16){memcpy(&v,q+8,sizeof v);u2=u2+v*x; \
                   memcpy(&v,q+12,sizeof v);u3=u3+v*x;} \
    } \
    double *dst=out+i*n+j; \
    memcpy(dst,&u0,sizeof u0); \
    if(W>=8)memcpy(dst+4,&u1,sizeof u1); \
    if(W>=16){memcpy(dst+8,&u2,sizeof u2);memcpy(dst+12,&u3,sizeof u3);} \
} while(0)

void alpha_matmul(const double *a,const double *b,double *out,int m,int k,int n) {
    for(int i=0;i<m;i++){
        int j=0;
        for(;j+16<=n;j+=16) BLOCK(16,v4);
        if(j+8<=n){BLOCK(8,v4);j+=8;}
        if(j+4<=n){BLOCK(4,v4);j+=4;}
        if(j+2<=n){BLOCK(2,v2);j+=2;}
        if(j<n){
            double s=0.;
            for(int t=0;t<k;t++)s=s+a[i*k+t]*b[t*n+j];
            out[i*n+j]=s;
        }
    }
}

/* Inputs are prevalidated; caller allocates output and keeps original
   parameters separate. p and e share storage, all updates from old state. */
void alpha_fit(const double *x,const double *y,double *w,double *b,
               int m,int k,int n,int steps,double rate) {
    double xt[64*64], e[64*64], dw[64*64], db[64], ones[64];
    for(int i=0;i<m;i++) {
        ones[i]=1.0;
        for(int j=0;j<k;j++) xt[j*m+i]=x[i*k+j];
    }
    for(int t=0;t<steps;t++) {
        alpha_matmul(x,w,e,m,k,n);
        for(int i=0;i<m;i++)
            for(int j=0;j<n;j++)e[i*n+j]=(e[i*n+j]+b[j])-y[i*n+j];
        alpha_matmul(xt,e,dw,k,m,n);
        alpha_matmul(ones,e,db,1,m,n);
        for(int j=0;j<k*n;j++)w[j]=w[j]-rate*(dw[j]+dw[j]);
        for(int j=0;j<n;j++)b[j]=b[j]-rate*(db[j]+db[j]);
    }
}
