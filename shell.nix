{ pkgs ? import <nixpkgs> {} }:

pkgs.mkShell {
  packages = with pkgs; [
    qemu
    OVMF
    python3
    mtools
    dosfstools
    util-linux
    binutils
    llvmPackages_21.clang
    llvmPackages_21.lld
  ];

  shellHook = ''
    export OVMF_BIOS="${pkgs.OVMF.fd}/FV/OVMF.fd"
    export CC=clang
    export JIHOO_LD=ld.lld
    echo "KaguyaOS uses JIHOO_BIN, ../jihoo2/out/dev-jihoo or jihoo on PATH"
  '';
}
