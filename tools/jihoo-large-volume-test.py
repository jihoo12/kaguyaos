"""Independent disk-layout and regular-file checks for the flat image tool."""
import os
from pathlib import Path
from struct import pack
import subprocess
import sys
import tempfile

LARGE = 0x4B41474641544C47
LEGACY = 0x4B41474641543136
MINIMUM = 522544 * 512


def run(*args, fail=False):
    result = subprocess.run([sys.argv[1], *args], text=True, capture_output=True)
    if result.returncode != int(fail):
        raise SystemExit(f"Unexpected kef-tool result for {args}: {result}")
    return result.stdout


def header(image):
    with image.open('rb') as stream:
        return stream.read(320 * 512)


def patch(image, offset, data):
    with image.open('r+b') as stream:
        stream.seek(offset)
        stream.write(data)


with tempfile.TemporaryDirectory() as directory:
    work = Path(directory)
    image = work / 'test.img'
    source = work / 'source'
    saved = work / 'saved'
    source.write_bytes(bytes(range(256)) * 20)
    pipe = work / 'pipe'
    os.mkfifo(pipe)
    for command in ('format-large', 'check-large'):
        assert 'regular image file' in run(command, pipe, fail=True)

    with image.open('xb') as stream:
        stream.truncate(MINIMUM - 512)
    run('format', image)
    run('insert', image, source, 'legacy')
    legacy = header(image)
    assert legacy[:38] == pack('<QH7I', LEGACY, 512, 8, 1, 64, 65, 16, 81, 16382)
    run('check', image)
    run('check-large', image, fail=True)
    assert 'too small' in run('format-large', image, fail=True)
    assert header(image) == legacy
    run('extract', image, 'legacy', saved)
    assert saved.read_bytes() == source.read_bytes()

    # Early 1 GiB images advertised all physical clusters. The original
    # 64-sector FAT remains the allocation limit, regardless of this field.
    old = work / 'historical.img'
    with old.open('xb') as stream:
        stream.truncate(1 << 30)
        stream.write(pack('<QH7I', LEGACY, 512, 8, 1, 64, 65, 16, 81, (2097152 - 81) // 8))
        stream.seek(512)
        stream.write(b'\xf8' + b'\xff' * (64 * 512 - 1))
        stream.seek(81 * 512 - 32)
        stream.write(pack('<22sHIB3x', b'welcome', 2, 6, 1))
        stream.write(b'legacy')
    original = header(old)
    run('check', old)
    run('check-large', old, fail=True)
    run('extract', old, 'welcome', saved)
    assert saved.read_bytes() == b'legacy'
    run('insert', old, source, 'overflow', fail=True)
    assert header(old) == original

    with image.open('r+b') as stream:
        stream.truncate(MINIMUM)
    run('format-large', image, 'invalid', fail=True)
    assert header(image) == legacy
    run('format-large', image)
    run('check-large', image)
    run('check', image)
    metadata = header(image)
    assert metadata[:38] == pack('<QH7I', LARGE, 512, 8, 1, 255, 256, 64, 320, 65278)
    assert metadata[512:516] == b'\xf8\xff\xff\xff' and not any(metadata[516:])
    for offset, value in ((0, pack('<Q', LEGACY)), (30, pack('<I', 81)), (34, pack('<I', 16382)),
                          (512, b'EFI PART'), (450, b'\xee' + bytes(59) + b'\x55\xaa')):
        patch(image, offset, value)
        before = header(image)
        run('check', image, fail=True)
        run('check-large', image, fail=True)
        run('insert', image, source, 'test', fail=True)
        if offset in (450, 512):
            assert 'GPT' in run('format-large', image, fail=True)
        assert header(image) == before
        patch(image, 0, metadata)

    # Force the two-cluster file to occupy the very end of the FAT.
    patch(image, 516, b'\xff' * (65276 * 2))
    run('mkdir', image, 'src')
    run('insert', image, source, 'src/program')
    # Refuse to replace a file whose storage is also referenced by another name.
    directory = 256 * 512
    before = header(image)
    record = before[directory + 32:directory + 64]
    patch(image, directory + 64, b'sibling' + record[7:])
    shared = header(image)
    for operation in [('check', image), ('check-large', image), ('insert', image, source, 'src/program'),
                      ('delete', image, 'src/program')]:
        assert 'metadata' in run(*operation, fail=True)
        assert header(image) == shared
    patch(image, 0, before)
    run('extract', image, 'src/program', saved)
    assert saved.read_bytes() == source.read_bytes()
    assert run('list', image, 'src') == 'program 5120\n'
    assert image.stat().st_size == MINIMUM
    run('delete', image, 'src/program')
    run('rmdir', image, 'src')
    assert header(image)[256 * 512 - 4:] == bytes(4 + 64 * 512)
    print('kef-tool passed explicit large format, legacy images, GPT refusal and high-cluster extraction')
