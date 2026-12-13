# inbox/ — default watched folder for watch_folder.py

EMPTY ON PURPOSE. The founder has named NO watched folder yet.

`watch_folder.py` defaults to this dir, so until he picks a real
folder every run judges zero files — the correct idle state.

To point it at a real folder later (no code change):
- `python3 watch_folder.py --folder /path/to/folder --live`, or
- `LLAMAXIA_WATCH_FOLDER=/path/to/folder python3 watch_folder.py --live`

Pay enabled on devnet only (founder go, Dec 6, 2026); mainnet off. This inbox judges + logs only — never posts/pays.
