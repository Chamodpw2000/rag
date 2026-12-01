"""Zip a folder for Lambda with Unix file permissions (Windows zip tools can't set them).

    python make_zip.py <folder> <out.zip> [executable ...]

Files named in `executable` (e.g. run.sh) get mode 755 so Lambda can run them; everything else 644.
Paths inside the zip use forward slashes.
"""
import os
import sys
import zipfile


def main() -> None:
    src, out, executables = sys.argv[1], sys.argv[2], set(sys.argv[3:])
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _dirs, files in os.walk(src):
            for name in sorted(files):
                full = os.path.join(root, name)
                arcname = os.path.relpath(full, src).replace(os.sep, "/")
                info = zipfile.ZipInfo.from_file(full, arcname)
                info.create_system = 3                       # Unix, so the mode below is honoured
                info.external_attr = (0o755 if arcname in executables else 0o644) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(full, "rb") as fh:
                    zf.writestr(info, fh.read())


if __name__ == "__main__":
    main()
