# Notices the packager adds to `LICENSES\`

`tools/package_release.py` copies every `.txt` here into the release's `LICENSES\` folder; a text here
replaces a licence input of the same name from the input lock. Each file's first lines say where its text
was taken from. `ffmpeg-bundle.txt` lists which DLLs ship and which notice belongs to which.

The DLL list itself is `RUNTIME_DLLS` in `tools/build_release_runtime.py`.
