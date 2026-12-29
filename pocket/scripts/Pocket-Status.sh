#!/bin/sh
# No privilege escalation or changes to the firmware.
uname -srmo || uname -a
df -h "$(dirname "$0")"
for tool in retroarch emulationstation ssh rsync nmcli connmanctl; do
    command -v "$tool" || printf '%s: -\n' "$tool"
done
sleep 8
