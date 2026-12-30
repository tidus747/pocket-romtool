# Pocket ROMtool 0.2.8

[Español](README.md) · [Website](https://tidus747.github.io/pocket-romtool/en.html) · [Contributing](CONTRIBUTING.md) · [License](LICENSE)

Compare a Linux PC library with an EmulationStation handheld over SSH/SFTP or mounted storage. This release targets the R36 Plus. Automated tests use temporary libraries and local OpenSSH. Physical hardware and individual firmware builds still need verification.

![Desktop library](docs/assets/library-en.png)

## Start on Linux

### Debian 13

[Download .deb](https://github.com/tidus747/pocket-romtool/releases/download/v0.2.8/pocket-romtool_0.2.8-1_all.deb) · [SHA256SUMS](https://github.com/tidus747/pocket-romtool/releases/download/v0.2.8/SHA256SUMS) · [Release notes](https://github.com/tidus747/pocket-romtool/releases/tag/v0.2.8)

Save both files to the same folder on your PC. From that folder run the check first. Continue only if it reports OK for the .deb.

```bash
sha256sum --ignore-missing --check SHA256SUMS
sudo apt install ./pocket-romtool_0.2.8-1_all.deb
pocket-romtool --lang en --demo
```

Upgrading from 0.2.7? Close the app and install over the previous package. User files are kept. To roll back, download the [previous release](https://github.com/tidus747/pocket-romtool/releases/tag/v0.2.7) and run `sudo apt install --allow-downgrades ./pocket-romtool_0.2.7-1_all.deb`.

APT installs the system dependencies. Open **Pocket ROMtool** from the Games menu or run `pocket-romtool` as a regular user. The desktop entry includes a demo action. For optional audio preview install `ffmpeg`. Remove with `sudo apt remove pocket-romtool`. User settings and backups stay in your home directory.

### Other Linux desktops

Download the [Python wheel](https://github.com/tidus747/pocket-romtool/releases/download/v0.2.8/pocket_romtool-0.2.8-py3-none-any.whl) and use [uv](https://docs.astral.sh/uv/) with Python 3.11+ and a supported Qt environment. The first run downloads dependencies from PyPI. No root privileges are needed.

```bash
uvx --from ./pocket_romtool-0.2.8-py3-none-any.whl pocket-romtool --lang en --demo
```

[Build packages](packaging/README.md)

### From source

You need Python 3.11+, Git, a desktop session and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/tidus747/pocket-romtool.git
cd pocket-romtool
uv run pocket-romtool --lang en --demo
```

The demo uses temporary folders with 14 fictional titles, example saves and one deliberate conflict. Select *Black Orbit* and review a PC-to-device copy. Use *Alpine Shift* to try a slot backup. Close the app to discard demo data. Exported files remain where you saved them.

Remove `--demo` for real libraries. Click **ES / EN** to switch languages. Outside demo mode your choice is stored under `$XDG_CONFIG_HOME/pocket-romtool/language` (normally in `~/.config`). CLI flags and structured fields stay the same across languages.

## Identify multiple handhelds

1. Connect the handheld and select its ROM roots. Initial identification is read-only. Unregistered roots keep their previous path and transport history.
2. Choose **Identify handheld → Register handheld**. Name it and review the exact destinations before confirming. Each ROM root gets a hidden `.pocket-romtool-id.json` with a version, one shared device UUID and a separate card UUID. The name stays on your PC. No boot files are changed.
3. Use **＋ New connection** for a different transport and set the appropriate paths. The markers are recognized over SSH and mounted storage even when the cards change order. To add a blank card, connect it alongside a registered one and confirm the pairing.
4. Disconnect before switching handhelds. Create a separate profile for each. The sidebar name opens **Handhelds**. Rename a device or choose **View offline** to browse the saved library for each registered device. One connection is active at a time.

The IDs follow the cards, including cloned cards or cards moved to another shell. SSH host key verification remains independent. Malformed markers, mixed handhelds and duplicate card IDs are rejected. After an interrupted registration reconnect the original pair and review the pending link.

Profiles and aliases live in `~/.config/pocket-romtool/profiles.json`. New backups and the SQLite index use card identity. Older backups stay in their previous location. Use the original transport and path with `--legacy-history` for `save-history`, `backups`, `save-restore` or `restore`. Verify the original source before restoring data, especially after reusing a mount point.

```bash
romtool identify /media/user/ROMS --root2 /media/user/ROMS2
romtool identify /roms --root2 /roms2 --host handheld --user username
romtool save-history /media/user/ROMS --legacy-history
```

Only `identify --apply` creates markers from the CLI. To undo, disconnect and move each marker to a separate safe location on your PC. Use a fresh profile. Returning the files to their original roots recovers the association. Keep the database and backups.

## Compatibility report

**Handhelds → Compatibility** checks asset folders, menus and settings, plus Wi-Fi utilities over SSH. Mark only what you tested on hardware. Model and firmware are optional. Save the JSON locally and review your own entries before sharing. Automatic checks omit usernames, addresses, IDs, paths and games.

## Local index and offline browsing

The first scan indexes each system on the PC and cards. When you reopen the desktop or disconnect the handheld, you can search, filter and export the last saved collection. The read-only banner shows the oldest scan in the selection. SHA-256 results are not carried forward as verified across sessions.

- **Connect R36** reopens the cards. **Open PC** reads only the local folder. Editing and copying require live libraries.
- **Refresh** checks nested names, types, sizes and timestamps within selected systems. With SSH and Python the handheld computes per-system summaries. SFTP uses directory listings. Only changed systems are reindexed. Excluded systems remain available offline.
- **Verify** rebuilds the selection and runs SHA-256 comparisons on matching files. Use this after external changes that retain sizes and timestamps, or on cards with coarse timestamp resolution. Before preparing transfers that use cached data the app rescans the relevant systems.
- The desktop stores metadata, paths and up to 128 recent previews of up to 1 MiB each in `$XDG_STATE_HOME/pocket-romtool/library.sqlite3`, normally `~/.local/state/pocket-romtool/library.sqlite3`. ROMs, saves and SSH credentials stay out of this database. The demo and CLI commands operate independently.

To rebuild from scratch, close the app and rename only `library.sqlite3` and any associated SQLite sidecar files. Keep them to allow rollback. Open the library and reconnect the cards. Backups are stored separately.

## Saving game details

Progress covers XML reading, image preparation, local backup, staging, verification and replacement. Accented characters, emoji, `&` and `<` are supported. Invalid XML characters are reported with the field and position. After a network interruption, refresh and check the result before retrying. Close EmulationStation before editing. The limit for each `gamelist.xml` is 24 MiB.

## Choose systems

Under **Connect R36 → Systems**, type `psx` or comma-separated folder names such as `psx, gba`. Match the folder names exactly, including case. With the roots configured, click **Choose…** to list top-level folders on the PC and cards. Check the folders you want and click **Use selection**. Leave the field empty to include all systems.

The profile remembers the selection. It limits scanning on the PC and both cards, including refresh, verification, comparison, export and the scan after a copy. Select a target card and review the copy plan for the selected games. Excluded systems stay out of the comparison.

Change the selection under **Systems** in the sidebar. Individual system buttons below filter the loaded games. Use **Systems → All** to restore the full collection. During a scan, click **Choose systems…** to stop at the next cancellation checkpoint, discard partial results and open the picker.

In **Saves and slots**, uncheck **Selected folders only** to include shared paths such as `saves/`. **Other folder** always scans the chosen directory in full. Backup history is preserved.

Run `pocket-romtool --system psx` to start the desktop with a temporary selection. Repeat `--system` to include additional folders.

## SSH performance

The status bar shows scan time and method. Hover over it for a breakdown by card. With **SSH + Python**, the handheld scans directories and sends the index and metadata in batches. It computes SHA-256 hashes locally during verification. CPU and microSD speed still matter.

The app runs a read-only program over SSH with Python 3.7 or later. It installs no files or services. Unsupported firmware falls back to **SFTP**. File transfers and writes still use SFTP. To compare times, close the app, run `POCKET_ROMTOOL_SFTP_ONLY=1 pocket-romtool` and reconnect the same cards. Start normally to restore automatic selection.

Edit details while the cover downloads. Up to 32 previews stay in memory until a library refresh. Saving updates the entry without rescanning the cards. If another application has changed `gamelist.xml`, refresh the library and review the entry before editing again.

## Two cards and progress

**Both cards** shows one row per relative path. The SD column and exported `device_card` field identify the source. Paths on both cards show **1+2** for review. Select **SD 1** or **SD 2** in the sidebar for a per-card comparison, transfers and handheld edits. Customization also works from the combined view. Switching cards uses the last scan. Refresh after external changes. Saves and histories are separate per source. Old profiles keep their original first root. The CLI targets one root per invocation.

The activity window shows the current path, system, ROM count and elapsed time. After five seconds without an update it shows the time since the last event. **Cancel scan** discards partial results after the current read. Use **Refresh** to retry.

## Connect and compare

1. **Open PC folder** expects one subfolder per system, such as gba, psx or snes, and optional per-system `gamelist.xml` files. Use matching relative paths on both sides.
2. **Connect R36** accepts mounted storage or SSH. Browse, connect or run **SSH diagnostics** directly. On first contact verify the displayed SHA-256 fingerprint independently before accepting. Cancelling leaves the host untrusted. The app reads `~/.ssh/known_hosts` without modifying it. Keys accepted in the app go to `$XDG_CONFIG_HOME/pocket-romtool/known_hosts` (normally under `~/.config`). Changed keys are blocked. The CLI requires a known key. Use your agent, a key file or a session password. Passwords are excluded from profiles. Pick the actual **ROMs · SD 1** folder and optionally **ROMs · SD 2**. Use `/roms` and `/roms2` only if they match your mounts. Roots must be distinct and non-nested. Keep the optional artwork path separate from bootloader partitions.
3. Close the emulator and frontend before writes. Start with a spare copy of one system. Check free space first. For SD access, power down before removing the card and eject it before reinsertion. Never mount the same partition on two hosts at once.
4. Search or filter by platform, status or missing metadata. **PC only** and **Device only** refer to relative paths. **Unverified** means the sizes match. **Verify** reads all matching files and compares SHA-256, which can be slow over Wi-Fi. **Identical** applies to game bytes. Metadata can differ. Conflicts and incomplete sets are blocked. Basic UTF-8 CUE, GDI and M3U sets are grouped with their tracks.
5. Pick the copy direction, select rows with Ctrl or Shift and review the plan. Copies add absent ROMs and fill empty fields. Transfers never delete ROMs or propagate saves, favorites or statistics. Each file is verified and published separately. Interrupted batches can leave completed files or temporary data. Scan and verify before retrying.

## Multi-disc games

A playlist references disc files in order. The library keeps one title per M3U. **3/4 discs** means that three of four entries are complete. **View discs** shows each path, source and size. Expand CUE or GDI entries to see their tracks. An asterisk marks matching loose discs on a source without that playlist. Use **Verify** for content comparisons.

- Use the **M3U playlists** or **Missing discs** data filter. Search by disc or track filename. Try **Nova Strike** in `pocket-romtool --lang en --demo`.
- UTF-8 M3U and M3U8 lists can include comments, subdirectories and folders such as `.hidden` and `.discs`. Paths must stay inside the same system and root. Absolute paths within that root are shown for review and block playlist transfers. Links and external references are never followed.
- A loose CHD or CUE can match a member of a playlist on the other side by relative path. The playlist itself may exist on just one side. Existing discs are reused after SHA-256 verification. Tracks and discs are copied before the playlist. Conflicts and incomplete sets block the transfer. No playlists are inferred from similar names.
- After upgrading, connect and **Refresh** the selected system to update its old index. The details remain available offline.

General exports include `disc_count`, `discs_present`, `disc_paths` and `missing_files`. For one row per playlist entry, use either command with your ROM root.

```bash
romtool discs ~/ROMs --system psx --output discs.csv
romtool discs ~/ROMs --system psx --format json --output discs.json
```

## Covers and metadata

**C** cover, **T** thumbnail, **S** summary, **R** rating. The preferred source selector controls the displayed and exported details. Choosing a cover generates a thumbnail. Enter ratings out of ten. They are stored from 0 to 1. Manual edits can replace existing fields. Blank values are ignored. Libretro uses the system and filename stem. IGDB uses the platform and normalized title and requires your own `IGDB_CLIENT_ID` and `IGDB_TOKEN`. Review the edition before saving. No ROM contents are sent to providers. Review their terms and attribution requirements.

## Saves and slots

The panel shows the source, path, elapsed time and running counts of folders, files and saves. These counts include the entire root even when filtering by game. Local backup history is read separately. After five seconds without updates, the panel shows the wait time. **Cancel scan** discards partial results at the next checkpoint. An ongoing network read may take time to return. Click **Refresh** to retry in place. Verified backups update the local history without rescanning the card.

![Save slots and recovery](docs/assets/saves-en.png)

Open **Game saves** on a selected title or **Saves and slots** for the entire collection. Choose PC or R36. Exact paths are preferred. Ambiguous names appear under **Show all**. **Other folder** opens a different root on the same side. Check `savefile_directory` and `savestate_directory` in the diagnostic output. [plumOS for R36 Plus](https://github.com/game-de-it/plumOS-R36Plus/blob/main/README_EN.md) documents RetroArch saves next to ROMs, but overrides and other emulators can use different locations.

* In-game memory and related files include `.srm`, `.sav`, `.rtc`, `.psrm`, `.mcr`, `.mcd`, `.sra`, `.eep`, `.fla` and `.dsv`. Keep related files together. Standalone emulator directories such as entire PPSSPP profiles are outside this heuristic.
* Save states include `.state` (slot 0), numbered states and `.state.auto`, with optional appended `.png` previews. Keep the same ROM, core and version. File extensions do not prove compatibility. No formats are converted.
* Close the game normally first. Select rows to back up, or back up every visible result. Each local version includes a manifest and hashes. The vault is under `$XDG_STATE_HOME/pocket-romtool/saves/` or `~/.local/state/pocket-romtool/saves/`. There is no automatic pruning. Keep an independent backup.
* Reopen the same source to see its versions. Select a timestamp and **Export backup** or **Restore version**. With no row selected, deleted saves can also be found. Restore checks hashes, snapshots existing progress and writes to the original relative path. Restore the recovery snapshot to undo. If the file was missing there is no previous version. Verify the card identity when reusing a mount path.

## Customization

**Images and themes** previews splash and loading images and theme resources. Preview the center crop before replacing an image. The active boot logo cannot be inferred from a filename. Only use documented user assets. A trusted local theme folder containing `theme.xml` can be installed under a new name. Installing and activating are separate actions.

1. With both ROM roots set, leave **Assets** and **ES settings** empty for automatic discovery. **SSH diagnostics** lists directories and links. **Show common paths** suggests `/roms/themes`, `/roms2/themes`, `/roms/bgmusic` or `/roms/music`. Firmware layouts vary. See [dArkOS](https://github.com/christianhaitian/dArkOS/blob/master/finishing_touches.sh) for an example. **ES path** identifies resources discovered via EmulationStation directories. Choose between ambiguous candidates and use **Save paths** to store each selection in the local profile at `~/.config/pocket-romtool/profiles.json`.
2. **Assets** accepts an extra root. **ES settings** accepts the actual folder containing `es_settings.cfg`, e.g. `/home/ark/.emulationstation` or `/storage/.config/emulationstation`. Mounted cards may require access to the system partition. An incorrect manual settings path disables activation.
3. **Configured theme** displays the saved value. Close EmulationStation to avoid concurrent writes. Select an installed theme with a recognizable `theme.xml`, click **Activate theme** and check both paths. Use unique names across cards as firmware determines which copy wins.
4. Activation requires a single `ThemeSet` string in UTF-8 XML. It backs up the file under `~/.local/state/pocket-romtool/backups/`, replaces just the value, then verifies it. **Undo change** restores the previous file if unchanged. Start EmulationStation again to load the setting. The app does not restart processes or inspect the live display. Try the two minimal example themes in `pocket-romtool --lang en --demo`.

**Menu music** uses the selected music folder. Select **Theme sounds** to work on a particular theme. Add MP3 or Ogg, preview via optional local ffplay, or replace a matching audio file, including existing WAV theme sounds. Enable music in the firmware if supported. The frontend controls playback and transitions. **Images and themes → Pack** uses the [Piensa 3D folder template](packs/piensa3d/README.md) with independent destinations for images and audio. Supply your own files.

## Pocket Tools

Inspect the full script and destination before installing. The app copies a new executable file, never launches it, installs no services and leaves global configuration alone. Check mount permissions if the executable flag cannot be set. A copied file may remain after a permission error.

* **Pocket-Status** shows the kernel, storage and available commands.
* **Pocket-Network** shows network status. With NetworkManager, nmtui and an interactive terminal it opens the connection picker. Otherwise use the built-in Wi-Fi settings.
* **Pocket-Send-Saves** sends matching saves under the ROM root to a new `PocketSaves/DATE-PID/` directory on the PC. You need rsync on both ends, an OpenSSH client on the handheld, SSH access to the PC, an existing `~/PocketSaves` on that PC and a verified SSH alias `pocket-pc` with noninteractive authentication and a least-privilege account. Check from the handheld with `ssh -o BatchMode=yes -o StrictHostKeyChecking=yes pocket-pc true`. This is a separate one-way export. For versioned backups use the desktop. No passwords are embedded.

Where supported, use **ports** as documented for plumOS. For a separate menu choose **toolings** and **Export menu**, supplying the absolute path as seen by the device. The result is a single classic EmulationStation system element for POSIX shell scripts. Only integrate it if your frontend supports user-defined systems. Close the frontend, preserve the original configuration and insert the element under `<systemList>` in a complete user copy of the active file. Never replace a complete configuration with the fragment. Verify existing systems after reloading. Restore your previous file and remove only the added scripts to undo.

## Terminal

```bash
uv run romtool list ~/ROMs --system gba
uv run romtool audit ~/ROMs
uv run romtool export ~/ROMs --device /media/user/EASYROMS --verify --output games.csv
uv run romtool duplicates ~/ROMs
uv run romtool probe --host handheld --user username
uv run romtool compare ~/ROMs --device /roms --host handheld --user username
uv run romtool sync ~/ROMs --device /media/user/EASYROMS --system gba
uv run romtool enrich ~/ROMs --provider igdb --path 'gba/Example.gba'
uv run romtool saves ~/ROMs
uv run romtool save-backup ~/ROMs --path 'gba/Example.state3' --apply
uv run romtool save-history ~/ROMs
uv run romtool save-restore ~/ROMs --id ID
```

Replace paths with verified locations. With `--device`, SSH applies to that endpoint. Without it SSH targets the primary root. Add `--password` for a secure prompt. Comparison exports include sync status and missing fields on both sides. Use `--format json` for literal values. Sync, enrich, restore and save writes require `--apply`. Sync defaults to absent files, optionally scoped by system or path. Use `--pull` to reverse direction. Enrich requires `--pick N`. Without `--path`, save-backup covers all matching saves.

**Backups and restore** covers XML and edited images or sounds, separately from saves. Media is stored under each system’s `media/pocket/`. XML formatting may change. Backups are under the state directory in `pocket-romtool/backups/`. Restore checks the current digest. Restoring a newly created game list removes only that XML. New ROMs, media, scripts, tracks and themes remain. Revert to your previous theme or remove only files you added. Remote replacements require OpenSSH posix-rename support.
