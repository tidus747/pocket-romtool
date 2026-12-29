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
# Restrict state suffixes to decimal slots. In particular, do not send
# .state3.zip, .state2.bak or anything else sharing the same prefix.
set -- --exclude='.*' --exclude='/bios/' --exclude='/media/' --exclude='/themes/' \
    --exclude='/ports/' --exclude='/tools/' --exclude='/toolings/' --exclude='/scripts/' \
    --include='*/'
for ext in srm sav rtc mcr mcd dsv eep sra fla psrm; do
    upper=$(printf '%s' "$ext" | tr '[:lower:]' '[:upper:]') || fail 'tr missing'
    set -- "$@" "--include=*.$ext" "--include=*.$upper"
done
digits=''
for length in 0 1 2 3 4 5 6 7 8 9 10 auto; do
    case "$length" in
        0) suffix='' ;;
        auto) suffix='.auto' ;;
        *) digits="${digits}[0-9]"; suffix=$digits ;;
    esac
    set -- "$@" "--include=*.state$suffix" "--include=*.state$suffix.png"
done
# No deletes, no links and no replacement of prior uploads. Remote parent must exist.
rsync -rtm --ignore-existing --no-links \
    -e 'ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10' \
    "$@" --exclude='*' \
    "$root/" "pocket-pc:PocketSaves/$stamp-$$/" || fail 'Transfer failed / Falló el envío'
printf '%s\n' 'Transfer complete / Envío completado'
sleep 4
