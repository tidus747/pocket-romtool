#!/bin/bash
# CI only. Run inside a fresh, disposable Debian 13 container with a read-only checkout.
set -eu
if ! test -f /.dockerenv || ! test -d /src/dist; then
    echo 'Use the Docker command in packaging/README.md' >&2
    exit 1
fi
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y --no-install-recommends /src/dist/*.deb
cd /tmp
pocket-romtool --help
romtool --help
dpkg --verify pocket-romtool
apt-get install -y --no-install-recommends desktop-file-utils rsync openssh-server xvfb xauth fonts-dejavu-core
desktop-file-validate /usr/share/applications/pocket-romtool.desktop
dpkg-query -W python3-paramiko python3-pyside6.qtwidgets python3-pil
useradd -m -p '*' tester
mkdir -p /run/sshd
runuser -u tester -- env PYTHONPATH=/usr/share/pocket-romtool QT_QPA_PLATFORM=xcb \
    xvfb-run -a python3 -m unittest discover -s /src/tests -v
runuser -u tester -- bash /src/packaging/test-sftp.sh
apt-get remove -y pocket-romtool
test ! -e /usr/bin/pocket-romtool
test ! -L /usr/bin/romtool
test ! -e /usr/share/applications/pocket-romtool.desktop
test ! -e /usr/share/pocket-romtool/pocket/gui.py
test -f /home/tester/card/psx/Example.state3
