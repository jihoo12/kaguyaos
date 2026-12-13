# kaguyaOS 안에서 커널까지 다시 빌드하기

QEMU의 개발용 이미지에서 Jihoo 컴파일러, 어셈블러, 기본 프로그램, EFI 커널을 소스부터 다시 만들 수 있습니다. 원래 커널과 새 커널은 부팅할 때 선택할 수 있습니다.

## 처음 준비할 때

x86-64 Linux에서 `kaguyaos`와 `jihoo2`를 같은 상위 폴더에 둡니다. Jihoo 2는 `--target kaguya`와 tinyasm의 x86-64 COFF 입력을 지원하는 버전이 필요합니다. 아래 명령은 `kaguyaos` 폴더에서 실행하세요.

```sh
(cd ../jihoo2 && ./dev)
nix develop
unset KAGUYA_DISK_IMAGE
KAGUYA_JIHOO=system ./run.sh
```

이 명령은 처음 실행할 때 `target/system/nvme.img`를 만듭니다. 일반 `nvme.img`와 USB 작업 공간은 그대로 둡니다. VM을 켜지 않고 준비만 하려면 마지막 줄 대신 `./tools/prepare-system.sh`를 실행하세요.

## 이미 준비된 이미지로 부팅할 때

```sh
./run.sh --prepared-system
```

KVM을 쓸 수 있으면 `KAGUYA_CPU=host ./run.sh --prepared-system -accel kvm`을 권장합니다. 이 단계는 호스트 컴파일러를 실행하지 않습니다. QEMU와 OVMF가 필요하며 개발 셸 밖에서는 `OVMF_BIOS`를 펌웨어 파일 경로로 설정해야 합니다.

- **1 또는 Enter**로 원래 커널과 셸을 시작합니다. 첫 빌드는 여기서 실행하세요.
- **2**로 게스트에서 빌드한 `/build/os.efi`를 시작합니다. 빌드를 마친 이미지에서는 바로 2번을 고를 수 있습니다.

## 게스트에서 빌드하고 다시 부팅하기

`kaguya>` 프롬프트에서 실행하세요.

```text
rebuild all
```

`Identical files`는 게스트에서 두 번 빌드한 컴파일러가 바이트 단위로 일치한다는 뜻입니다. 나머지 빌드가 끝나고 `Build complete in /build`가 나오면 `reboot`를 입력하고 **2**를 고르세요.

`Rebuilt shell`이 보이면 새 셸이 실행 중입니다. 이 셸에서는 `ls`, `jihoo`, `run`, `rebuild`가 `/build`에 있는 프로그램을 먼저 찾습니다. 원래 프로그램은 `/ls.kef`, `/jihoo`처럼 전체 경로로 실행할 수 있습니다.

```text
jihoo --version
ls /build
run --kef /lib/native.jh Jihoo
df
```

## 소스 바꾸기

1. `edit /src/standalone/platform.jh`로 커널 소스를 열고 NVMe 부팅 문구를 바꿔 보세요. **Ctrl-G**로 줄 번호를 지정할 수 있습니다.
2. **Ctrl-S**로 저장하고 **Ctrl-Q**로 편집기를 닫습니다.
3. `rebuild kernel /build/jihoo3`로 커널을 빌드합니다. 컴파일러부터 전부 다시 만들려면 `rebuild all /build/jihoo3`를 사용하세요.
4. 성공하면 `reboot` 후 **2**를 고르고 QEMU의 시리얼 출력에서 바꾼 문구를 확인합니다.

기본 프로그램만 바꿀 때는 `rebuild user /build/jihoo3`를 사용하세요. `/build/init.kef`로 새 셸을 시험하고 `exit`로 돌아올 수 있습니다.

## 문제가 생겼을 때

- 커널 컴파일이나 링크가 실패하면 이전에 성공한 EFI 파일을 유지합니다. 다른 빌드 결과는 일부만 갱신될 수 있습니다.
- 부팅이 멈추면 VM을 다시 시작하고 **1**을 선택하세요. 원래 커널과 새 커널은 같은 NVMe 파일시스템을 사용합니다.
- 종료할 때는 `shutdown`을 사용하세요. 테스트할 때 `./run.sh --prepared-system -snapshot`을 쓰면 VM 종료 시 변경 사항을 버립니다.
- 호스트에서 디스크 파일을 조작하기 전에 QEMU를 종료하세요. `KAGUYA_JIHOO=system ./build_insert_run.sh`는 게스트에서 수정한 소스까지 덮어쓸 수 있으므로 먼저 백업하세요.

이 부팅 메뉴는 QEMU용입니다. USB에서는 [USB 작업 공간](hardware/usb-quickstart.ko.md)을 사용하세요. 각 빌드 단계와 자동 검사는 [영문 안내](selfhosting.md)에 있습니다.
