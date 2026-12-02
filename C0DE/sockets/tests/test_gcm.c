/* Offline known-answer tests, plus adversarial/roundtrip API checks. */
#define _POSIX_C_SOURCE 200809L
#include "gcm.h"
#include "echo_frame.h"
#include <signal.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "nist_gcm_vectors.h"
static size_t hex(const char *s,uint8_t *out)
{
    size_t n=strlen(s)/2;
    for(size_t i=0;i<n;++i) { unsigned v; assert(sscanf(s+2*i,"%2x",&v)==1); out[i]=(uint8_t)v; }
    return n;
}
static volatile sig_atomic_t interruptions;
static void tick(int sig) { (void)sig; ++interruptions; }
static void transport_test(void)
{
    char path[]="/tmp/gutsnet-nonce-test-XXXXXX";
    int file=mkstemp(path); assert(file>=0); close(file);
    assert(setenv("GUTSNET_NONCE_STATE",path,1)==0);
    int pair[2]; assert(socketpair(AF_UNIX,SOCK_STREAM,0,pair)==0);
    int small=512;
    assert(setsockopt(pair[1],SOL_SOCKET,SO_SNDBUF,&small,sizeof(small))==0);
    uint8_t key[16]={0}, *message=malloc(65536); assert(message);
    for(size_t i=0;i<65536;++i) message[i]=(uint8_t)i;
    pid_t pid=fork(); assert(pid>=0);
    if(!pid) {
        close(pair[0]);
        struct timespec delay={.tv_nsec=50000000}; nanosleep(&delay,NULL);
        int rc=echo_send(pair[1],key,0,message,65536);
        close(pair[1]); _exit(rc?1:0);
    }
    close(pair[1]);
    struct sigaction action={0}, previous;
    action.sa_handler=tick; sigemptyset(&action.sa_mask);
    assert(sigaction(SIGALRM,&action,&previous)==0);
    struct itimerval timer={.it_value={.tv_usec=1000},.it_interval={.tv_usec=1000}};
    assert(setitimer(ITIMER_REAL,&timer,NULL)==0);
    uint8_t *plain=NULL; size_t n=0;
    assert(echo_receive(pair[0],key,0,&plain,&n)==1);
    assert(n==65536 && !memcmp(plain,message,n) && interruptions>0);
    memset(&timer,0,sizeof(timer)); assert(setitimer(ITIMER_REAL,&timer,NULL)==0);
    assert(sigaction(SIGALRM,&previous,NULL)==0);
    secure_clear(plain,n); free(plain); plain=NULL;
    assert(echo_receive(pair[0],key,0,&plain,&n)==0);
    close(pair[0]);
    int status; assert(waitpid(pid,&status,0)==pid && WIFEXITED(status) && WEXITSTATUS(status)==0);
    free(message); unlink(path);
    puts("Transport: small send buffer, partial writes, EINTR and clean EOF: OK");
}
int main(void)
{
    uint8_t key[16],iv[12],aad[1024],p[1024],c[1024],tag[16],out[1024],expected[1024];
    aes128_ctx ctx;
    hex("000102030405060708090a0b0c0d0e0f",key);
    hex("00112233445566778899aabbccddeeff",p);
    hex("69c4e0d86a7b0430d8cdb78070b4c55a",expected);
    aes128_init(&ctx,key); aes128_encrypt(&ctx,p,out); assert(!memcmp(out,expected,16));
    for(size_t v=0;v<sizeof(vectors)/sizeof(vectors[0]);++v) {
        const struct vector *t=&vectors[v];
        hex(t->key,key); hex(t->iv,iv); hex(t->tag,tag);
        size_t an=hex(t->aad,aad), n=hex(t->ct,c); hex(t->pt,p);
        memset(out,0xa5,sizeof(out));
        int rc=gcm_decrypt(key,iv,12,aad,an,c,n,tag,out);
        if(t->fail) { assert(rc<0); for(size_t i=0;i<sizeof(out);++i) assert(out[i]==0xa5); }
        else {
            assert(!rc && !memcmp(out,p,n));
            assert(!gcm_encrypt(key,iv,12,aad,an,p,n,out,expected));
            assert(!memcmp(out,c,n) && !memcmp(expected,tag,16));
        }
    }
    memset(key,0,16); memset(iv,0,12); memset(aad,7,33);
    for(size_t n=0;n<=257;++n) {
        for(size_t i=0;i<n;++i) p[i]=(uint8_t)i;
        assert(!gcm_encrypt(key,iv,12,aad,33,p,n,c,tag));
        assert(!gcm_decrypt(key,iv,12,aad,33,c,n,tag,out)); assert(!memcmp(p,out,n));
        for(unsigned mode=0;mode<5;++mode) {
            if(mode==0) tag[0]^=1;
            if(mode==1) key[0]^=1;
            if(mode==2) aad[0]^=1;
            if(mode==3) iv[0]^=1;
            if(mode==4) { if(!n) continue; c[n-1]^=1; }
            memset(out,0xa5,sizeof(out));
            assert(gcm_decrypt(key,iv,12,aad,33,c,n,tag,out)<0);
            for(size_t i=0;i<sizeof(out);++i) assert(out[i]==0xa5);
            if(mode==0) tag[0]^=1;
            if(mode==1) key[0]^=1;
            if(mode==2) aad[0]^=1;
            if(mode==3) iv[0]^=1;
            if(mode==4) c[n-1]^=1;
        }
        assert(!gcm_decrypt(key,iv,12,aad,33,c,n,tag,c)); assert(!memcmp(c,p,n));
    }
    assert(gcm_encrypt(key,iv,11,NULL,0,p,1,c,tag)<0);
    assert(gcm_decrypt(key,iv,13,NULL,0,c,1,tag,p)<0);
    assert(gcm_encrypt(key,iv,12,NULL,1,p,1,c,tag)<0);
    assert(gcm_encrypt(key,iv,12,NULL,0,p,(size_t)68719476705ULL,c,tag)<0);
    assert(!gcm_encrypt(key,iv,12,NULL,0,NULL,0,NULL,tag));
    printf("FIPS 197 AES: OK; NIST GCM: %zu; lengths 0..257 and tampering: OK\n",sizeof(vectors)/sizeof(vectors[0]));
    transport_test();
    return 0;
}
