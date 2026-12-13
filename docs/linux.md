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

To add the compiler to a prepared disk, run `bash tools/install-jihoo.sh target/work.img`. It uses `JIHOO_BIN` and the compiler sources in `JIHOO_SOURCE` (default `../jihoo2`). Use a Jihoo checkout supporting `--target kaguya` and `JIHOO_ELF_BASE`. It installs the x86_64 library modules under `/lib`, including the freestanding implementation of `os_thread` under the shorter fallback name `os_thread.jh`.

## Build a native program

With the compiler installed, run the [native greeting](../examples/native.jh) in the guest. The first command builds a temporary KEF. The second keeps an executable on disk.

```text
run --kef /lib/native.jh Jihoo
jihoo build --target kaguya /lib/native.jh -o greet.kef
./greet.kef "my OS" | cat
```

Expect `Hello from KEF, my OS!`. The compiler runs as a Linux ELF and writes a KEF v1 program that uses native system calls. The installer puts [the wrappers](../user/jihoo/kaguya.jh) and a host-assembled [runtime.o](../user/jihoo/runtime.S) in `/lib`. The compiler can find both through `JIHOO_PATH`. A KEF receives the command arguments joined by spaces.

The self-hosting image also includes the native program sources in `/user`. Try a private build of the file viewer and shell. The names below leave the installed programs in place.

```text
jihoo build --target kaguya /user/cat.jh -o mycat.kef
./mycat.kef /lib/native.jh
jihoo build --target kaguya /user/init.jh -o shell.kef
./shell.kef
exit
```

Use `exit` to return from the nested shell. The boot shell stays active until shutdown.

## Rebuild Jihoo inside kaguyaOS

For a complete system rebuild including the kernel and a boot menu, follow the [system image guide](selfhosting.md). The smaller profile below works on both virtual NVMe and the USB workspace.

Start in the [development shell](../README.md#build-and-run) with a Jihoo checkout whose built-in linker supports `JIHOO_ELF_BASE`. Use the same checkout for the host compiler and the guest sources. Leave `KAGUYA_DISK_IMAGE` unset to keep this work separate from other projects.

```sh
unset KAGUYA_DISK_IMAGE
KAGUYA_JIHOO=selfhost ./run.sh
```

On first boot the host creates `target/selfhost/nvme.img` with the seed compiler `/jihoo`, the Jihoo modules under `/compiler`, and the library and examples under `/lib`. Subsequent boots reuse this disk. To refresh installed files from the host, shut down and run `KAGUYA_JIHOO=selfhost ./build_insert_run.sh`. This overwrites matching paths, including local edits to the installed sources.

The default for this build is 1 GiB of guest RAM. With access to `/dev/kvm`, use `KAGUYA_JIHOO=selfhost KAGUYA_CPU=host ./run.sh -accel kvm` to speed up compilation. The default 256 MiB for an ordinary boot is too small for the compiler to rebuild itself.

For a complete compiler and userspace rebuild, run the [native build tool](../user/jihoo/rebuild.jh).

```text
rebuild compiler
rebuild user /build/jihoo3
/build/ls.kef -1 /build
/build/init.kef
exit
```

The tool creates `/build`, replaces its own outputs there and synchronizes the disk on success. It leaves the original compiler, commands and boot shell available. The first step compares both compiler builds in the guest. The second compiles the eight native programs and the tool itself from `/user`. For a quick userspace rebuild with the installed compiler, use `rebuild user`.

To do the compiler steps by hand, start in `/` and use fresh output names. The seed builds `jihoo2`, then `jihoo2` builds `jihoo3` from the same sources. Both commands disable the compiler cache.

```text
jihoo build --no-cache --freestanding --release compiler/main.jh -o jihoo2
./jihoo2 build --no-cache --freestanding --release compiler/main.jh -o jihoo3
./jihoo3 --version
./jihoo3 build --freestanding lib/compare.jh -o compare
./compare jihoo2 jihoo3
./jihoo3 build --freestanding lib/hello.jh -o hello
./hello kaguyaOS
sync
shutdown
```

All three compilers run as static x86_64 Linux ELF programs on the kaguyaOS kernel. The seed and both guest builds use Jihoo's built-in tinyasm linker at `0x400000000000`, where the full compiler fits in private user memory. They need no external linker, BusyBox or network connection in the guest.

The [comparison program](../examples/compare.jh) checks all bytes before printing the size and SHA-256 digest. Look for `Identical files` and `Hello, kaguyaOS!`. The digest can change when the sources change. Boot the same disk again and run `./compare jihoo2 jihoo3` and `./hello again` to verify persistence.

![The kaguyaOS shell compiling Jihoo twice, comparing the executables and running the greeting](screenshots/selfhost.png)

### Use the guest-built compiler on the Linux host

After a persistent build in `/` and a clean shutdown, you can use `jihoo3` to compile kaguyaOS itself on x86_64 Linux. Run these commands from the kaguyaOS checkout with the same Jihoo library. The host still supplies the assembly tools and linker for the OS build.

```sh
work=$(mktemp -d)
tool=target/jihoo-tools/kef-tool
"$tool" extract target/selfhost/nvme.img jihoo2 "$work/jihoo2"
"$tool" extract target/selfhost/nvme.img jihoo3 "$work/jihoo3"
cmp "$work/jihoo2" "$work/jihoo3"
sha256sum "$work/jihoo3"
chmod u+x "$work/jihoo3"
JIHOO_BIN="$work/jihoo3" JIHOO_PATH="$(realpath ../jihoo2/lib)" JIHOO_CACHE_DIR="$work/cache" ./build.sh
```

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
| Startup | Linux argument and environment vectors, auxiliary vector, FS/GS bases and x87/SSE state. The environment sets `PATH=/`, `HOME=/`, `LANG=C`, `TERM=dumb`, `JIHOO_PATH=/lib`, `JIHOO_THREADS=1`, `JIHOO_LINKER=tinyasm` and `JIHOO_ELF_BASE=0x400000000000`. The last setting puts new freestanding Jihoo executables in private user memory. The user stack starts at 512 KiB and can grow to 8 MiB. |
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

To run the compiler rebuild on its own, prepare the separate disk once and boot a disposable snapshot. If you already prepared it with `KAGUYA_JIHOO=selfhost ./run.sh`, shut down and run just the last command.

```sh
unset KAGUYA_DISK_IMAGE
./build.sh
./user/build.sh
KAGUYA_JIHOO=selfhost ./user/insert.sh
python3 tools/gpu-smoke.py --selfhost --shutdown
```

Add `--kvm` for hardware acceleration or `--disk-image PATH` to test another prepared disk. Use a fresh install with an unused `/qa-selfhost` directory name. The test builds both compilers there, checks that the comparison detects a different executable, rebuilds the native programs and compares them with the installed KEFs. It starts the new shell, returns to the original, resets the VM and checks the compiler digest, greeting and rebuilt file viewer. The base image stays unchanged.
