#define _POSIX_C_SOURCE 200809L
#include "echo_frame.h"
#include "secure_random.h"
#include <errno.h>
#include <netdb.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
/* Diagnostics never enter the wire protocol or the client's binary stdout. */
static int trace_enabled(void)
{
    const char *setting = getenv("GUTSNET_TRACE");
    return setting != NULL && strcmp(setting, "1") == 0;
}
void echo_trace_step(const char *component, const char *message)
{
    if (!trace_enabled()) return;
    int saved_errno = errno;
    fprintf(stderr, "[%s] %s\n", component, message);
    errno = saved_errno;
}
static void trace_bytes(const char *component, const char *label,
                        const uint8_t *data, size_t len)
{
    if (!trace_enabled()) return;
    int saved_errno = errno;
    size_t shown = len < 32 ? len : 32;
    fprintf(stderr, "[%s] %s (%zu bytes): ", component, label, len);
    for (size_t i = 0; i < shown; ++i) fprintf(stderr, "%02x", data[i]);
    if (shown < len) fputs("... [muestra de 32 bytes]", stderr);
    if (!len) fputs("[vacio]", stderr);
    fputc('\n', stderr);
    errno = saved_errno;
}
/* Clean EOF is distinguishable from a truncated field. */
static int transfer(int fd,uint8_t *p,size_t n,int sending)
{
    size_t offset=0;
    while(offset<n) {
        ssize_t k=sending?send(fd,p+offset,n-offset,MSG_NOSIGNAL):recv(fd,p+offset,n-offset,0);
        if(k<0 && errno==EINTR) continue;
        if(k<0) return -1;
        if(!k) return offset || sending?-1:0;
        offset+=(size_t)k;
    }
    return 1;
}
int echo_send(int fd,const uint8_t key[16],unsigned direction,const uint8_t *p,size_t n)
{
    if(n>ECHO_GCM_MAX || direction>1 || (n && !p)) return -1;
    uint8_t h[24]={'G','N','E','1',1,(uint8_t)direction,0,0},tag[16];
    for(unsigned i=0;i<4;++i) h[11-i]=(uint8_t)(n>>(8*i));
    const char *scope = direction == 0 ? "TX cliente->servidor" : "TX servidor->cliente";
    /* Reserve durably before encryption, including after process restarts. */
    if (reserve_nonce(key, h+12) < 0) {
        echo_trace_step(scope, "ERROR: no se pudo reservar un nonce nuevo.");
        return -1;
    }
    echo_trace_step(scope, "1. Nonce de getrandom reservado y sincronizado en el historial.");
    trace_bytes(scope, "Nonce", h+12, 12);
    trace_bytes(scope, "Encabezado autenticado como AAD", h, sizeof(h));
    uint8_t *c=malloc(n?n:1);
    if(!c) return -1;
    echo_trace_step(scope, "2. AES-128: expansion de clave; CTR cifra el mensaje.");
    echo_trace_step(scope, "   GCM: GHASH autentica AAD, ciphertext y longitudes; genera tag.");
    int ok = gcm_encrypt(key,h+12,12,h,sizeof(h),p,n,c,tag) == 0;
    if (ok) {
        trace_bytes(scope, "Ciphertext", c, n);
        trace_bytes(scope, "Tag generado", tag, 16);
        ok = transfer(fd,h,sizeof(h),1)==1 && transfer(fd,c,n,1)==1 && transfer(fd,tag,16,1)==1;
        echo_trace_step(scope, ok ? "3. Encabezado, ciphertext y tag enviados por TCP."
                                 : "ERROR: envio TCP incompleto.");
    } else {
        echo_trace_step(scope, "ERROR: cifrado rechazado.");
    }
    secure_clear(c,n); free(c); secure_clear(tag,16);
    return ok?0:-1;
}
int echo_receive(int fd,const uint8_t key[16],unsigned direction,uint8_t **p,size_t *n)
{
    *p=NULL; *n=0;
    uint8_t h[24],tag[16];
    int rc=transfer(fd,h,sizeof(h),0);
    if(rc!=1) return rc;
    const char *scope = direction == 0 ? "RX cliente->servidor" : "RX servidor->cliente";
    if(direction>1 || memcmp(h,"GNE1",4) || h[4]!=1 || h[5]!=direction || h[6] || h[7]) {
        echo_trace_step(scope, "ERROR: estructura del encabezado invalida; mensaje rechazado.");
        return -1;
    }
    size_t len=0;
    for(unsigned i=8;i<12;++i) len=(len<<8)|h[i];
    if(len>ECHO_GCM_MAX) {
        echo_trace_step(scope, "ERROR: longitud fuera del limite; mensaje rechazado.");
        return -1;
    }
    uint8_t *buf=malloc(len?len:1);
    if(!buf) return -1;
    int ok=transfer(fd,buf,len,0)==1 && transfer(fd,tag,16,0)==1;
    if (ok) {
        echo_trace_step(scope, "1. Frame completo y estructura valida; autenticidad aun NO verificada.");
        trace_bytes(scope, "Encabezado recibido / AAD", h, sizeof(h));
        trace_bytes(scope, "Nonce recibido", h+12, 12);
        trace_bytes(scope, "Ciphertext recibido", buf, len);
        trace_bytes(scope, "Tag recibido", tag, 16);
        echo_trace_step(scope, "2. GHASH recalcula la autenticacion; compara los 16 bytes del tag sin salida anticipada.");
        /* gcm_decrypt authenticates first and only then executes AES-CTR.
         * A failure must never be logged as a successful decryption. */
        ok = gcm_decrypt(key,h+12,12,h,sizeof(h),buf,len,tag,buf)==0;
        echo_trace_step(scope, ok ? "3. Tag VALIDO. AES-CTR descifro; texto autenticado disponible."
                                 : "ERROR: tag INVALIDO. No se descifra ni entrega texto plano.");
    } else {
        echo_trace_step(scope, "ERROR: frame truncado o error TCP; no se entrega texto plano.");
    }
    secure_clear(tag,16);
    if(!ok) { secure_clear(buf,len); free(buf); return -1; }
    *p=buf; *n=len; return 1;
}
int echo_timeout(int fd)
{
    struct timeval t={.tv_sec=5};
    return setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&t,sizeof(t)) ||
        setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&t,sizeof(t))?-1:0;
}
static int endpoint(const char *host,const char *port,int listening)
{
    char *end; errno=0; unsigned long v=strtoul(port,&end,10);
    if(errno || !*port || *end || !v || v>65535) return -1;
    struct addrinfo hints={0},*all=NULL;
    hints.ai_family=listening?AF_INET:AF_UNSPEC; hints.ai_socktype=SOCK_STREAM;
    hints.ai_flags=listening?AI_PASSIVE:0;
    if(getaddrinfo(host,port,&hints,&all)) return -1;
    int fd=-1;
    for(struct addrinfo *a=all;a;a=a->ai_next) {
        fd=socket(a->ai_family,a->ai_socktype,a->ai_protocol);
        if(fd<0) continue;
        int reuse=1;
        if(listening) setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,&reuse,sizeof(reuse));
        if(echo_timeout(fd)==0 && (listening?
            (bind(fd,a->ai_addr,a->ai_addrlen)==0 && listen(fd,16)==0):
            connect(fd,a->ai_addr,a->ai_addrlen)==0)) break;
        close(fd); fd=-1;
    }
    freeaddrinfo(all); return fd;
}
int echo_connect(const char *host,const char *port) { return endpoint(host,port,0); }
int echo_listen(const char *port) { return endpoint(NULL,port,1); }
