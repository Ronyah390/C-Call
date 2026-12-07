#!/bin/bash
# Run as root on the Bangladesh (BDIX) VPS. Lets the GPU server send its SIP/RTP out
# through this VPS's IP. Only traffic from the tunnel (10.77.0.0/24) is NATed;
# nothing else on the VPS changes.
#
# Usage:  GPU_WG_PUBKEY=<key printed by setup_gpu.sh> bash setup_vps_route.sh
set -e
apt-get install -y -qq wireguard-tools >/dev/null
umask 077
mkdir -p /etc/wireguard
[ -f /etc/wireguard/ccall.key ] || wg genkey > /etc/wireguard/ccall.key
EXT_IF="$(ip route show default | awk '{print $5; exit}')"
cat > /etc/wireguard/wg-ccall.conf <<EOF
# C-Call: lets the GPU server send its SIP/RTP out through this Bangladesh IP
[Interface]
Address = 10.77.0.1/24
ListenPort = 51820
PostUp = wg set %i private-key /etc/wireguard/ccall.key; sysctl -w net.ipv4.ip_forward=1; iptables -t nat -A POSTROUTING -s 10.77.0.0/24 -o $EXT_IF -j MASQUERADE
PostDown = iptables -t nat -D POSTROUTING -s 10.77.0.0/24 -o $EXT_IF -j MASQUERADE

[Peer]
PublicKey = ${GPU_WG_PUBKEY:?set GPU_WG_PUBKEY}
AllowedIPs = 10.77.0.2/32
EOF
systemctl enable --now wg-quick@wg-ccall
systemctl restart wg-quick@wg-ccall
echo "VPS WireGuard public key (give it to setup_gpu.sh as VPS_WG_PUBKEY): $(wg pubkey < /etc/wireguard/ccall.key)"
