#!/usr/bin/env bash
# Build MspTRX rev 4 ('duty' / 'gate' for the duty-cycle amplitude sweep, msp_trx_ber.py dsweep-*) for the
# MSP-EXP430FR5994. Run it yourself; it touches no board.
#   1. TI's msp430-gcc 9.3.1.11 + device headers into ~/ti (downloaded once, ~85 MB)
#   2. toolchain check: rebuild rev 2 from git and compare with build/MspTRX.hex (the firmware on the board) - must be
#      IDENTICAL, else the flags / compiler differ from the ones the flashed build was made with and nothing is built
#   3. build/MspTRX_rev4.hex + .elf from the current MspTRX.ino
# Flashing stays a separate step (printed at the end).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
TI="${TI_DIR:-$HOME/ti}"
URL="https://dr-download.ti.com/software-development/ide-configuration-compiler-or-debugger/MD-LlCjWuAbzH/9.3.1.2"
GCC="$TI/msp430-gcc-9.3.1.11_linux64/bin"
INC="$TI/msp430-gcc-support-files/include"
mkdir -p "$TI"
if [ ! -x "$GCC/msp430-elf-g++" ]; then
  echo "downloading msp430-gcc 9.3.1.11 into $TI ..."
  curl -sSfL -o "$TI/msp430-gcc-9.3.1.11_linux64.tar.bz2" "$URL/msp430-gcc-9.3.1.11_linux64.tar.bz2"
  tar xjf "$TI/msp430-gcc-9.3.1.11_linux64.tar.bz2" -C "$TI"
fi
if [ ! -f "$INC/msp430fr5994.h" ]; then
  echo "downloading the MSP430 device headers into $TI ..."
  curl -sSfL -o "$TI/msp430-gcc-support-files-1.212.zip" "$URL/msp430-gcc-support-files-1.212.zip"
  unzip -q -o "$TI/msp430-gcc-support-files-1.212.zip" -d "$TI"
fi
FLAGS=(-mmcu=msp430fr5994 -O2 -fno-exceptions -fno-rtti -I"$INC" -L"$INC" -x c++)
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "toolchain check: rebuilding rev 2 (git e9fa1e9^) ..."
git -C "$REPO" show e9fa1e9^:firmware/MspTRX/MspTRX.ino > "$TMP/rev2.ino"
"$GCC/msp430-elf-g++" "${FLAGS[@]}" "$TMP/rev2.ino" -o "$TMP/rev2.elf"
"$GCC/msp430-elf-objcopy" -O ihex "$TMP/rev2.elf" "$TMP/rev2.hex"
if cmp -s "$TMP/rev2.hex" "$HERE/build/MspTRX.hex"; then
  echo "  rev 2 rebuilt IDENTICAL to build/MspTRX.hex - toolchain ok"
else
  echo "  ** rev 2 rebuild differs from build/MspTRX.hex: not building rev 4 (compiler or flags differ) **"
  exit 1
fi

echo "building rev 4 ..."
grep -q 'rev=4' "$HERE/MspTRX.ino" || { echo "  ** MspTRX.ino is not rev 4 **"; exit 1; }
"$GCC/msp430-elf-g++" "${FLAGS[@]}" "$HERE/MspTRX.ino" -o "$HERE/build/MspTRX_rev4.elf"
"$GCC/msp430-elf-objcopy" -O ihex "$HERE/build/MspTRX_rev4.elf" "$HERE/build/MspTRX_rev4.hex"
"$GCC/msp430-elf-size" "$HERE/build/MspTRX_rev4.elf"
echo
echo "built firmware/MspTRX/build/MspTRX_rev4.hex. To flash (LaunchPad on USB, nothing else using the board):"
echo "  cd ~/ti/MSPFlasher_1.3.20 && LD_LIBRARY_PATH=. ./MSP430Flasher -n MSP430FR5994 -w $HERE/build/MspTRX_rev4.hex -v -e ERASE_MAIN -z [VCC]"
echo "then check:  python msp_tx.py status   (the line must say rev=4 and duty=0)"
echo "back to rev 2 at any time: the same command with build/MspTRX.hex"
