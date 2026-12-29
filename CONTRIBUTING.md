# Help test another handheld

Start with a read-only report. Open a [device report](https://github.com/tidus747/pocket-romtool/issues/new?template=device.md) with model, firmware/build, frontend, actual mounted paths and a minimal anonymised XML sample. Remove hostnames, addresses, tokens, serial numbers, usernames and private file names. Do not upload ROMs, BIOS files, saves or copyrighted assets.

## Make a small change

1. Fork the repository, create a topic branch and run `uv run pocket-romtool --demo`.
2. Reproduce the issue with temporary directories and dummy text files. Cover at least one failure path. For a new transport, implement the rooted operations of `pocket.storage.Store` and preserve no-clobber publication, verification and rollback. For new metadata sources, isolate networking in `providers.py` and mock responses. For new firmware layouts, document discovery evidence and keep path selection explicit.
3. Run `uv run python -m unittest discover -s tests -v` and `uv run romtool --help`. Tests use offscreen Qt and never require a device. Preview the site with `python3 -m http.server 8000 --bind 127.0.0.1 --directory docs`.
4. Submit a pull request describing which operations you tested and which remain unverified. Keep writes explicit, preserve unknown XML and avoid adding unverified device claims. Spanish and English contributions are welcome under the project GPLv3 license.
