# kaguyaOS

kaguyaOS is an experimental x86_64 UEFI operating system written in [Jihoo 2](https://github.com/jihoo-language/jihoo2). Boot it in QEMU to edit source files, compile Jihoo programs and keep your work on a virtual NVMe disk.

The kernel, shell, editor and drivers use Jihoo. A [Linux compatibility layer](docs/linux.md) lets the same shell run selected static Linux programs, including the Jihoo compiler and BusyBox. Native and Linux programs can share files and pipes. The long-term goal is to replace more of the external tools with native Jihoo programs.

![kaguyaOS running the Jihoo compiler, a compiled greeting and a BusyBox pipeline in QEMU](docs/screenshots/shell.png)

## Build and run

On an x86_64 Linux host, check out [jihoo2](https://github.com/jihoo-language/jihoo2) beside this repository. From the kaguyaOS root, build the host compiler once, enter the Nix development shell and boot with the guest compiler installed.

```sh
(cd ../jihoo2 && ./dev)
nix develop
KAGUYA_JIHOO=1 ./build_insert_run.sh
```

At the `kaguya>` prompt, try the [included example](examples/hello.jh).

```text
kaguya> run lib/hello.jh "my OS"
Hello, my OS!
```

Type `shutdown` to power off. Use `./run.sh` for later boots. It rebuilds the kernel and keeps files and programs on the existing disk. Run `./build_insert_run.sh` again to update installed native programs.

| First boot | What gets installed |
|---|---|
| `./build_insert_run.sh` | Eight native KEFs including the shell, editor, file utilities, ping and wget |
| `KAGUYA_JIHOO=1 ./build_insert_run.sh` | Native programs plus the compiler, library and example from the local checkout |
| `KAGUYA_JIHOO=1 KAGUYA_BUSYBOX=/path/to/busybox ./build_insert_run.sh` | Both of the above plus a static x86_64 Linux BusyBox supplied by you |

The two options work independently. To use another compiler checkout, set `JIHOO_SOURCE`. The scripts never download BusyBox. See [host tools and QEMU settings](docs/tools.md) for a manual setup, separate build steps and disk image commands.

**Disk safety.** The installer creates a sparse 1 GiB `nvme.img` if missing. It refuses unrecognized images. Stop QEMU before changing the image from the host. Use `./run.sh -snapshot` to discard guest writes when the VM exits. The custom [KAGFAT16 layout](docs/tools.md#disk-image-tool) currently provides about 64 MiB of data space and 256 entries across all directories. Keep backups of important files.

## Work inside kaguyaOS

With the guest compiler installed, copy the example into a project directory and open it in the [native editor](docs/screenshots/editor.png).

```text
mkdir work
cd work
cat /lib/hello.jh > main.jh
edit main.jh
```

Change the greeting, press **Ctrl-S** to save and **Ctrl-Q** to quit. The editor handles ASCII files up to 16 KiB. Use `run` for a temporary build or `jihoo build` to keep the executable.

```text
run main.jh Jihoo
jihoo build --freestanding main.jh -o hello
./hello Jihoo > greeting
cat greeting
```

After a normal shutdown and reboot, run `work/hello Jihoo` from the root. To copy your source back to the host, shut down the VM and run `target/jihoo-tools/kef-tool extract nvme.img work/main.jh main.jh` from the repository root.

The shell supports quoted arguments, up to eight pipeline stages, and `<`, `>` and `>>` redirection. With BusyBox installed, try `ls -1 | sort` or `seq 1 10000 | wc -l`. Type `help` for installed commands.

| Keys | Action |
|---|---|
| Up / Down | Recall recent commands |
| Left / Right, Ctrl-A / Ctrl-E | Move within the command line |
| Tab | Complete a path |
| Page Up / Page Down | Review earlier output |
| Ctrl-C | Cancel a line or interrupt a foreground Linux program |
| Ctrl-D | End a Linux console read on an empty line |

## Features

- **Kernel** — UEFI handoff, per-process page tables, ring 3, a preemptive SMP scheduler, blocking pipes and shared-address-space native threads. Assembly handles CPU entry, context switches and syscall boundaries.
- **Storage and input** — NVMe, KAGFAT16 directories, staged whole-file replacement and an xHCI boot-protocol USB keyboard.
- **Display** — A software desktop and terminal with VirtIO GPU 2D output and UEFI GOP fallback.
- **Networking** — Intel E1000, IPv4, ICMP, DNS A records, UDP and client TCP. Native `wget` supports streaming HTTP and redirects. HTTPS is unavailable.
- **Linux programs** — Selected single-threaded static x86_64 ELF binaries and self-relocating static PIEs. Dynamic libraries, `fork`, `execve` and graphical Linux applications remain unsupported. See the [compatibility table](docs/linux.md#compatibility-boundaries).

## Jogak

[Jogak](docs/tools.md#jogak) selects local driver packages at build time. The defaults are `e1000` and `virtio-gpu`. Select `none` for offline operation or `gop` for firmware graphics.

```sh
./jogak list
./jogak prefer display gop
./run.sh
```

Inside the guest, `jogak status` reports the active drivers, including any GOP fallback. On the host, `./jogak reset` restores the defaults for the next build.

## Verification

Run these commands in the development shell with the default drivers. The first builds the kernel, native programs and hardware images with Rust tools blocked. It runs the host tests and prepares a separate test disk. The second boots a disposable snapshot and tests editing, persistence, both executable formats, networking and SMP shutdown.

```sh
bash tools/check-rust-free-build.sh --tests
python3 tools/gpu-smoke.py --disk-image target/rust-free-check/nvme.img \
  --editor --linux --abi --network --jogak --cpus 4 --require-smp --shutdown
```

Use `--backend gop` to exercise the firmware display. The [guest development tests](docs/linux.md#verify-in-snapshots) also install the compiler and BusyBox, build a program inside the guest and run it again after a reset.

## Physical hardware milestones

Use the [isolated hardware images](docs/hardware/README.md) for hardware bring-up. Start with the firmware diagnostic, then try the diskless shell with its temporary 8 MiB RAM filesystem. Both leave physical storage untouched. The Jihoo images have been tested in QEMU. Physical NVMe, GPU, networking and SMP still need verification.

## Source map

| Area | Start here |
|---|---|
| Boot, memory and scheduling | [Kernel guide](src/jihoo/README.md) · [UEFI entry](src/jihoo/standalone/platform.jh) · [Scheduler](src/jihoo/task.jh) |
| Programs and system calls | [Userspace guide](user/jihoo/README.md) · [Native ABI](docs/syscall.md) · [Linux ABI](docs/linux.md) |
| Graphics, storage and networking | [Drivers](drivers/) · [Console](src/jihoo/console.jh) · [Filesystem](src/jihoo/filesystem.jh) · [TCP](src/jihoo/net_tcp.jh) |
| Development | [Host tools](docs/tools.md) · [Jihoo migration history](docs/jihoo-full-port.md) · [License](LICENSE) |
