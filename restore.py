"""Restore signed Dopamine 0.8.5.5 from the public 0.8.5 APK, without a signing key."""
import argparse
import hashlib
import subprocess
import json
from pathlib import Path
import struct
from zipfile import ZipFile

BASE_HASH = "83553ca138d53262c107b7608d570006498b98a42bd2112e5db2a8d178e37db9"
MAX_SIZE = 256 << 20


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1 << 20), b""):
            result.update(chunk)
    return result.hexdigest()


def payload(src, entry):
    src.seek(entry.header_offset)
    head = src.read(30)
    need(len(head) == 30 and head[:4] == b"PK\x03\x04", "Bad ZIP local header")
    names, extra = struct.unpack_from("<HH", head, 26)
    return entry.header_offset + 30 + names + extra


def copy_bytes(src, dst, count):
    while count:
        block = src.read(min(count, 1 << 20))
        need(block, "Truncated ZIP data")
        dst.write(block)
        count -= len(block)


def restore_delta(base, patch, apk):
    with ZipFile(patch) as archive, ZipFile(base) as old, base.open("rb") as src:
        need(sorted(archive.namelist()) == ["literal.bin", "manifest.json"] and
             archive.getinfo("manifest.json").file_size < 1024**2, "Unexpected delta layout")
        meta = json.loads(archive.read("manifest.json"))
        need(meta["schema"] == "dopamine-082-v1" and meta["base"] == BASE_HASH, "Wrong delta or base")
        size = meta["bytes"]
        need(type(size) is int and 0 < size <= MAX_SIZE and
             archive.getinfo("literal.bin").file_size <= size, "Invalid APK size")
        cursor, seen = 0, set()
        with archive.open("literal.bin") as data, apk.open("xb") as out:
            for start, name in meta["refs"]:
                need(type(start) is int and cursor <= start < size and name not in seen,
                     "Bad stream reference")
                seen.add(name)
                entry = old.getinfo(name)
                need(start + entry.compress_size <= size, "ZIP stream out of range")
                copy_bytes(data, out, start - cursor)
                src.seek(payload(src, entry))
                copy_bytes(src, out, entry.compress_size)
                cursor = start + entry.compress_size
            copy_bytes(data, out, size - cursor)
            need(not data.read(1), "Unused delta bytes")
    need(apk.stat().st_size == size and digest(apk) == meta["sha256"], "Restored APK hash mismatch")


MEDIA_HASH = '1e42fc87fc988c8908d8bcd31c6f2b7a565bd5bac192320aa4c4f71d48a8b622'
GAME = 'Dopamine-0.8.5.5.apk'
MODULES = {
    'dopamine': ('dopamine', '0.8.5.5', 14, GAME),
    'live': ('live', '0.8.4', 12, 'SETA-Live-0.8.4.apk'),
    'bridge': ('bridge', '0.8.0', 8, 'SETA-Bridge-0.8.0.apk'),
    'studio': ('studio', '0.8.0', 8, 'SETA-Studio-0.8.0.apk'),
    'coach': ('coach', '0.8.1', 9, 'SETA-Coach-0.8.1.apk'),
    'core': ('lilith', '0.8.1', 9, 'Lilith-Core-0.8.1.apk'),
}


def check_release(dist, aapt):
    catalog = json.loads((dist / 'seta-catalog.json').read_bytes())
    need(catalog.get('schema') == 1 and set(catalog['components']) == set(MODULES), 'Incomplete catalog')
    expected = {data[3] for data in MODULES.values()} | {'seta-catalog.json', 'Dopamine-Media.zip'}
    need({f.name for f in dist.iterdir()} == expected, 'Unexpected distribution files')
    need(digest(dist / 'Dopamine-Media.zip') == MEDIA_HASH, 'Media archive changed')
    for key, (suffix, version, code, name) in MODULES.items():
        path = dist / name
        package = 'app.setapublic.' + suffix
        entry = catalog['components'][key]
        need(entry == dict(packageName=package, versionCode=code, version=version, tag='v0.8.5.5',
                           asset=name, bytes=path.stat().st_size, sha256=digest(path)), 'Catalog mismatch ' + name)
        info = subprocess.check_output([aapt, 'dump', 'badging', path], text=True)
        for token in (f"package: name='{package}'", f"versionCode='{code}'", f"versionName='{version}'"):
            need(token in info.splitlines()[0], 'Manifest mismatch ' + name)
        need(('launchable-activity:' in info) == (key == 'core'), 'Unexpected launch mode ' + name)
        need('application-debuggable' not in info, 'Debug APK ' + name)
        if key == 'dopamine':
            manifest = subprocess.check_output([aapt, 'dump', 'xmltree', path, '--file', 'AndroidManifest.xml'], text=True)
            need('app.setapublic.lilith.permission.OPEN_MODULE' in manifest, 'Missing Core permission')
            need('android.intent.category.LAUNCHER' not in manifest, 'Game has independent launcher')
        print('Verified', name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', metavar='AAPT2', type=Path, help='Validate a complete distribution')
    args = parser.parse_args()
    dist = Path('dist')
    if args.check:
        check_release(dist, args.check)
    else:
        base, delta = Path('dopamine.apk'), Path('update-dopamine.zip')
        output = dist / GAME
        need(digest(base) == BASE_HASH, 'Wrong 0.8.5 input for dopamine')
        dist.mkdir(exist_ok=True)
        restore_delta(base, delta, output)
        entry = json.loads(Path('seta-catalog.json').read_bytes())['components']['dopamine']
        need(entry['asset'] == GAME and output.stat().st_size == entry['bytes']
             and digest(output) == entry['sha256'], 'Unexpected restored APK')
        print(output, entry['sha256'])
