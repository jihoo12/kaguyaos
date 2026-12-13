# kaguyaOS USB로 처음 부팅하기

이 USB에는 진단 프로그램, 키보드 확인용 임시 셸, 파일을 저장하는 작업 환경이 들어 있습니다. 인터넷 연결 없이 한글 메모를 작성하고 Jihoo 코드를 컴파일할 수 있습니다. 아래 화면은 설치한 이미지의 사본을 QEMU에서 부팅해 캡처했습니다.

## 재부팅 없이 먼저 써 보기

빌드한 이미지와 QEMU가 있으면 프로젝트 디렉터리에서 아래 명령을 실행하세요. `OVMF_BIOS` 설정은 [빌드 환경](../tools.md#build-environment)을 참고하세요.

```sh
python3 tools/usb_vm.py --session --kvm
```

열린 창에서 3번을 누릅니다. 파일은 처음 실행할 때 복사한 `target/usb-workspace/session.img`에 저장됩니다. 실제 USB와 내장 디스크는 가상 머신에 연결하지 않습니다. `--session`을 빼면 종료할 때 변경 내용이 사라집니다. KVM을 사용할 수 없는 환경에서는 `--kvm`을 빼세요.

## 부팅 장치 선택

Fedora에서 USB와 키보드를 연결한 채 프로젝트 디렉터리에서 `python3 tools/usb-ports.py`를 실행하면 연결 위치를 확인할 수 있습니다. `Workspace 3  PASS on xHCI #0`은 기본 설정에서 연결 조건이 맞는다는 뜻입니다. 디스크 내용과 실제 부팅 여부는 확인하지 않습니다. 무선 마우스 수신기도 키보드로 표시될 수 있습니다.

1. 작업을 저장하고 컴퓨터를 종료합니다. USB와 유선 키보드를 허브 없이 같은 USB 컨트롤러에 연결합니다. 첫 부팅 때는 다른 USB 저장 장치와 무선 마우스 수신기를 분리하면 키보드를 구별하기 쉽습니다.
2. 컴퓨터를 켜고 일회성 부팅 메뉴에서 USB의 UEFI 항목을 선택합니다. ASUS TUF GAMING B650-E WIFI에서는 시작할 때 [Del 또는 F2로 UEFI에 들어가고](https://dlcdnets.asus.com/pub/ASUS/mb/SocketAM5/TUF_GAMING_B650-E_WIFI/E22583_TUF_GAMING_B650-E_WIFI_UM_WEB.pdf#page=28) [F8로 Boot Menu를 열 수 있습니다](https://www.asus.com/kr/support/faq/1013017/). 기본 부팅 순서는 그대로 두세요.
3. [kaguyaOS 메뉴](../screenshots/usb-menu.png)가 나타나면 아래 순서로 확인합니다. 부팅할 때마다 같은 USB를 다시 선택하세요.

| 키 | 확인할 내용 | 마치는 방법 |
| --- | --- | --- |
| 1 또는 Enter | 화면 정보와 `HARDWARE TEST READY`가 나오면 정상입니다. 이 상태에서 멈추도록 만들었습니다. | 리셋하거나 전원을 껐다 켭니다. |
| 2 | `ls`와 `cat welcome.txt`를 입력해 키보드를 확인합니다. 임시 RAM에만 저장됩니다. | `shutdown`을 입력합니다. |
| 3 | `df` 출력이 `usb`로 시작하면 USB에 저장할 수 있습니다. | `sync` 후 `shutdown`을 입력하고 전원이 꺼질 때까지 기다립니다. |

## 한글 메모와 Jihoo 실행

3번에서 다음 명령을 한 줄씩 입력하세요. 파일 이름은 영문으로 짓습니다.

```text
df
cat welcome.txt
cd work
edit notes.txt
```

[편집기](../screenshots/usb-hangul.png)에서 **Ctrl-K**를 누르면 위쪽에 **KO**가 표시됩니다. 두벌식으로 `gksrmf`를 누르면 한글이 입력됩니다. **Ctrl-S**로 저장하고 **Ctrl-Q**로 나옵니다. 한 파일은 최대 512KiB입니다. **Ctrl-G**를 누르고 줄 번호를 입력한 다음 **Enter**를 누르면 해당 줄로 이동합니다. **Page Up**과 **Page Down**으로 한 화면씩 이동할 수 있습니다. 셸 명령은 영문으로 입력합니다.

```text
cat notes.txt
run main.jh Jihoo
jihoo build --freestanding main.jh -o hello
./hello Jihoo
sync
shutdown
```

다시 3번으로 부팅해 `cat work/notes.txt`와 `work/hello again`을 실행하면 [저장한 글과 프로그램](../screenshots/usb-reboot.png)을 확인할 수 있습니다. `run`은 예제를 바로 실행하고, `jihoo build`는 실행 파일을 남깁니다.

## 문제가 생겼을 때

- `df`가 **ram**으로 시작하면 새 파일은 전원을 끌 때 사라집니다. 화면 위쪽의 `USB workspace unavailable` 뒤에 원인이 나옵니다. 이때 USB를 다시 포맷하지 마세요.
- 메뉴에서만 키보드가 되면 전원을 끄고 다른 수신기와 허브를 빼고 다시 시도하세요. 2번 임시 셸은 처음 인식한 부트 키보드 하나만 씁니다. 3번은 같은 컨트롤러에 연결된 여러 부트 키보드에서 입력을 받습니다. 부팅 후 장치를 새로 연결하는 기능은 없습니다.
- `sync failed`가 보이면 저장 여부가 불확실합니다. 메모 내용을 따로 보관하고 `shutdown`으로 종료한 뒤 파일을 확인하세요.
- 이 환경은 내장 디스크, 네트워크, 보조 CPU를 사용하지 않습니다. USB 데이터 영역의 전체 용량은 약 64MiB이며 파일과 디렉터리를 합해 256개까지 저장합니다. 나머지 미할당 공간에 파티션을 추가하면 현재 커널이 저장을 거부합니다.

## Fedora에서 메모 꺼내기

위의 가상 머신에서 작업했다면 `shutdown`으로 종료하고 아래 명령을 실행하세요. 저장한 세션 파일에서 메모를 꺼냅니다.

```sh
target/jihoo-tools/kef-tool list-usb target/usb-workspace/session.img work
target/jihoo-tools/kef-tool extract-usb target/usb-workspace/session.img work/notes.txt vm-notes.txt
```

kaguyaOS를 종료한 뒤 Fedora로 돌아와 USB를 연결합니다. 파일 관리자가 USB를 자동으로 열었다면 먼저 마운트를 해제하세요. 프로젝트 디렉터리에서 `ls -l /dev/disk/by-id/usb-*`로 해당 USB를 찾아 아래 경로를 바꿉니다. `-part1`이나 `-part2`가 붙지 않은 전체 장치 링크를 사용합니다.

```sh
drive=/dev/disk/by-id/usb-REPLACE_WITH_THE_WHOLE_DISK_ID
python3 tools/install-usb.py "$drive" --list work
python3 tools/install-usb.py "$drive" --extract work/notes.txt recovered-notes.txt
```

두 명령은 USB를 읽기 전용으로 엽니다. 호스트 도구가 없다면 먼저 `bash tools/build-kef-tool.sh`를 실행하세요. 덮어쓰기를 막기 위해 저장할 파일 이름은 새 이름을 지정합니다. **`--erase`는 USB를 다시 설치해 작업 파일까지 지우는 옵션입니다.** 파일을 꺼낼 때는 사용하지 마세요.

[빌드 방법과 호환성 범위](usb-workspace.md)
