#ifndef GUTSNET_ECHO_FRAME_H
#define GUTSNET_ECHO_FRAME_H
#include "gcm.h"
#define ECHO_GCM_MAX (1024u*1024u)
#define ECHO_GCM_HEADER 24
/* One request and one response per connection. direction: 0=request, 1=reply.
 * receive: 1=authenticated frame, 0=clean EOF, -1=invalid/truncated/error. */
int echo_send(int fd,const uint8_t key[16],unsigned direction,const uint8_t *p,size_t n);
int echo_receive(int fd,const uint8_t key[16],unsigned direction,uint8_t **p,size_t *n);
int echo_connect(const char *host,const char *port);
int echo_listen(const char *port);
int echo_timeout(int fd);
#endif
