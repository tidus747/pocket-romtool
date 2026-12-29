#!/bin/sh
# The PC alias must be configured and verified on the handheld before use.
# Install directly inside ports/, tools/, scripts/ or toolings/.
fail() {
    printf '%s\n' "$1" >&2
    sleep 5
    exit 1
}
for tool in ssh rsync; do
    command -v "$tool" >/dev/null 2>&1 || fail "Missing / Falta: $tool"
done
here=$(CDPATH='' cd -P "$(dirname "$0")" && pwd) || fail 'Invalid script location'
case "$here" in
    */ports|*/tools|*/scripts|*/toolings) root=${here%/*} ;;
    *) fail 'Check the installation folder / Revisa la carpeta' ;;
esac
[ -n "$root" ] && [ "$root" != / ] || fail 'Invalid root'
stamp=$(date -u +%Y%m%dT%H%M%SZ) || fail 'Clock error'
# No deletes, no links and no replacement of prior uploads. Remote parent must exist.
rsync -rtm --ignore-existing --no-links \
    -e 'ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10' \
    --exclude='.*' --exclude='/bios/' --exclude='/media/' --exclude='/themes/' \
    --include='*/' --include='*.[sS][rR][mM]' --include='*.[sS][aA][vV]' \
    --include='*.state' --include='*.state[0-9]*' --include='*.state.auto' \
    --include='*.state.auto.png' --include='*.state.png' --include='*.rtc' \
    --include='*.mcr' --include='*.mcd' --include='*.dsv' --include='*.eep' \
    --include='*.sra' --include='*.fla' --include='*.psrm' --exclude='*' \
    "$root/" "pocket-pc:PocketSaves/$stamp-$$/" || fail 'Transfer failed / Falló el envío'
printf '%s\n' 'Transfer complete / Envío completado'
sleep 4
