# kaguyaOS

kaguyaOS is an experimental x86_64 UEFI operating system written in [Jihoo 2](https://github.com/jihoo-language/jihoo2). Boot it in QEMU to edit source files, compile Jihoo programs and keep your work on a virtual NVMe disk.

The separate [USB workspace](docs/hardware/usb-workspace.md) boots from a removable drive. It includes firmware diagnostics, a temporary keyboard test shell and a persistent offline environment for programming and notes. To try it on Linux in the development shell, run `./tools/build-usb-workspace.sh`, then `python3 tools/usb_vm.py --session` and choose **3**. The VM keeps changes in its own image. [한국어 USB 사용 안내](docs/hardware/usb-quickstart.ko.md)

The kernel, shell, editor and drivers use Jihoo. A [Linux compatibility layer](docs/linux.md) lets the same shell run selected static Linux programs, including the Jihoo compiler and BusyBox. Native and Linux programs can share files and pipes. In the [system development image](docs/selfhosting.md), kaguyaOS can rebuild its compiler, assembler, native programs and EFI kernel, then boot the result.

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
kaguya> run --kef lib/native.jh Jihoo
Hello from KEF, Jihoo!
```

Type `shutdown` to power off. Use `./run.sh` for later boots. It rebuilds the kernel and keeps files and programs on the existing disk. Run `./build_insert_run.sh` again to update installed native programs.

| First boot | What gets installed |
|---|---|
| `./build_insert_run.sh` | Eight native KEFs including the shell, editor, file utilities, ping and wget |
| `KAGUYA_JIHOO=1 ./build_insert_run.sh` | Native programs plus the compiler, library, KEF runtime and examples from the local checkouts |
| `KAGUYA_JIHOO=selfhost ./run.sh` | A separate `target/selfhost/nvme.img` with native programs, their sources, compiler sources, library and examples |
| `KAGUYA_JIHOO=system ./run.sh` | A separate `target/system/nvme.img` with the full build sources and a choice of seed or guest kernel |
| `KAGUYA_JIHOO=1 KAGUYA_BUSYBOX=/path/to/busybox ./build_insert_run.sh` | Native programs, the compiler, library, example and a static x86_64 Linux BusyBox supplied by you |

`KAGUYA_JIHOO` and `KAGUYA_BUSYBOX` work independently. To use another compiler checkout, set `JIHOO_SOURCE`. The scripts never download BusyBox. See [host tools and QEMU settings](docs/tools.md) for a manual setup, separate build steps and disk image commands.

**Disk safety.** The installer creates a sparse 1 GiB `nvme.img` if missing. It refuses unrecognized images. Stop QEMU before changing the image from the host. Use `-snapshot` to discard guest writes when the VM exits. The standard [KAGFAT16 layout](docs/tools.md#disk-image-tool) provides about 64 MiB of data space and 256 entries across all directories. The system profile has about 255 MiB and 1,024 entries. Keep backups of important files.

## Rebuild and boot the whole system

Use a matching Jihoo 2 checkout with KEF and mixed COFF linking support. From the development shell, run `KAGUYA_JIHOO=system ./run.sh`. Choose **1** for the seed kernel and type the following at the guest prompt.

```text
rebuild all
reboot
```

Wait for `Build complete in /build` before rebooting. Choose **2** for the new EFI kernel and shell. The shell prefers the new programs in `/build`. Choose **1** on a later boot to return to the originals. Once prepared, `./run.sh --prepared-system` starts QEMU without rebuilding anything on the host.

See [self-hosting](docs/selfhosting.md) for faster KVM boots, individual build steps, recovery and the test that edits the kernel and builds it again after reboot. [한국어 빠른 시작](docs/selfhosting.ko.md)

## Build the compiler inside kaguyaOS

Use a Jihoo checkout supporting `JIHOO_ELF_BASE` and `--target kaguya`. Run `KAGUYA_JIHOO=selfhost ./run.sh` for each boot. It gives QEMU 1 GiB of RAM and prepares the separate disk on first use. At the guest prompt, build Jihoo from source and use the resulting compiler to repeat the build.

```text
rebuild compiler
rebuild user /build/jihoo3
/build/cat.kef /lib/native.jh
/build/init.kef
exit
```

`rebuild compiler` compares the two builds byte for byte. `rebuild user` builds all eight native programs and the build tool in `/build`. Try the new shell and type `exit` to return to the original. The [guest guide](docs/linux.md#rebuild-jihoo-inside-kaguyaos) shows the individual commands and how to verify the files after reboot.

## Work inside kaguyaOS

With the guest compiler installed, copy the example into a project directory and open it in the [native editor](docs/screenshots/editor.png).

```text
mkdir work
cd work
cat /lib/hello.jh > main.jh
edit main.jh
```

Change the greeting, press **Ctrl-S** to save and **Ctrl-Q** to quit. **Ctrl-K** switches between English and a Korean two-set keyboard in the editor. It accepts ASCII and modern Hangul in UTF-8 files up to 512 KiB. Press **Ctrl-G** and enter a line number to jump to a compiler diagnostic, or use **Page Up** and **Page Down** to move through the file. Use `run` for a temporary build or `jihoo build` to keep the executable.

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
- **Storage and input** — NVMe or USB mass storage in separate images, KAGFAT16 directories, staged whole-file replacement, `df`, `sync` and an xHCI boot-protocol USB keyboard.
- **Display** — A software desktop and terminal with VirtIO GPU 2D output, UEFI GOP fallback, 2× scaling at 1440p and 2160p, and Hangul text.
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

Start with the [firmware diagnostic and diskless shell](docs/hardware/README.md). Both leave storage untouched. The third [USB workspace](docs/hardware/usb-workspace.md) can write files to its own KAGUYA partition. Internal storage, networking and secondary CPUs stay off. These builds have been tested in QEMU. Booting them on a physical computer still needs verification.

## Source map

| Area | Start here |
|---|---|
| Boot, memory and scheduling | [Kernel guide](src/jihoo/README.md) · [UEFI entry](src/jihoo/standalone/platform.jh) · [Scheduler](src/jihoo/task.jh) |
| Programs and system calls | [Userspace guide](user/jihoo/README.md) · [Native ABI](docs/syscall.md) · [Linux ABI](docs/linux.md) |
| Graphics, storage and networking | [Drivers](drivers/) · [Console](src/jihoo/console.jh) · [Filesystem](src/jihoo/filesystem.jh) · [TCP](src/jihoo/net_tcp.jh) |
| Development | [Host tools](docs/tools.md) · [Jihoo migration history](docs/jihoo-full-port.md) · [License](LICENSE) |
