# A stand-in for an Alpine guest of the cloud: sshd, doas, OpenRC, and room for its own Docker.
FROM alpine:3.22
ARG MIRROR=https://dl-cdn.alpinelinux.org/alpine
RUN sed -i "s|https://dl-cdn.alpinelinux.org/alpine|$MIRROR|" /etc/apk/repositories
RUN apk add --no-cache openrc openssh python3 doas iptables ca-certificates curl \
 && echo 'permit nopass alpine' >/etc/doas.d/alpine.conf \
 && adduser -D alpine && echo 'alpine:*' | chpasswd -e \
 && printf 'rc_sys=""\nrc_provide="net"\n' >>/etc/rc.conf \
 && rc-update add sshd default && rm -f /etc/inittab \
 && printf '::sysinit:/sbin/openrc sysinit\n::sysinit:/sbin/openrc boot\n::wait:/sbin/openrc default\n' >/etc/inittab
# Packages that the tests install, downloaded once: `apk add` inside the guest takes them from here.
RUN mkdir -p /etc/apk/cache && apk add -q docker docker-cli-compose && apk del -q docker docker-cli-compose
RUN sed -i 's|^\(http.*/community\)|#\1|' /etc/apk/repositories
COPY boot /boot.sh
CMD ["sh", "/boot.sh"]
