#!/usr/bin/env bash
# Create a virtual CAN interface (vcan0) on Linux.
set -euo pipefail
IFACE="${1:-vcan0}"
sudo modprobe vcan
if ! ip link show "$IFACE" >/dev/null 2>&1; then
  sudo ip link add dev "$IFACE" type vcan
fi
sudo ip link set up "$IFACE"
echo "$IFACE is up. Watch traffic with: candump -td $IFACE"
