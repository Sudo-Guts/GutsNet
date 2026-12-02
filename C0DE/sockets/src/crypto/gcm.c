/* GCM: SP 800-38D algorithms 1-5, fixed 96-bit IV and 128-bit tag. */
#include "gcm.h"
#include <string.h>
static void multiply(uint8_t x[16], const uint8_t h[16])
{
    uint8_t z[16] = {0}, v[16];
    memcpy(v,h,16);
    for (unsigned i=0; i<128; ++i) {
        uint8_t mask=(uint8_t)(0u-((x[i/8]>>(7-i%8))&1u));
        for (unsigned j=0; j<16; ++j) z[j]^=v[j]&mask;
        uint8_t low=v[15]&1;
        for (unsigned j=15; j>0; --j) v[j]=(v[j]>>1)|(v[j-1]<<7);
        v[0]=(v[0]>>1)^(0xe1u & (0u-low));
    }
    memcpy(x,z,16); secure_clear(z,16); secure_clear(v,16);
}
static void hash_data(uint8_t y[16], const uint8_t h[16], const uint8_t *p, size_t n)
{
    while (n) {
        size_t count=n<16?n:16;
        for (size_t i=0;i<count;++i) y[i]^=p[i];
        multiply(y,h); p+=count; n-=count;
    }
}
static void be64(uint8_t *p, uint64_t n)
{
    for (unsigned i=0;i<8;++i) { p[7-i]=(uint8_t)n; n>>=8; }
}
static void authenticate(const aes128_ctx *ctx, const uint8_t iv[16],
    const uint8_t *aad,size_t an,const uint8_t *c,size_t n,uint8_t tag[16])
{
    uint8_t h[16]={0}, y[16]={0}, lengths[16];
    aes128_encrypt(ctx,h,h);
    hash_data(y,h,aad,an); hash_data(y,h,c,n);
    be64(lengths,(uint64_t)an*8); be64(lengths+8,(uint64_t)n*8);
    hash_data(y,h,lengths,16);
    aes128_encrypt(ctx,iv,tag);
    for (unsigned i=0;i<16;++i) tag[i]^=y[i];
    secure_clear(h,16); secure_clear(y,16); secure_clear(lengths,16);
}
static void ctr(const aes128_ctx *ctx,const uint8_t iv[16],
    const uint8_t *in,size_t n,uint8_t *out)
{
    uint8_t count[16], stream[16];
    memcpy(count,iv,16);
    while (n) {
        for (unsigned i=16;i>12;--i) if (++count[i-1]) break;
        aes128_encrypt(ctx,count,stream);
        size_t step=n<16?n:16;
        for (size_t i=0;i<step;++i) out[i]=in[i]^stream[i];
        in+=step; out+=step; n-=step;
    }
    secure_clear(count,16); secure_clear(stream,16);
}
static int valid(const uint8_t *key,const uint8_t *nonce,size_t nn,
    const uint8_t *aad,size_t an,const uint8_t *in,size_t n,
    const uint8_t *out,const uint8_t *tag)
{
    return key && nonce && nn==12 && tag && (!an || aad) &&
        (!n || (in && out)) && (uint64_t)an<=UINT64_MAX/8 &&
        (uint64_t)n<=UINT64_C(68719476704); /* (2^32-2) blocks */
}
static void setup(aes128_ctx *ctx,const uint8_t key[16],const uint8_t *nonce,uint8_t iv[16])
{
    aes128_init(ctx,key); memcpy(iv,nonce,12); memset(iv+12,0,4); iv[15]=1;
}
int gcm_encrypt(const uint8_t key[16],const uint8_t *nonce,size_t nn,
    const uint8_t *aad,size_t an,const uint8_t *p,size_t n,uint8_t *c,uint8_t tag[16])
{
    if (!valid(key,nonce,nn,aad,an,p,n,c,tag)) return -1;
    aes128_ctx ctx; uint8_t iv[16]; setup(&ctx,key,nonce,iv);
    ctr(&ctx,iv,p,n,c); authenticate(&ctx,iv,aad,an,c,n,tag);
    secure_clear(&ctx,sizeof(ctx)); secure_clear(iv,16); return 0;
}
int gcm_decrypt(const uint8_t key[16],const uint8_t *nonce,size_t nn,
    const uint8_t *aad,size_t an,const uint8_t *c,size_t n,const uint8_t tag[16],uint8_t *p)
{
    if (!valid(key,nonce,nn,aad,an,c,n,p,tag)) return -1;
    aes128_ctx ctx; uint8_t iv[16], expected[16]; setup(&ctx,key,nonce,iv);
    authenticate(&ctx,iv,aad,an,c,n,expected);
    uint8_t diff=0;
    for (unsigned i=0;i<16;++i) diff|=expected[i]^tag[i];
    if (!diff) ctr(&ctx,iv,c,n,p); /* Never decrypt unauthenticated bytes. */
    secure_clear(&ctx,sizeof(ctx)); secure_clear(iv,16); secure_clear(expected,16);
    return diff?-1:0;
}
