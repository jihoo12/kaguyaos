# Source from the repository root. Prepare the adjacent Jihoo 2 seed with ./dev.
if [[ -z "${JIHOO_BIN:-}" ]]; then
    if [[ -x ../jihoo2/out/dev-jihoo ]]; then
        export JIHOO_BIN="$PWD/../jihoo2/out/dev-jihoo"
    else
        export JIHOO_BIN=jihoo
    fi
fi
if ! command -v "$JIHOO_BIN" >/dev/null; then
    echo 'Jihoo 2 compiler missing. Run (cd ../jihoo2 && ./dev) or set JIHOO_BIN.' >&2
    exit 1
fi
export JIHOO_LD="${JIHOO_LD:-ld.lld}"
if [[ "${KAGUYA_JIHOO:-}" == selfhost || "${KAGUYA_JIHOO:-}" == system ]]; then
    export KAGUYA_DISK_IMAGE="${KAGUYA_DISK_IMAGE:-target/$KAGUYA_JIHOO/nvme.img}"
    export KAGUYA_MEMORY="${KAGUYA_MEMORY:-1024}"
fi
