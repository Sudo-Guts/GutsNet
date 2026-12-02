/* Independent academic encrypted Echo client. Binary message from stdin. */
#include "echo_frame.h"
#include "secure_random.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
int main(int argc,char **argv)
{
    if(argc<2 || argc>3) {
        fprintf(stderr,"Uso: %s host [puerto=7443] < mensaje\n",argv[0]); return 1;
    }
    uint8_t keys[32]={0}, *input=malloc(ECHO_GCM_MAX+1),*reply=NULL;
    size_t n=0,rn=0; int fd=-1,rc=1;
    if(!input || load_echo_keys(keys)<0) goto done;
    n=fread(input,1,ECHO_GCM_MAX+1,stdin);
    if(ferror(stdin) || n>ECHO_GCM_MAX) goto done;
    fd=echo_connect(argv[1],argc==3?argv[2]:"7443");
    if(fd<0 || echo_send(fd,keys,0,input,n)<0 ||
        echo_receive(fd,keys+16,1,&reply,&rn)!=1 || rn!=n || memcmp(input,reply,n)) goto done;
    if(fwrite(reply,1,rn,stdout)!=rn || fflush(stdout)) goto done;
    rc=0;
done:
    if(rc) fprintf(stderr,"Echo GCM: configuracion, transporte o autenticacion fallida\n");
    if(fd>=0) close(fd);
    if(input) { secure_clear(input,ECHO_GCM_MAX+1); free(input); }
    if(reply) { secure_clear(reply,rn); free(reply); }
    secure_clear(keys,sizeof(keys)); return rc;
}
