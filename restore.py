"""Reconstruct the exact signed Core from public v0.8.0 and the release delta."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
from struct import unpack
import json


def verify(ok):
    if not ok:
        raise ValueError("Invalid release data")


with ZipFile("update-081.zip") as delta, open("old.apk", "rb") as src, ZipFile(src) as old:
    meta = json.loads(delta.read("manifest.json"))
    verify(meta["schema"] == 1 and meta["base"]["core"]["bytes"] == Path("old.apk").stat().st_size)
    with delta.open("literal.bin") as data, open("Lilith-Core-0.8.1.apk", "xb") as out:
        for pos, key, method, size, digest in meta["refs"]:
            entry = old.getinfo("assets/bundle/data/" + key + ".blk")
            verify(entry.compress_type == method and entry.compress_size == size)
            src.seek(entry.header_offset + 26)
            name, extra = unpack("<HH", src.read(4))
            src.seek(name + extra, 1)
            raw = src.read(size)
            verify(sha256(raw).hexdigest() == digest and out.tell() <= pos < meta["bytes"])
            out.write(data.read(pos - out.tell()))
            verify(out.tell() == pos)
            out.write(raw)
        out.write(data.read())
        verify(out.tell() == meta["bytes"])
