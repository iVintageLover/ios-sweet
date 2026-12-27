#!/bin/sh
#
# macOS host side of the phone's USB CDC-ECM live console (sweetusb=2,
# patches 0075-0077): the phone has 192.168.7.2 and streams its console ring
# as UDP to 192.168.7.1:5140 every 100 ms, starting with the last 64 KiB.
#
#   tools/a52q-usbnet.sh [LOGFILE]
#
# Needs sudo once, to give the phone's interface 192.168.7.1/24.
set -eu

mac=02:00:5e:77:ee:01
echo "waiting for the phone's USB Ethernet ($mac)..." >&2
iface=
until [ -n "$iface" ]; do
	for i in $(ifconfig -l); do
		case "$i" in
		lo0|gif0|stf0|awdl0|llw0|utun*|bridge*|ap*) continue ;;
		esac
		if ifconfig "$i" 2>/dev/null | grep -qi "ether $mac"; then
			iface=$i
			break
		fi
	done
	[ -n "$iface" ] || sleep 1
done

echo "found $iface; setting 192.168.7.1/24 (sudo)..." >&2
sudo ifconfig "$iface" inet 192.168.7.1/24 up
echo "$iface up: 192.168.7.1 <-> phone 192.168.7.2; live log on udp/5140" >&2

if [ $# -ge 1 ]; then
	nc -u -k -l 5140 | tee -a "$1"
else
	nc -u -k -l 5140
fi
