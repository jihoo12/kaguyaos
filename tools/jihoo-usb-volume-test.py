"""Independent GPT fixtures for the Jihoo USB volume tests."""
from pathlib import Path
from struct import pack, pack_into
import subprocess
import sys
import tempfile
from uuid import UUID
from zlib import crc32


ESP = UUID("c12a7328-f81f-11d2-ba4b-00a0c93ec93b").bytes_le
DATA = UUID("5547414b-4159-534f-a716-4b4147464154").bytes_le
BOOT = UUID("00112233-4455-6677-8899-aabbccddeeff")
FIRST = 133120
SECTORS = 60063744
LENGTH = 262144


def fixture(path, expect, layer=None, offset=0, value=None, length=LENGTH):
    mbr = bytearray(512)
    pack_into("<B3sB3sII", mbr, 446, 0, b"\0\2\0", 0xee, b"\xff"*3, 1, SECTORS-1)
    mbr[510:] = b"\x55\xaa"
    entries = bytearray(128 * 128)
    pack_into("<16s16sQQ", entries, 0, ESP, BOOT.bytes_le, 2048, FIRST-1)
    pack_into("<16s16sQQQ72s", entries, 128, DATA, b"p"*16, FIRST, FIRST+length-1,
              0, "KAGUYA".encode("utf-16le"))
    volume = bytearray(1024)
    pack_into("<QH7I", volume, 0, 0x4b41474641543136, 512, 8, 1, 64, 65, 16, 81,
              min((length-81)//8, 16382))
    volume[512:516] = b"\xf8\xff\xff\xff"

    def patch(name, data):
        if layer == name:
            if value is None:
                data[offset] ^= 1
            else:
                assert data[offset:offset+len(value)] != value
                data[offset:offset+len(value)] = value

    def header(here, alternate, start, label):
        data = bytearray(512)
        pack_into("<8sIIIIQQQQ16sQIII", data, 0, b"EFI PART", 0x10000, 92, 0, 0, here,
                  alternate, 34, SECTORS-34, b"d"*16, start, 128, 128, crc32(entries))
        patch("headers", data)
        patch(label, data)
        pack_into("<I", data, 16, crc32(data[:92]))
        patch(label + "-raw", data)
        return data

    # Change fields before CRC calculation to test validation independently
    # of corrupt media. The raw mutations below retain the old checksums.
    patch("entries", entries)
    patch("mbr", mbr)
    patch("volume", volume)
    primary = header(1, SECTORS-1, 2, "primary")
    backup = header(SECTORS-1, 1, SECTORS-33, "backup")
    patch("entries-raw", entries)
    other = entries.copy()
    patch("backup-entries-raw", other)
    with path.open("wb") as disk:
        disk.truncate(SECTORS * 512)
        disk.write(mbr + primary + entries)
        disk.seek(FIRST * 512)
        disk.write(volume)
        disk.seek((SECTORS-33) * 512)
        disk.write(other + backup)
    result = subprocess.run([sys.argv[1], path, expect])
    if result.returncode:
        raise SystemExit(f"USB fixture failed for {expect=} {layer=} {offset=} {value=}")


def check_tool(usb):
    def tool(*args, fail=False):
        result = subprocess.run([sys.argv[2], *args], text=True, capture_output=True)
        if result.returncode != int(fail):
            raise SystemExit(f"Unexpected kef-tool result for {args}: {result}")
        return result.stdout

    fixture(usb, "accept")
    raw = usb.with_name("data.img")
    source = usb.with_name("example.bin")
    dest = usb.with_name("saved.bin")
    source.write_bytes(bytes(range(256)) * 40)
    with raw.open("xb") as file:
        file.truncate(LENGTH * 512)
    tool("format", raw)
    tool("mkdir", raw, "work")
    tool("insert", raw, source, "work/file")
    empty = usb.with_name("empty")
    empty.touch()
    tool("insert", raw, empty, "work/empty")
    tool("check", raw)
    tool("check-usb", raw, fail=True)
    dest.write_bytes(bytes(16384))
    tool("extract", raw, "work/file", dest)
    assert dest.read_bytes() == source.read_bytes()
    link = usb.with_name("alias")
    link.hardlink_to(raw)
    tool("extract", raw, "work/file", link, fail=True)
    assert raw.stat().st_size == LENGTH * 512
    with raw.open("rb") as file, usb.open("r+b") as image:
        image.seek(FIRST * 512)
        image.write(file.read(1024 * 1024))
    usb.chmod(0o400)
    before = usb.stat().st_mtime_ns
    assert "KAGFAT16" in tool("check-usb", usb)
    assert tool("list-usb", usb) == "work/\n"
    assert tool("list-usb", usb, "/work") == "file 10240\nempty 0\n"
    result = usb.with_name("copy")
    saved_empty = usb.with_name("saved-empty")
    tool("extract-usb", usb, "work/empty", saved_empty)
    assert saved_empty.read_bytes() == b""
    tool("extract-usb", usb, "/work/file", result)
    assert result.read_bytes() == source.read_bytes()
    tool("extract-usb", usb, "/work/file", usb, fail=True)
    tool("extract-usb", usb, "/work/file", dest, fail=True)
    symlink = usb.with_name("symlink")
    symlink.symlink_to(usb)
    tool("extract-usb", usb, "/work/file", symlink, fail=True)
    tool("check-usb", usb, "extra", fail=True)
    tool("list-usb", usb, "missing", fail=True)
    missing = usb.with_name("not-created")
    tool("extract-usb", usb, "work", missing, fail=True)
    tool("extract-usb", usb, "missing", missing, fail=True)
    assert not missing.exists() and usb.stat().st_mtime_ns == before

    # Even a stray KAGFAT signature in the MBR cannot enable flat image writes.
    usb.chmod(0o600)
    with usb.open("r+b") as image:
        image.write(pack("<Q", 0x4b41474641543136))
    before = usb.stat().st_mtime_ns
    for args in [("check",), ("delete", "work/file"), ("mkdir", "dir"), ("insert", source, "new")]:
        assert "GPT" in tool(args[0], usb, *args[1:], fail=True)
    assert usb.stat().st_mtime_ns == before
    with usb.open("r+b") as image:
        image.seek((FIRST + 1) * 512 + 4)
        image.write(b"\xff\xff")  # Shorten the FAT chain without changing the recorded size.
    tool("check-usb", usb, fail=True)
    tool("extract-usb", usb, "work/file", missing, fail=True)
    assert not missing.exists()
    fixture(usb, "reject", "backup-raw", 16)
    tool("check-usb", usb, fail=True)
    tool("list-usb", usb, fail=True)
    print("kef-tool passed read-only USB checks, nested extraction and overwrite protection")


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "usb.img"
    fixture(path, "accept")
    fixture(path, "small", length=131072)
    fixture(path, "accept", "headers", 40, pack("<Q", 2048))
    for layer, offset in [
        ("mbr", 446), ("mbr", 450), ("mbr", 454), ("mbr", 458), ("mbr", 462), ("mbr", 510),
        ("primary-raw", 16), ("backup-raw", 16), ("entries-raw", 56), ("backup-entries-raw", 56),
        ("primary", 0), ("backup", 8), ("primary", 12), ("headers", 20), ("primary", 24),
        ("primary", 32), ("backup", 24), ("backup", 32), ("primary", 40), ("headers", 48),
        ("backup", 56), ("primary", 72), ("backup", 72), ("headers", 80), ("headers", 84),
        ("backup", 88), ("headers", 92), ("entries", 0), ("entries", 32), ("entries", 48),
        ("entries", 128), ("entries", 176), ("entries", 183), ("entries", 184),
        ("entries", 185), ("entries", 204), ("entries", 256), ("entries", 16383),
        ("volume", 0), ("volume", 8), ("volume", 10), ("volume", 14), ("volume", 18),
        ("volume", 22), ("volume", 26), ("volume", 30), ("volume", 34), ("volume", 512),
    ]:
        fixture(path, "reject", layer, offset)
    fixture(path, "reject", "headers", 56, bytes(16))
    fixture(path, "reject", "headers", 40, pack("<Q", 33))
    fixture(path, "reject", "headers", 48, pack("<Q", FIRST + LENGTH - 2))
    fixture(path, "reject", "headers", 48, pack("<Q", SECTORS-33))
    fixture(path, "reject", "entries", 16, BOOT.bytes)
    for guid in (bytes(16), BOOT.bytes_le, b"d"*16):
        fixture(path, "reject", "entries", 144, guid)
    for offset, value in [(40, 2047), (40, FIRST), (160, FIRST-1), (160, 2**64-1),
                          (168, FIRST-1), (168, SECTORS-33), (168, 2**64-1), (176, 1 << 60)]:
        fixture(path, "reject", "entries", offset, pack("<Q", value))
    fixture(path, "reject", length=131071)
    print("Jihoo USB volume passed GPT, boot GUID, KAGFAT16, read faults and partition bounds")
    check_tool(path)
