# Jihoo userspace

The eight default native Jihoo programs are `init`, `ls`, `cat`, `write`, `rm`, `ping`, `wget` and `edit`. The development profiles add `rebuild`. They use the KEF executable format and [native syscall IDs](../../docs/syscall.md) `0..55`. `kaguya.jh` supplies syscall wrappers and panic handling. `runtime.S` supplies entry, syscall, timestamp and memory helpers.

```sh
./user/build.sh
./user/insert.sh
./run.sh
```

The build checks `JIHOO_BIN`, `../jihoo2/out/dev-jihoo` and PATH in that order. Manual builds need Clang and LLVM `ld.lld`; `CC` and `JIHOO_LD` select them. Outputs are in `target/jihoo-user/` by default, overridable with `KAGUYA_USER_OUTPUT`. `KAGUYA_DISK_IMAGE` selects the image used by insertion and QEMU. Existing images must pass recognition; only a new host image is automatically initialized.

`./user/build.sh verify` builds the optional syscall/thread/preemption probe. `bash user/build-jihoo.sh PROGRAM...` remains available for direct program selection. Native code uses `-mno-red-zone -mgeneral-regs-only`. The shell command `jogak status` queries the active network and display providers through syscall 42.

Inside the guest, `run --kef /lib/native.jh` builds and runs a temporary native program. The [system development image](../../docs/selfhosting.md) also includes the assembler and source tree needed for `rebuild all`. The rebuilt boot shell prefers tools under `/build`. Explicit paths such as `/ls.kef` still select the seed tools. Launch `/build/init.kef` manually to try a nested shell and use `exit` to return.

Use `cd`, `pwd`, `mkdir` and `rmdir` to work in directories. Press Tab to complete a path or Up to recall a command. Page Up and Page Down review output. The editor saves with Ctrl-S and exits with Ctrl-Q. Set `KAGUYA_JIHOO=1` during insertion to enable `run lib/hello.jh`. Set `KAGUYA_BUSYBOX` to a static x86_64 executable to add common Linux tools. Both use the [Linux compatibility layer](../../docs/linux.md).

The shell supports eight-stage pipelines, input/output/append redirection, inherited standard descriptors, explicit `exec` arguments and syntax-error handling. Native tests cover descriptor and pipe ownership. QEMU verifies file creation/read/overwrite/delete, constant frame use across 40 executions, shared-address-space threads, legacy ABI calls, timer preemption, gateway ping and local HTTP fixtures. HTTP tests include relative redirects, streaming a 10,200-byte body through bounded pipes, file output, errors and truncated responses. HTTPS is rejected explicitly.

The separate hardware shell embeds the Jihoo shell and four file utilities in a temporary 8 MiB RAM filesystem, with a polled USB keyboard and storage/network/timers/APs off:

```sh
./tools/build-hardware-shell.sh
python3 tools/gpu-smoke.py --hardware-shell --shell-io --shutdown
```

The [USB workspace](../../docs/hardware/usb-workspace.md) includes the editor, a persistent `work` directory and an optional compiler. Check the active medium and free space with `df`, then use `sync` and `shutdown` before disconnecting. In `edit`, Ctrl-K switches between English and Korean two-set input. The editor accepts ASCII and modern Hangul text up to 512 KiB. Ctrl-G jumps to a line and Page Up / Page Down move by one screen. Use ASCII filenames.

See the [root README](../../README.md) for normal NVMe/network checks and physical-hardware limitations, and the [migration history](../../docs/jihoo-full-port.md) for the compiler fixes used during the port.
