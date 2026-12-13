# Linux programs and guest development

The normal NVMe kernel loads both KEF and a subset of x86_64 Linux ELF files. The file header determines the ABI. Linux programs run in ring 3 on the same Jihoo scheduler, filesystem, pipes, keyboard and network stack as native programs. The kernel translates Linux syscall numbers and data layouts in [standalone/linux.jh](../src/jihoo/standalone/linux.jh) and its sibling modules. The diskless and diagnostic images keep their restricted boot paths.

## Prepare a disk

From the repository root, follow the [build prerequisites](../README.md#build-and-run). Stop any VM using the image first. For an isolated development disk use a fresh path.

```sh
export KAGUYA_DISK_IMAGE=target/work.img
./user/build.sh
KAGUYA_JIHOO=1 KAGUYA_BUSYBOX=/path/to/static/busybox ./user/insert.sh
./run.sh
```

Both options are independent. Omit `KAGUYA_BUSYBOX` for a Jihoo-only setup. The installer accepts a locally supplied static Linux executable such as the amd64 binary from Debian's `busybox-static` package. It never fetches binaries. Native programs occupy eight `.kef` files in the root. Optional components use `/busybox`, `/jihoo` and `/lib`. Reinstalling replaces matching paths, so keep projects in a separate directory. Use `./run.sh` for subsequent boots.

To add just the compiler to a prepared disk, run `bash tools/install-jihoo.sh target/work.img`. It uses `JIHOO_BIN` and the compiler sources in `JIHOO_SOURCE` (default `../jihoo2`). It builds a freestanding Linux executable using tinyasm and links it with `ld.lld` in the private high user address range. It installs the x86_64 library modules under `/lib`, including the freestanding implementation of `os_thread` under the shorter fallback name `os_thread.jh`.

## Everyday commands

Try these commands in the guest with the compiler installed.

```text
run lib/hello.jh "my OS"
mkdir work
cd work
cat /lib/hello.jh > main.jh
edit main.jh
jihoo check --freestanding main.jh
jihoo build --freestanding main.jh -o hello
./hello Jihoo
run main.jh "from the shell"
ls -1
shutdown
```

Ctrl-S saves in the editor. Ctrl-Q exits, with a second press required to discard edits. The shell's `run` command launches the compiler and the resulting program in sequence. It creates an unused `.runNNN` directory in the current directory and removes the temporary executable after loading it. A failed build skips execution. The compiler's own `jihoo run` requires process creation that the Linux layer does not yet provide. Use the shell's `run` or the explicit build command above.

![The native kaguyaOS editor showing the Jihoo greeting example in main.jh](screenshots/editor.png)

With BusyBox installed, the shell also resolves selected applet names. Explicit paths and `exec` bypass aliases. Use `busybox NAME` to select an applet directly. Only applets whose dependencies are available will work.

```text
printf 'red\nblue\nred\n' > colors
cat colors | sort | uniq -c
cp colors copy
grep blue < copy
seq 1 10000 | wc -l
busybox pwd
date -u
```

One command line holds 512 bytes, with up to 16 words per stage and eight stages. Quoting and escaping preserve spaces, empty arguments and literal operators for Linux programs. KEF v1 receives a flat string. Use the editor or redirection for paths with spaces when `write` would be ambiguous. The shell keeps 16 commands in memory. Page Up and Page Down review up to 512 rows including the live screen. A clear or full-screen editor session resets scrollback.

## Exchange files with the host

After shutdown, use the same image path on the host. The [disk tool](tools.md#disk-image-tool) uses the kernel's KAGFAT16 implementation.

```sh
tool=target/jihoo-tools/kef-tool
"$tool" list target/work.img work
"$tool" extract target/work.img work/main.jh target/main.jh
"$tool" insert target/work.img examples/hello.jh work/example.jh
../jihoo2/out/dev-jihoo build --freestanding examples/hello.jh -o target/greet
"$tool" insert-linux target/work.img target/greet work/greet
```

`insert-linux` checks the ELF layout before replacing the destination. It cannot predict the program's required syscalls. After boot, type `work/greet guest`. For an example exercising the ABI directly, see [tools/linux-probe.jh](../tools/linux-probe.jh).

## Compatibility boundaries

| Area | Current behavior |
|---|---|
| Executables | Little-endian x86_64 static ET_EXEC and self-relocating static PIE. Files up to 8 MiB, up to 64 MiB of mapped segments, aligned non-overlapping pages, executable entry, no writable executable segments or executable stack. The loader rejects `PT_INTERP` and `DT_NEEDED`. |
| Addresses | Fixed low images must fit in free pages in `[0x200000, 0x800000)`. Firmware mappings remain reserved. High fixed images and biased PIEs use `[0x400000000000, 0x600000000000)`. The compiler installed by the host uses the latter range. |
| Startup | Linux argument and environment vectors, auxiliary vector, FS/GS bases and x87/SSE state. The environment sets `PATH=/`, `HOME=/`, `LANG=C`, `TERM=dumb`, `JIHOO_PATH=/lib`, `JIHOO_THREADS=1` and `JIHOO_ELF_BASE=0x400000000000`. The last setting puts new freestanding Jihoo executables in private user memory. The user stack starts at 512 KiB and can grow to 8 MiB. |
| Memory | Byte-granular `brk` (256 MiB heap), private anonymous `mmap` (4 GiB address range), `mprotect` and anonymous `munmap`. Each mapped page needs a physical frame. No file-backed or executable anonymous mappings. |
| Files | Up to 32 descriptors, shared offsets for `dup`, blocking pipes, reads and writes including vectors and positioned I/O, seeks, sync, stat, directory listings, relative paths and common `*at` operations. Includes `/dev/null`. Modes, IDs and timestamps are synthetic. Deleted or replaced handles become invalid. |
| Console | One canonical reader, 4 KiB line buffer, echo control, terminal size, Backspace, Ctrl-U and Ctrl-D. Ctrl-C can stop a foreground Linux program while reading, sleeping or running user code. A blocked kernel I/O operation may need to finish first. |
| Time and randomness | A 100 Hz clock, wall time seeded from UEFI when available and blocking sleeps. QEMU defaults to `KAGUYA_CPU=qemu64,+rdrand`. Without usable RDRAND, `getrandom` returns ENOSYS and startup `AT_RANDOM` uses a non-cryptographic fallback. |
| Network | Blocking IPv4 UDP and client TCP with selected socket operations. No listening sockets, loopback interface or IPv6. Native `wget` handles HTTP only. |

This is a single-user development environment. Dynamic libraries, Linux drivers, `fork`, `execve`, Linux threads, full signals, job control, raw terminals and graphical Linux applications are outside the current implementation. Unsupported syscall numbers generally return `-ENOSYS`. Use trusted programs and keep backups of important files.

## Verify in snapshots

The first command installs test fixtures on a separate disk. Leave out each optional component and its matching smoke flag if unavailable.

```sh
KAGUYA_JIHOO=1 KAGUYA_BUSYBOX=/path/to/static/busybox bash tools/check-rust-free-build.sh --tests
python3 tools/gpu-smoke.py --disk-image target/rust-free-check/nvme.img \
  --editor --jihoo --busybox --linux --network --abi --jogak --cpus 4 --require-smp --shutdown
```

The checks use USB input and a temporary QEMU disk snapshot. The editor and compiler checks reset the guest inside that snapshot and reopen saved data. The network checks use a local HTTP fixture. Use `--command 'ls -1'` to capture other shell interactions in the serial log.
