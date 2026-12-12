# KaguyaOS host tools

Run these commands from the checkout root. See the [build instructions](README.md#build-and-run) for the Jihoo 2 compiler and assembly tools.

## Jogak

`./jogak` builds [the manager](tools/jogak/main.jh) as a host program. It reads the [local package catalog](drivers/catalog.jh) and a profile containing one name per service. The profile is data. The kernel builder uses only names returned by the catalog and never evaluates the file as shell commands.

```sh
./jogak status
./jogak prefer net none
./jogak why net
./jogak build
cat target/kaguya/jogak.profile
./jogak reset
```

The final reset applies to future builds. To check a running kernel, type `jogak status` in the guest. A previously prepared NVMe image needs the updated `init.kef` from `./user/build.sh` and `./user/insert.sh` to recognize this command.

A network package exports the Ethernet frame, IRQ and lifecycle functions in [net_link.jh](drivers/net/e1000/net_link.jh). A display package provides [scanout.jh](drivers/display/virtio-gpu/scanout.jh) with initialization, presentation and an active backend name. The kernel retains its own network protocols and software surface. The compiler receives one directory per service through `-I`. Run `bash tools/test-jogak.sh` to check the dependency graph.

## KEF user binaries

[The linker script](user/linker.ld) places a 32-byte header before the code. Its first four bytes are `KEF` followed by version 1. The following four little-endian 32-bit fields describe the entry offset, file offset, in-memory size and stored size. The remaining header bytes are reserved. The stored payload ends before alignment of the zero-filled BSS. The build checks the file size before insertion. [The loader](src/jihoo/kef.jh) maps private pages and copies only the stored part.

## Disk image tool

[The host program](tools/kef-tool/main.jh) uses the same Jihoo filesystem modules as the kernel. The following example creates a disposable image under `target/`, inserts the seven KEFs and verifies a round trip.

```sh
mkdir -p target
work="$(mktemp -d target/kef-check.XXXXXXXX)"
export KAGUYA_DISK_IMAGE="$work/nvme.img"
export KAGUYA_USER_OUTPUT="$work/user"
./user/build.sh
./user/insert.sh
tool=target/jihoo-tools/kef-tool
"$tool" check "$KAGUYA_DISK_IMAGE"
"$tool" list "$KAGUYA_DISK_IMAGE"
"$tool" extract "$KAGUYA_DISK_IMAGE" init.kef "$work/init.kef"
cmp "$work/init.kef" "$KAGUYA_USER_OUTPUT/init.kef"
```

The tool also accepts `insert IMAGE SOURCE NAME` and `delete IMAGE NAME`. The explicit `format IMAGE` operation destroys the previous filesystem. The preparation script initializes only a newly created regular file and rejects an unrecognized existing volume. Use disposable files for testing.
