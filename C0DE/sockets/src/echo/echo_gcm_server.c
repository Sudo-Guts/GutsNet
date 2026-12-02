/* Independent academic encrypted Echo server: one exchange per connection. */
#include "echo_frame.h"
#include "secure_random.h"
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>
int main(int argc,char **argv)
{
    if(argc>2) { fprintf(stderr,"Uso: %s [puerto=7443]\n",argv[0]); return 1; }
    uint8_t keys[32]={0};
    if(load_echo_keys(keys)<0) { fprintf(stderr,"Claves externas invalidas\n"); return 1; }
    int server=echo_listen(argc==2?argv[1]:"7443");
    if(server<0) { secure_clear(keys,32); perror("listen"); return 1; }
    puts("Echo GCM listo"); fflush(stdout);
    for(;;) {
        int fd=accept(server,NULL,NULL);
        if(fd<0) { if(errno==EINTR) continue; break; }
        uint8_t *plain=NULL; size_t n=0;
        if(echo_timeout(fd)==0 && echo_receive(fd,keys,0,&plain,&n)==1) {
            if(echo_send(fd,keys+16,1,plain,n)<0) fprintf(stderr,"Respuesta GCM fallida\n");
        }
        if(plain) { secure_clear(plain,n); free(plain); }
        close(fd);
    }
    close(server); secure_clear(keys,32); return 1;
}
