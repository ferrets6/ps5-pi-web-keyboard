// Minimal PS5 payload: stream /dev/klog to whoever connects on TCP 3232.
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

int main(void) {
  int srv = socket(AF_INET, SOCK_STREAM, 0);
  int one = 1;
  setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  struct sockaddr_in a = {0};
  a.sin_family = AF_INET;
  a.sin_port = htons(3232);
  a.sin_addr.s_addr = htonl(INADDR_ANY);
  if (bind(srv, (struct sockaddr *)&a, sizeof a) || listen(srv, 1)) {
    perror("klogsrv bind/listen");
    return 1;
  }
  printf("klogsrv: listening on 3232\n");
  char buf[4096];
  for (;;) {
    int c = accept(srv, NULL, NULL);
    if (c < 0) continue;
    int k = open("/dev/klog", O_RDONLY);  // single reader: fails if someone else holds it
    if (k < 0) {
      int n = snprintf(buf, sizeof buf, "open /dev/klog: %s\n", strerror(errno));
      send(c, buf, n, MSG_NOSIGNAL);
      close(c);
      continue;
    }
    ssize_t n;
    while ((n = read(k, buf, sizeof buf)) > 0)
      if (send(c, buf, n, MSG_NOSIGNAL) != n) break;  // client gone
    close(k);
    close(c);
  }
}
