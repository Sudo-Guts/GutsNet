#define _GNU_SOURCE
#include "secure_random.h"
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <unistd.h>
int secure_random(void *p, size_t n)
{
    uint8_t *out=p;
    while(n) {
        ssize_t got=getrandom(out,n,0);
        if(got<0) { if(errno==EINTR) continue; return -1; }
        if(!got) return -1;
        out+=got; n-=(size_t)got;
    }
    return 0;
}
static int private_file(int fd)
{
    struct stat st;
    return fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_uid==geteuid()
        && (st.st_mode&077)==0 && st.st_nlink==1;
}
static int full_io(int fd,uint8_t *p,size_t n,int writing)
{
    while(n) {
        ssize_t k=writing?write(fd,p,n):read(fd,p,n);
        if(k<0 && errno==EINTR) continue;
        if(k<=0) return -1;
        p+=k; n-=(size_t)k;
    }
    return 0;
}
int load_echo_keys(uint8_t keys[32])
{
    const char *path=getenv("GUTSNET_KEYS");
    if(!path) return -1;
    int fd=open(path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC);
    if(fd<0) return -1;
    struct stat st;
    int ok=private_file(fd) && fstat(fd,&st)==0 && st.st_size==32
        && full_io(fd,keys,32,0)==0 && memcmp(keys,keys+16,16)!=0;
    close(fd);
    if(!ok) secure_clear(keys,32);
    return ok?0:-1;
}
int reserve_nonce(const uint8_t key[16],uint8_t nonce[12])
{
    const char *path=getenv("GUTSNET_NONCE_STATE");
    if(!path) return -1;
    /* Pre-create the ledger durably; never silently recreate lost history. */
    int fd=open(path,O_RDWR|O_NOFOLLOW|O_CLOEXEC);
    if(fd<0) return -1;
    int result=-1;
    aes128_ctx ctx; uint8_t id[16]={0}, record[28];
    aes128_init(&ctx,key); aes128_encrypt(&ctx,id,id);
    secure_clear(&ctx,sizeof(ctx));
    if(!private_file(fd) || flock(fd,LOCK_EX)<0) goto done;
    struct stat st;
    if(fstat(fd,&st)<0 || st.st_size<0 || st.st_size%28 || st.st_size>=28*65536) goto done;
    for(unsigned attempt=0;attempt<16;++attempt) {
        if(secure_random(nonce,12)<0 || lseek(fd,0,SEEK_SET)<0) goto done;
        int duplicate=0;
        for(off_t offset=0;offset<st.st_size;offset+=28) {
            if(full_io(fd,record,28,0)<0) goto done;
            if(!memcmp(record,id,16) && !memcmp(record+16,nonce,12)) duplicate=1;
        }
        if(duplicate) continue;
        memcpy(record,id,16); memcpy(record+16,nonce,12);
        if(full_io(fd,record,28,1)<0 || fsync(fd)<0) goto done;
        result=0; break;
    }
done:
    secure_clear(id,16); secure_clear(record,28);
    close(fd); return result;
}
