/* Organizer-only launcher. Replace stdin/stdout with the node's private
 * AF_UNIX stream before exec. No protocol parsing, no hidden data. */
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>

int main(int argc,char **argv) {
    if(argc<2){fputs("Missing agent executable\n",stderr);return 125;}
    int fd=socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0);
    if(fd<0){perror("socket");return 125;}
    struct sockaddr_un addr;
    memset(&addr,0,sizeof(addr));addr.sun_family=AF_UNIX;
    const char *path="/run/cdo/agent.sock";
    memcpy(addr.sun_path,path,strlen(path)+1);
    if(connect(fd,(struct sockaddr *)&addr,sizeof(addr))<0){
        perror("connect evaluator");close(fd);return 125;
    }
    if(dup2(fd,STDIN_FILENO)<0||dup2(fd,STDOUT_FILENO)<0){
        perror("dup2");close(fd);return 125;
    }
    if(fd>STDERR_FILENO)close(fd);
    execv(argv[1],argv+1);
    perror("exec agent");
    return 125;
}
