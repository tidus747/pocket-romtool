#!/bin/sh
# Read-only status, with an optional TTY-based NetworkManager picker.
if command -v ip >/dev/null 2>&1; then
    ip -brief address || ip address
fi
if command -v nmcli >/dev/null 2>&1; then
    nmcli device status
    if [ -t 0 ] && [ -t 1 ] && command -v nmtui >/dev/null 2>&1; then
        exec nmtui connect
    fi
elif command -v connmanctl >/dev/null 2>&1; then
    connmanctl services
else
    printf '%s\n' 'Use the firmware Wi-Fi menu / Usa el menú Wi-Fi del sistema'
fi
sleep 6
