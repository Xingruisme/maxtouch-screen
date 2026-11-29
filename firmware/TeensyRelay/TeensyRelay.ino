/*
  TeensyRelay (2026-11-27) - the Teensy 4.0 of "ASK Transceiver Wiring" (rev. MSP430 + Teensy serial relay): it only
  passes bytes between the laptop (USB serial) and the MSP-EXP430FR5994 running firmware/MspTRX.

    Teensy pin 1 (TX1) -> LaunchPad P6.1 (RX)      Teensy pin 0 (RX1) <- LaunchPad P6.0 (TX)      GND - GND
    (3.3 V logic on both sides; never join the two 3.3 V pins)

  115200 baud to the MSP430, the same as in MspTRX.ino (UART_BAUD). The USB side has no baud rate.
  Nothing else on this Teensy is used: no AD9833, no ADG729, no A0. It replaces TeensyTRX ask2 on this board; flash
  that firmware back to use the Teensy with the AD9833 circuit again.

  Host -> MSP430: a schedule upload is tens of kB sent at once. The bytes are taken from USB only as fast as the
  UART sends them (USB holds the rest back by itself), so nothing is dropped and the other direction never waits.
  MSP430 -> host: 4 kB receive buffer, written to USB as it comes.

  Lines that start with '~' are for the relay itself and are not passed on:
    ~id      -> "# relay TeensyRelay 1 baud=115200 to_msp=<bytes> from_msp=<bytes> dropped=<bytes from the MSP430 that USB did not take>"
  (so a tool can tell 'the relay answers but the MSP430 does not' from 'nothing answers').
*/
const uint32_t BAUD = 115200;
static uint8_t rxmem[4096], txmem[1024];
static uint32_t to_msp = 0, from_msp = 0, dropped = 0;
static bool line_start = true, local = false;
static char cmd[16]; static uint8_t ncmd = 0;

void setup() {
  Serial.begin(0);
  Serial1.addMemoryForRead(rxmem, sizeof(rxmem));
  Serial1.addMemoryForWrite(txmem, sizeof(txmem));
  Serial1.begin(BAUD);
}

static void relayCommand() {
  cmd[ncmd] = 0;
  if (!strcmp(cmd, "~id"))
    Serial.printf("# relay TeensyRelay 1 baud=%lu to_msp=%lu from_msp=%lu dropped=%lu\n", (unsigned long)BAUD,
                  (unsigned long)to_msp, (unsigned long)from_msp, (unsigned long)dropped);
  else
    Serial.printf("# relay: unknown command %s (~id)\n", cmd);
}

void loop() {
  // laptop -> MSP430, only what the UART buffer takes now
  while (Serial.available() && Serial1.availableForWrite() > 0) {
    char c = Serial.read();
    if (line_start && c == '~') local = true;
    if (local) {
      if (c == '\n' || c == '\r') { relayCommand(); local = false; ncmd = 0; line_start = true; }
      else if (ncmd < sizeof(cmd) - 1) cmd[ncmd++] = c;
      continue;
    }
    line_start = (c == '\n' || c == '\r');
    Serial1.write(c);
    to_msp++;
  }
  // MSP430 -> laptop
  int n = Serial1.available();
  if (n > 0) {
    static uint8_t buf[512];
    if (n > (int)sizeof(buf)) n = sizeof(buf);
    n = Serial1.readBytes((char *)buf, n);
    from_msp += n;
    size_t w = Serial.write(buf, n);
    if (w != (size_t)n) dropped += n - w;
  }
}
