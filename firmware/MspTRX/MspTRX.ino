/*
  MspTRX msp1 (2026-11-27) - transmitter firmware for the MSP-EXP430FR5994 board of "ASK Transceiver Wiring"
  (rev. MSP430 + Teensy serial relay, 2026-11-26): no AD9833, the carrier is the timer output P1.3 (TA1.2), the level
  is one I2C byte to the ADG729 (R1 820 Ohm / R2 1.4 k / R3 2.8 k / VREF on 1A-4A), a Teensy 4.0 relays the serial
  link (firmware/TeensyRelay). It sends OOK, 2-ASK, 4-ASK and FSK for the BER tests.

  It speaks the SCHEDULE PROTOCOL OF TeensyTRX ask2 (firmware/TeensyTRX_ask2), so the host sends the same frames and
  the same schedule words as before:
    sclr / sseg <step_us> <reps> <n> / sw <w1> <w2> ... / sinfo / sgo [delay_ms] / sstat / off / cw <hz> / amp <0-3>
    schedule word: bits 0-27 = frequency as the AD9833 word f x 2^28 / 25 MHz, bits 28-29 = level index, word 0 = no
    carrier at E+ (OOK 'off').  level index 0 -> byte 0x01 (1A, 820 Ohm, max)   2 -> 0x04 (3A, 2.8 k, min)
                                level index 1 -> byte 0x02 (2A, 1.4 k, mid)     3 -> 0x08 (4A, VREF, zero)
  A step with the frequency that is already running (or word 0) is ONE I2C write (OOK / 2-ASK / 4-ASK: the carrier is
  continuous from symbol to symbol); a step with another frequency (FSK) rewrites the timer period - no gap, the
  timer simply goes on with the new period. Start: switch on 0x08 (VREF), carrier on, then the steps; end: 0x08,
  carrier off (P1.3 high-impedance), idle byte (0x00 = every switch open) - the order of the wiring page.

  What is different from the Teensy + AD9833:
   1) The carrier is 16 MHz / N (N a whole number): 158.4 / 160.0 / 161.6 / ... / 168.4 kHz, not any frequency. A
      frequency word is turned into the nearest N. The 16 MHz clock is the chip's RC oscillator (a few % off, no
      trim register), so it is MEASURED against the board's 32.768 kHz crystal at boot and on 'clk', and N is chosen
      from the measured value: the carrier is then within +-0.5 / N (0.3 % at 160 kHz) of what was asked for, and
      'clk' / 'cw' / 'sstat' tell the real frequency.
   2) Symbol timing does NOT come from that RC clock: the step timer runs on the 32.768 kHz crystal (ACLK). Step k
      starts at floor(k x step_us x 32768 / 1e6) crystal ticks after the start - exact on average, each edge at most
      30.5 us late, nothing accumulates. (A 1 % clock error would be one whole symbol after 100 symbols.)
   3) No A0 stream (mono), no DBPSK (psk), no sine. Instead: cap [n] = n samples of the receive pin P3.0 (A12), each
      with the carrier phase (timer count) it was taken at - an equivalent-time picture of the carrier at E+, which
      the host uses to measure the four levels ('levels').
   4) Schedule memory: 4096 steps as before when the schedule holds at most 16 different words (every BER schedule:
      2-4), 2048 steps with up to 128 different words (frequency sweeps).
   5) Two serial ports, the same commands on both, the answer goes to the port the command came from:
      port 0 = eUSCI_A3, P6.1 (RX) / P6.0 (TX) = the Teensy relay;  port 1 = eUSCI_A0, P2.1 / P2.0 = the LaunchPad's
      own USB serial ("MSP Application UART"). Both 115200 baud, set from the measured clock.
  Fail-safe (as TeensyTRX rev 2): watchdog 1 s (crystal) - a hang resets the chip, the reset opens every switch and
  releases P1.3; a cw is switched off after cw_hold seconds without a byte from the host (default 60).

  Commands (one line each; unknown lines are ignored, e.g. "ka" as a keep-alive):
    ?                      first line "MspTRX msp1 - ..." (the tools look for it)
    clk                    measure the clock again (only while nothing is sent) -> "# clk smclk=<Hz> ..."
    cw <hz>   off          continuous carrier at level 'amp' / everything off
    amp <0-3>              level index for cw
    sclr  sseg  sw  sinfo  sgo [delay_ms]  sstop  sstat      the schedule, see above
    ook  <hz> <baud> <hex|prbs> [nbits]          now, after 1 s: bit 1 = max, bit 0 = no carrier
    ask2 <hz> <baud> <hex|prbs> [nbits]          bit 1 = max, bit 0 = level index asklo (default 2 = min)
    ask4 <hz> <baud> <hex|prbs> [nbits]          bit pairs 11 / 10 / 00 / 01 = max / mid / min / zero
    fsk  <hz1> <hz0> <baud> <hex|prbs> [nbits]   bit 1 = hz1, bit 0 = hz0, both at max
                           hex = data bits, first bit first (at most 64 hex digits); prbs = PRBS9, seed all ones
    asklo <1-3>   idle open|load   adg [hex byte]   i2c   dry 0|1 (rehearsal: P1.3 stays released, levels -> 0x00)
    cap [n]                n (16-512, default 256) samples of A12 with their carrier phase; clears the schedule
    fs   fs hold <s>   fs hang     fail-safe status / cw hold time / test: stop the main loop (the watchdog resets)
    wave, psk, mono, pb*   answered so that an old tool gets a clear refusal

  REV 4 (2026-12-03): CARRIER DUTY CYCLE, for amplitude sweeps between the four switch levels. NOT RUN ON HARDWARE YET
  (PC simulation only). Nothing changes for a tool that does not use it: the default is the 50 % of rev 2 / 3, and
  msp_tx.MspTX.configure sets 'duty 0' at every tool start.
    duty [ticks]    high time of the square wave in SMCLK ticks (1 .. N-1), 0 = half the period (default). Applies at
                    once to a running carrier and to every carrier started later (cw and schedules) until 'duty 0'.
                    The 1st harmonic (the carrier) scales as sin(pi x ticks / N): N = 100 (160 kHz): 1 tick = -30 dB,
                    2 = -24, 5 = -16, 10 = -10, 25 = -3, 50 = 0 dB. -> "# duty t=<ticks> n=<N> high=<ticks used>"
    gate 0|1        during cw only: 1 takes the carrier off the pin (P1.3 high-impedance, the timer runs on, the
                    switch stays where it is) - the gaps of a host-timed amplitude sweep; 0 puts it back at once.
  REV 3 (2026-11-29): TOUCH LISTENER 'td' - receive only, for the touch-triggered link. NOT RUN ON HARDWARE YET
  (compiled, PC simulation, and its arithmetic checked sample by sample against msp_touch_rx.py's model).
    td on [f0_hz]   listen for the tablet's drive signal (default 70600 Hz) at the receive pin A12; nothing is driven:
                    P1.3 and the level switch stay as they are in idle. Refused while anything is sent.
    td off          stop listening.   td   status.   ANY other command (except ka) stops the listener first, so every
                    BER command behaves exactly as in rev 2.
    td m <3|5|7>   td piece <groups 1-8> <pieces 1-250>   td thr <on> <off>   td deb <on> <off>   td hold <blocks>
    td rep <0|1>    parameters (only while not listening); defaults in the td_* variables below.
  How: timer TA1 (the carrier timer, free while nothing is sent) paces the ADC at fs = 4 x f0 / m (m = 3: 94 kHz, one
  sample per ~170 CPU cycles), so the drive signal - and its odd harmonics - fold onto fs / 4, where a quadrature
  detector needs no multiplication: I += x0 - x2, Q += x1 - x3. A PIECE is 'groups' x 4 samples (6 x 4 = 0.25 ms,
  +-2 kHz wide, as the Teensy detector's 250-sample pieces); a BLOCK is 'pieces' pieces (39 = 9.9 ms) and its
  energy is the sum of I^2 + Q^2 over them (32 bits, saturating). Per block one line "e<cc><eeeeeeee><s>" (cc = block
  count, 8 hex digits energy, s = 0 start-up / 1 no touch / 2 touch) goes to the port that started the listener,
  sent byte by byte between samples. On-chip detector (integers; the rules of touch_detector.py in ratio form):
  level = median of the last 3 blocks; baseline = mean level of the first 128 blocks, then moved by 1/64 of itself
  per block towards levels below the OFF line while not touched; TOUCH after 'deb on' blocks above on/4 x baseline
  (16 = x4 = 6 dB), RELEASE after 'deb off' blocks below off/4 x baseline (8 = x2 = 3 dB), HOLD when a touch has
  lasted 'hold' blocks (100 = 1 s, the long press that is to start a transmission). Events are REPORTED ONLY
  ("# td touch|hold|release b=<block> e=<level> base=<baseline>"): this revision never starts a transmission by
  itself. 'td' shows late= (samples whose timer tick had already passed: the loop is too slow - use td m 5).
  No anti-alias filter: anything near an odd multiple of fs / 4 folds in too (2026-11-18 hover recordings: 50 ms
  bursts near 167 kHz); short ones cannot make a HOLD.

  Pins (wiring page): P1.3 carrier | P7.0 SDA, P7.1 SCL (ADG729, 0x44-0x47 found at boot) | P3.0 = A12 receive |
  P6.1 <- Teensy 1 (TX1), P6.0 -> Teensy 0 (RX1) | PJ.4 / PJ.5 = the LaunchPad's 32.768 kHz crystal.
  Timers: TA0 = crystal clock (steps: CCR0 interrupt; clock measurement: CCR1), TA1 = carrier (SMCLK, up mode).

  Build: Energia (board "MSP-EXP430FR5994LP"; the sketch does not use Serial / Wire / millis - it sets the clock, the
  watchdog, both UARTs and the I2C itself) or msp430-elf-gcc / CCS as plain C++ (main() is at the end).
  2026-11-28: ADG729 wired by the user - found at 0x44 by hand and through the eUSCI. Writes failed at 400 kHz and
  work at 100 kHz (see I2C_HZ; 'adg' prints where a failed write stopped, 'i2c hz <n>' / 'i2c pull 0|1' change the bus
  at run time). The I2C master sequence is thereby proven; carrier, ADC and timed steps are not yet.
  2026-11-28 (evening): 'offmode 1' - in a schedule's word-0 steps the carrier is also taken off the pin (P1.3
  high-impedance; the timer runs on). For SWEEPS: with the default (offmode 0, the wiring page's order for OOK / ASK)
  an 'off' step leaves about -36 dB of carrier at E+, and the OnePlus Pad's map kept running in the off blocks of
  the first sweeps. The host tools set it (msp_tx.MspTX.offmode); every tool start puts it back to 0.
  2026-11-28 (later): after 20 s or more without a transfer, the first transfer is not acknowledged (address NACK,
  6 of 6 pauses of 20-45 s; never after 2-5 s); a bus recovery (i2c_recover) and a second attempt then work, 6 of 6.
  i2c_write / i2c_read do this by themselves now; 'adg' shows i2c_rec = how often. The cause on the board is not
  known (to check: ADG729 VIN on 3V3, not 5V). The same day A12 read near 0 V with the carrier off (mean 238 of
  4095; 2159 the day before): the 1 MOhm from the receive node to 3.3 V looks disconnected.
  FIRST RUN ON THE BOARD 2026-11-27 20:53 (flashed with TI MSP Flasher: MSP430Flasher -n MSP430FR5994 -w build/MspTRX.hex
  -v -e ERASE_MAIN -z [VCC]): both UARTs, the relay path, the crystal and the clock measurement work (16.033 MHz).
  The ADG729 did not answer: the 'i2c' diagnosis (rev 2, same evening) shows both bus lines floating - no pull-up to
  3.3 V reaches P7.0 / P7.1, i.e. the ADG729 board is not wired to them or has no supply. Since rev 2 a floating
  line counts as "not found" (rev 1's eUSCI scan reported answers at random on a floating bus). The I2C master
  sequence, the carrier output, the ADC and the timed steps are therefore STILL UNPROVEN on the real chip.
  build/MspTRX_rev1.hex = the first build. Before 2026-11-27 this was the state:
  NOT RUN ON HARDWARE YET (2026-11-27): compiled for the FR5994 (msp430-elf-gcc 9.3.1, build/) and run as a PC
  simulation (sim/test_sim.py: every step of real OOK / 2-ASK / 4-ASK / FSK schedules on its tick) only. The pin
  function selects (P1.3 TA1.2, P6.0/6.1 eUSCI_A3, P7.0/7.1 eUSCI_B2, P2.0/2.1 eUSCI_A0, P3.0 A12, PJ.4 LFXIN), the
  reset codes and the 16 MHz setting were checked against the MSP430FR5994 data sheet; the register sequences of the
  I2C master, the UART, the ADC and the clock measurement are written from the family user's guide and are what a
  first power-up has to show (python msp_tx.py id / clk / selftest, then msp_trx_ber.py levels).
*/
#ifndef HOST_SIM
#include <msp430.h>
#endif
#include <stdint.h>
#include <string.h>

#define FW_TAG      "msp1"
#define SMCLK_NOM   16000000UL
#define UART_BAUD   115200UL
#define I2C_HZ      100000UL            /* 2026-11-28: at 400 kHz (as the Teensy drove this ADG729 board) the real board
                                           acknowledged 0 of 12 writes (bus busy / address not acknowledged - the
                                           board's 10 k pull-ups and the breadboard wires are too slow for it); at
                                           100 kHz 12 of 12, read back correctly. One write = 0.2 ms. */
#define MAXW        4096
#define STEPBUF     2048                /* bytes: 4096 steps x 4 bit, or 2048 x 8 bit */
#define MAXSEG      16
#define MAXPAL      128
#define N_MIN       8                   /* carrier period [SMCLK ticks]: 2 MHz ... */
#define N_MAX       16383               /* ... 977 Hz (14 bits of a palette entry) */
#define STEP_US_MIN 500UL
#define STEP_US_MAX 8000000UL           /* step_us x 512 must fit 32 bits */
#define RXQ         128
#define LINEMAX     96
#define NPORT       2
#define CAP_MAX     (STEPBUF / 4)

#define ADG_OPEN 0x00
#define ADG_L0   0x08
#define ADG_LOAD 0x01
static const uint8_t ADG_LVL[4] = {0x01, 0x02, 0x04, 0x08};

/* ------------------------------------------------------------------ state */
static uint32_t smclk_hz = SMCLK_NOM;   /* measured */
static uint8_t  clk_ok = 0, lfxt_ok = 0;
static uint8_t  boot_cause = 0;         /* 0 power, 1 wdog, 2 user (reset pin), 3 soft, 4 other */

static volatile uint8_t  rxq[NPORT][RXQ];
static volatile uint8_t  rx_w[NPORT], rx_r[NPORT];
static volatile uint16_t rx_lost = 0;
static char     line[NPORT][LINEMAX];
static uint8_t  ln[NPORT], over[NPORT], sw_mode[NPORT], sw_have[NPORT];
static uint32_t sw_num[NPORT];
static uint8_t  out_port = 0;

struct Seg { uint16_t i0, n, want, r; uint32_t step_us, reps, q; };
static struct Seg segs[MAXSEG];
static uint8_t  nseg = 0;
static uint16_t steps16[STEPBUF / 2];   /* the step store (bytes); cap borrows it as 16-bit words */
#define steps ((uint8_t *)steps16)
static uint8_t  wide = 0;               /* 0 = 4 bits per step, 1 = 8 bits */
static uint16_t pal[MAXPAL];            /* 0 = no carrier at E+; else bits 0-13 = N, bits 14-15 = level index */
static uint8_t  npal = 0;
static uint16_t nw = 0;
static uint32_t wsum = 0;               /* sum of the words as sent (sinfo checksum) */
static uint8_t  sched_bad = 0;          /* 1 = a frequency out of range, 2 = a word could not be stored */
static uint32_t c_w[4]; static uint16_t c_e[4]; static uint8_t c_i = 0;   /* word -> entry, the last four */

enum { S_IDLE, S_ARMED, S_RUN, S_DONE, S_STOP };
static volatile uint8_t sw_state = S_IDLE;
static uint8_t  es, eend;
static uint32_t er;
static uint16_t ei, acc;
static uint32_t next_tick, wake_tick;   /* crystal ticks; wake_tick = the compare that is armed */
static volatile uint32_t ev_done = 0, late_n = 0;
static volatile uint16_t late_max = 0;
static uint16_t cur_n = 0;              /* carrier period now (0 = carrier stopped) */
static uint8_t  cw_on = 0, cw_amp = 0, ask_lo = 2, dry = 0;
static uint8_t  adg_addr = 0x44, adg_found = 0, adg_idle = ADG_OPEN;
static uint8_t  adg_bus = 3;            /* i2c_lines() at the last search */
static uint8_t  off_mode = 0;           /* 'offmode 1' (sweeps, 2026-11-28): a word-0 step also takes the carrier OFF
                                           THE PIN (P1.3 high-impedance, timer running on) - a true off. 0 (default,
                                           OOK / ASK frames): only the switch goes to VREF, about -36 dB stays at E+ */
static uint8_t  gated = 0;              /* the pin is off in this way right now */
static uint16_t duty_t = 0;             /* rev 4 'duty': high time of the carrier [SMCLK ticks], 0 = half the period */
static uint16_t duty_high(uint16_t n) { return (duty_t && n > 1) ? (duty_t < n ? duty_t : (uint16_t)(n - 1)) : (uint16_t)(n >> 1); }
static uint8_t  i2c_why = 0;            /* where the last failed write stopped: 1 bus busy, 2 no START, 3 address not
                                           acknowledged, 4 time-out waiting for the byte to leave, 5 STOP never came,
                                           6 byte not acknowledged */
static uint16_t i2c_ifg = 0, i2c_stat = 0;   /* UCB2IFG / UCB2STATW at that moment */
static uint8_t  i2c_pins = 3;           /* the two lines at that moment (bit 0 SDA, bit 1 SCL; 3 = both high) */
static uint16_t i2c_rec = 0;            /* failed attempts that were followed by a bus recovery (i2c_recover) */
static uint32_t i2c_hz = I2C_HZ; static uint8_t i2c_pull = 0;   /* 'i2c hz <n>', 'i2c pull 0|1' (diagnosis) */
static volatile uint8_t  cur_adg = 0xFF;
static volatile uint32_t adg_err = 0, adg_n = 0;

/* touch listener (rev 3): see the header. Parameters first (commands 'td ...'), then the running state. */
#define TD_TXQ 64
static uint32_t td_f0 = 70600UL;        /* drive frequency looked for [Hz] */
static uint8_t  td_m = 3;               /* fs = 4 x f0 / m */
static uint8_t  td_quads = 6;           /* 4-sample groups per piece */
static uint8_t  td_pieces = 39;         /* pieces per block */
static uint8_t  td_onq = 16, td_offq = 8;        /* TOUCH above onq / 4 x baseline, RELEASE below offq / 4 x baseline */
static uint8_t  td_onb = 2, td_offb = 20;        /* blocks in a row for TOUCH / RELEASE */
static uint16_t td_holdb = 100;         /* blocks of touch for HOLD */
static uint8_t  td_rep = 1;             /* 1 = a line per block, 0 = events only */
static uint8_t  td_on = 0, td_port = 0, td_state = 0, td_cnt = 0, td_wn = 0;
static uint16_t td_p = 0, td_held = 0;  /* sample period [SMCLK ticks] */
static uint32_t td_w[3], td_base = 0, td_blocks = 0, td_late = 0, td_sat = 0, td_drop = 0, td_adcto = 0;
static uint64_t td_acc = 0;
static uint8_t  tq[TD_TXQ]; static uint8_t tq_w = 0, tq_r = 0;
#define TD_INIT 128                     /* start-up blocks (baseline = their mean level) */

static uint16_t up2s = 0, host2s = 0;   /* 2 s units of the crystal timer */
static uint16_t cw_hold2s = 30;
static uint16_t fs_trips = 0;
#ifdef HOST_SIM
#define NOINIT
#define SIM_MARK(what, v) logev(what, (unsigned)(v))      /* the simulation's event log */
#else
#define NOINIT __attribute__((section(".noinit")))
#define SIM_MARK(what, v)
#endif
static uint16_t ni_magic NOINIT, ni_wdog NOINIT, ni_stage NOINIT;   /* survive a watchdog reset */
static char     ni_cmd[4] NOINIT;
static uint16_t boot_stage = 0; static char boot_cmd[4] = {'.', '.', '.', '.'};
static uint32_t ask_step = 0; static uint16_t ask_nsym = 0;

/* ------------------------------------------------------------------ hardware layer */
#ifdef HOST_SIM
/* the PC simulation supplies these (firmware/MspTRX/sim/sim_hal.h, included on the compiler command line) */
#else
static void hw_wdt_feed(void) { WDTCTL = WDTPW | WDTSSEL__ACLK | WDTCNTCL | WDTIS_4; }   /* 32768 / 32.768 kHz = 1 s */
static void irq_off(void) { __disable_interrupt(); }
static void irq_on(void)  { __enable_interrupt(); }

static void uart_putc(uint8_t port, char c) {
  if (port == 0) { while (!(UCA3IFG & UCTXIFG)) {} UCA3TXBUF = (uint8_t)c; }
  else           { while (!(UCA0IFG & UCTXIFG)) {} UCA0TXBUF = (uint8_t)c; }
}

/* the crystal timer is asynchronous to the CPU clock: read it until two readings agree */
static uint16_t tick16(void) { uint16_t a, b; do { a = TA0R; b = TA0R; } while (a != b); return a; }
static uint8_t  tick_overflow(void) { if (TA0CTL & TAIFG) { TA0CTL &= ~TAIFG; return 1; } return 0; }
static void     step_irq(uint8_t on) { if (on) TA0CCTL0 |= CCIE; else TA0CCTL0 &= ~CCIE; }
static void     step_clear(void) { TA0CCTL0 &= ~CCIFG; }
static void     step_at(uint16_t t) { TA0CCR0 = t; }
static uint8_t  step_pending(void) { return (TA0CCTL0 & CCIFG) != 0; }
static void     step_force(void) { TA0CCTL0 |= CCIFG; }

/* carrier on P1.3 = TA1.2, reset/set: high for the first N / 2 ticks of each period (N odd: 0.5 tick short of 50 %);
   rev 4: high for duty_high(N) ticks ('duty') */
static void carrier_period(uint16_t n) { TA1CCR0 = n - 1; TA1CCR2 = duty_high(n); }
static void carrier_duty(uint16_t n) { TA1CCR2 = duty_high(n); }   /* running carrier: the next period has it */
static void carrier_start(uint16_t n) {
  TA1CTL = MC__STOP;
  carrier_period(n);
  TA1CCTL2 = OUTMOD_7;
  TA1CTL = TASSEL__SMCLK | MC__UP | TACLR;
  if (!dry) { P1SEL1 &= ~BIT3; P1DIR |= BIT3; P1SEL0 |= BIT3; }    /* P1.3 = TA1.2: DIR 1, SEL1 0, SEL0 1 */
}
static void carrier_stop(uint8_t drive_low) {
  P1SEL0 &= ~BIT3;                               /* back to GPIO ... */
  if (drive_low && !dry) { P1OUT &= ~BIT3; P1DIR |= BIT3; }        /* 'idle load': R1 to GND as the receive load */
  else P1DIR &= ~BIT3;                           /* ... as an input: high-impedance */
  TA1CTL = MC__STOP;
}
static void carrier_gate(uint8_t off) {          /* the pin only; the timer runs on, so the carrier comes back at once */
  if (off) { P1SEL0 &= ~BIT3; P1DIR &= ~BIT3; }
  else if (!dry) { P1SEL1 &= ~BIT3; P1DIR |= BIT3; P1SEL0 |= BIT3; }
}

/* ---- ADG729 on eUSCI_B2 (P7.0 SDA, P7.1 SCL), polled, every wait with a time-out */
#define I2C_TO 6000u
static uint8_t i2c_flag(uint16_t mask) {         /* 1 = flag came, 0 = not acknowledged / time-out */
  uint16_t to = I2C_TO;
  while (to--) { uint16_t f = UCB2IFG; if (f & UCNACKIFG) return 0; if (f & mask) return 1; }
  return 0;
}
static void i2c_stop(void) { uint16_t to = I2C_TO; UCB2CTLW0 |= UCTXSTP; while ((UCB2CTLW0 & UCTXSTP) && to--) {} }
static void i2c_setup(uint32_t hz, uint8_t pull) {   /* pull 1 = the port's own pull-ups (~35 k) on both lines as well */
  uint32_t d = (smclk_hz + hz / 2) / hz;
  UCB2CTLW0 = UCSWRST;
  UCB2CTLW0 = UCSWRST | UCMODE_3 | UCMST | UCSYNC | UCSSEL__SMCLK;
  UCB2BRW = (uint16_t)(d < 4 ? 4 : d);
  P7DIR &= ~(BIT0 | BIT1);
  if (pull) { P7OUT |= BIT0 | BIT1; P7REN |= BIT0 | BIT1; } else { P7REN &= ~(BIT0 | BIT1); P7OUT &= ~(BIT0 | BIT1); }
  P7SEL1 &= ~(BIT0 | BIT1); P7SEL0 |= BIT0 | BIT1;
  UCB2CTLW0 &= ~UCSWRST;
}
static void i2c_init(void) { i2c_setup(i2c_hz, i2c_pull); }
static uint8_t i2c_lines(void) {                 /* bit 0 = SDA, bit 1 = SCL held HIGH from outside (against the port's
                                                    pull-down); 3 = both, as a wired and powered ADG729 board gives */
  uint8_t v;
  UCB2CTLW0 = UCSWRST;
  P7SEL0 &= ~(BIT0 | BIT1); P7SEL1 &= ~(BIT0 | BIT1); P7DIR &= ~(BIT0 | BIT1);
  P7OUT &= ~(BIT0 | BIT1); P7REN |= BIT0 | BIT1;
  __delay_cycles(3200);                          /* 0.2 ms */
  v = P7IN & (BIT0 | BIT1);
  i2c_init();
  return v;
}
/* 2026-11-28: on the real board the first transfer after some seconds without one fails now and then (address not
   acknowledged), and so does the next; the third works. So a failed transfer is followed by a bus recovery - the
   eUSCI held in reset, nine clock pulses and a STOP made by hand on the port pins (lets a slave that is in the middle
   of a byte finish it), eUSCI started again - and repeated, up to three attempts in all. 0.3 ms per recovery. */
static void i2c_recover(void) {
  uint8_t i;
  UCB2CTLW0 = UCSWRST;
  P7SEL0 &= ~(BIT0 | BIT1); P7SEL1 &= ~(BIT0 | BIT1); P7REN &= ~(BIT0 | BIT1); P7OUT &= ~(BIT0 | BIT1);
  P7DIR &= ~(BIT0 | BIT1);                                         /* both lines let go */
  for (i = 0; i < 9; i++) { P7DIR |= BIT1; __delay_cycles(240); P7DIR &= ~BIT1; __delay_cycles(240); }
  P7DIR |= BIT1; __delay_cycles(240); P7DIR |= BIT0; __delay_cycles(240);       /* STOP: SDA rises while SCL is high */
  P7DIR &= ~BIT1; __delay_cycles(240); P7DIR &= ~BIT0; __delay_cycles(240);
  i2c_init();
  i2c_rec++;
}
static uint8_t i2c_write1(uint8_t addr, uint8_t b) {
  uint16_t to = I2C_TO;
  while ((UCB2STATW & UCBBUSY) && to--) {}
#define I2C_FAIL(n) { i2c_why = (n); i2c_ifg = UCB2IFG; i2c_stat = UCB2STATW; i2c_pins = P7IN & (BIT0 | BIT1); }
  if (UCB2STATW & UCBBUSY) {                     /* bus stuck: start the eUSCI over and try once more */
    i2c_init(); to = I2C_TO;
    while ((UCB2STATW & UCBBUSY) && to--) {}
    if (UCB2STATW & UCBBUSY) { I2C_FAIL(1); return 0; }
  }
  UCB2I2CSA = addr;
  UCB2IFG &= ~(UCNACKIFG | UCTXIFG0);
  UCB2CTLW0 |= UCTR | UCTXSTT;                   /* START + address (write) */
  if (!i2c_flag(UCTXIFG0)) { I2C_FAIL(2); i2c_stop(); return 0; }
  UCB2TXBUF = b;
  if (!i2c_flag(UCTXIFG0)) { I2C_FAIL((UCB2IFG & UCNACKIFG) ? 3 : 4); i2c_stop(); return 0; }   /* byte in the shifter = address acknowledged */
  UCB2CTLW0 |= UCTXSTP;                          /* STOP after this byte's acknowledge */
  to = I2C_TO; while ((UCB2CTLW0 & UCTXSTP) && to--) {}
  if (UCB2CTLW0 & UCTXSTP) { I2C_FAIL(5); return 0; }
  if (UCB2IFG & UCNACKIFG) { I2C_FAIL(6); return 0; }
  return 1;
}
static uint8_t i2c_write(uint8_t addr, uint8_t b) {
  uint8_t k;
  for (k = 0; k < 3; k++) { if (i2c_write1(addr, b)) return 1; i2c_recover(); }
  return 0;
}
static uint8_t i2c_probe(uint8_t addr) {         /* address only */
  uint16_t to = I2C_TO;
  while ((UCB2STATW & UCBBUSY) && to--) {}
  UCB2I2CSA = addr;
  UCB2IFG &= ~UCNACKIFG;
  UCB2CTLW0 |= UCTR | UCTXSTT | UCTXSTP;
  to = I2C_TO;
  while ((UCB2CTLW0 & UCTXSTP) && to--) {}
  if (UCB2CTLW0 & UCTXSTP) { i2c_init(); return 0; }
  return (UCB2IFG & UCNACKIFG) ? 0 : 1;
}
static int16_t i2c_read1(uint8_t addr);
static int16_t i2c_read(uint8_t addr) {          /* one byte, -1 = no answer (after one recovery and a second try) */
  int16_t v = i2c_read1(addr);
  if (v < 0) { i2c_recover(); v = i2c_read1(addr); }
  return v;
}
static int16_t i2c_read1(uint8_t addr) {
  uint16_t to = I2C_TO; int16_t v = -1;
  while ((UCB2STATW & UCBBUSY) && to--) {}
  UCB2I2CSA = addr;
  UCB2IFG &= ~UCNACKIFG;
  UCB2CTLW0 &= ~UCTR;
  UCB2CTLW0 |= UCTXSTT;
  to = I2C_TO;
  while ((UCB2CTLW0 & UCTXSTT) && to--) {}
  UCB2CTLW0 |= UCTXSTP;                          /* one byte only */
  if (!(UCB2IFG & UCNACKIFG)) {
    to = I2C_TO;
    while (!(UCB2IFG & UCRXIFG0) && to--) {}
    if (UCB2IFG & UCRXIFG0) v = UCB2RXBUF;
  }
  to = I2C_TO;
  while ((UCB2CTLW0 & UCTXSTP) && to--) {}
  return v;
}

/* ---- the RC clock against the crystal: SMCLK cycles in 8 x 1024 crystal ticks (0.25 s). TA1 must be free. */
static uint8_t wait_cc1(void) { uint32_t to = 600000UL; while (!(TA0CCTL1 & CCIFG)) if (!--to) return 0; return 1; }
static uint32_t hw_measure_smclk(void) {
  uint32_t sum = 0; uint8_t i;
  TA1CTL = TASSEL__SMCLK | MC__CONTINUOUS | TACLR;
  for (i = 0; i < 8; i++) {
    uint16_t t = tick16() + 3, c0, c1; uint32_t cnt;
    TA0CCR1 = t; TA0CCTL1 = 0;
    if (!wait_cc1()) { sum = 0; break; }
    c0 = TA1R;
    TA0CCR1 = t + 1024; TA0CCTL1 = 0;
    if (!wait_cc1()) { sum = 0; break; }
    c1 = TA1R;
    cnt = (uint16_t)(c1 - c0);                   /* + a whole number of 65536: the one nearest the nominal 500000 */
    while (cnt + 32768UL < SMCLK_NOM / 32) cnt += 65536UL;
    sum += cnt;
    hw_wdt_feed();
  }
  TA1CTL = MC__STOP;
  return sum * 4;
}

/* ---- A12 samples with the carrier phase each was started at (software trigger; the timer count is read one
        instruction before the trigger, so the offset between count and sample is the same for every sample) */
static void hw_cap(uint16_t *buf, uint16_t n) {
  uint16_t k;
  for (k = 0; k < n; k++) {
    uint16_t j, ph, to = 20000;
    for (j = (k * 5) & 31; j; j--) __no_operation();               /* walk through the carrier period */
    __disable_interrupt();
    ph = TA1R;
    ADC12CTL0 |= ADC12SC;
    __enable_interrupt();
    while (!(ADC12IFGR0 & ADC12IFG0) && --to) {}
    buf[2 * k] = ph;
    buf[2 * k + 1] = to ? ADC12MEM0 : 0xFFFF;
  }
}

/* ---- touch listener: TA1 as the sample clock (up mode, period p ticks), the ADC started by hand on each tick.
        P1.3 is not touched (carrier_stop left it released or, with 'idle load', low). */
static void hw_td_start(uint16_t p) {
  TA1CTL = MC__STOP;
  TA1CCTL0 = 0; TA1CCR0 = p - 1;
  TA1CTL = TASSEL__SMCLK | MC__UP | TACLR;
}
static void hw_td_stop(void) { TA1CTL = MC__STOP; TA1CCTL0 = 0; }
static inline void hw_td_sync(void) { TA1CCTL0 &= ~CCIFG; }        /* a block starts on the next tick */
static inline uint8_t hw_td_trig(void) {                           /* wait for the tick, start a conversion; 1 = late */
  uint8_t late = (TA1CCTL0 & CCIFG) ? 1 : 0;
  while (!(TA1CCTL0 & CCIFG)) {}
  TA1CCTL0 &= ~CCIFG;
  ADC12CTL0 |= ADC12SC;
  return late;
}
static inline int16_t hw_td_read(void) {                           /* -1 = the conversion never finished */
  uint8_t to = 250;
  while (!(ADC12IFGR0 & ADC12IFG0) && --to) {}
  return to ? (int16_t)ADC12MEM0 : -1;
}
static inline uint8_t uart_try_putc(uint8_t port, char c) {        /* 1 = taken, 0 = the transmitter is busy */
  if (port == 0) { if (!(UCA3IFG & UCTXIFG)) return 0; UCA3TXBUF = (uint8_t)c; }
  else           { if (!(UCA0IFG & UCTXIFG)) return 0; UCA0TXBUF = (uint8_t)c; }
  return 1;
}
static inline void hw_td_block_end(void) {}

static void uart_setup(uint32_t f) {
  static const uint8_t BRS[8] = {0x00, 0x10, 0x44, 0x52, 0xAA, 0xB5, 0xDD, 0xF7};   /* k / 8 of a bit, k ones */
  uint32_t n8 = (f * 8 + UART_BAUD / 2) / UART_BAUD;               /* clock ticks per bit, in 1/8 */
  uint16_t ni = (uint16_t)(n8 >> 3);
  uint16_t mctl = UCOS16 | ((ni & 15) << 4) | ((uint16_t)BRS[n8 & 7] << 8);
  UCA3CTLW0 = UCSWRST; UCA3CTLW0 = UCSWRST | UCSSEL__SMCLK;
  UCA3BRW = ni >> 4; UCA3MCTLW = mctl;
  P6SEL1 &= ~(BIT0 | BIT1); P6SEL0 |= BIT0 | BIT1;                 /* P6.0 TXD, P6.1 RXD (eUSCI_A3) */
  P6OUT |= BIT1; P6REN |= BIT1;                                    /* pull-up: an unplugged relay must not look like data */
  UCA3CTLW0 &= ~UCSWRST; UCA3IE |= UCRXIE;
  UCA0CTLW0 = UCSWRST; UCA0CTLW0 = UCSWRST | UCSSEL__SMCLK;
  UCA0BRW = ni >> 4; UCA0MCTLW = mctl;
  P2SEL0 &= ~(BIT0 | BIT1); P2SEL1 |= BIT0 | BIT1;                 /* P2.0 TXD, P2.1 RXD (eUSCI_A0, LaunchPad USB) */
  UCA0CTLW0 &= ~UCSWRST; UCA0IE |= UCRXIE;
}

static void hw_init(void) {
  uint16_t iv, to;
  WDTCTL = WDTPW | WDTHOLD;                      /* (Energia's millis tick goes with it: not used here) */
  SFRIE1 &= ~WDTIE;
  boot_cause = 0;
  while ((iv = SYSRSTIV) != 0) {                 /* highest priority first; the read clears it */
    if (iv == 0x16 || iv == 0x18) boot_cause = 1;                  /* watchdog time-out / password */
    else if (iv == 0x04 && !boot_cause) boot_cause = 2;            /* RST pin */
    else if ((iv == 0x06 || iv == 0x14) && !boot_cause) boot_cause = 3;
    else if (iv != 0x02 && !boot_cause) boot_cause = 4;            /* 0x02 = brown-out = power-up */
  }
  P1SEL0 &= ~BIT3; P1SEL1 &= ~BIT3; P1DIR &= ~BIT3;                /* carrier pin released */
  PM5CTL0 &= ~LOCKLPM5;
  /* 16 MHz RC clock for MCLK / SMCLK (one FRAM wait state above 8 MHz), crystal for ACLK */
  FRCTL0 = FRCTLPW | NWAITS_1;
  PJSEL0 |= BIT4 | BIT5;                         /* LFXT pins */
  CSCTL0_H = CSKEY_H;
  CSCTL1 = DCOFSEL_0;
  CSCTL2 = SELA__LFXTCLK | SELS__DCOCLK | SELM__DCOCLK;
  CSCTL3 = DIVA__4 | DIVS__4 | DIVM__4;          /* dividers up while the frequency changes */
  CSCTL1 = DCOFSEL_4 | DCORSEL;                  /* 16 MHz */
  __delay_cycles(60);
  CSCTL3 = DIVA__1 | DIVS__1 | DIVM__1;
  CSCTL4 &= ~LFXTOFF;
  lfxt_ok = 0;
  for (to = 0; to < 3000 && !lfxt_ok; to++) {    /* crystal start-up: up to ~3 s */
    CSCTL5 &= ~(LFXTOFFG | HFXTOFFG);
    SFRIFG1 &= ~OFIFG;
    __delay_cycles(16000);
    if (!(CSCTL5 & LFXTOFFG)) lfxt_ok = 1;
  }
  CSCTL0_H = 0;
  TA0CTL = TASSEL__ACLK | MC__CONTINUOUS | TACLR;                  /* the crystal clock: 32768 ticks / s */
  TA0CCTL0 = 0; TA0CCTL1 = 0;
  smclk_hz = SMCLK_NOM; clk_ok = 0;
  if (lfxt_ok) {
    uint32_t f = hw_measure_smclk();
    if (f > SMCLK_NOM / 100 * 92 && f < SMCLK_NOM / 100 * 108) { smclk_hz = f; clk_ok = 1; }
  }
  uart_setup(smclk_hz);
  i2c_init();
  P3SEL0 |= BIT0; P3SEL1 |= BIT0;                /* P3.0 = A12, analog */
  ADC12CTL0 = ADC12SHT0_1 | ADC12ON;             /* 8 ADC clocks sample time (1.5-2 us); the value is the pin at its end */
  ADC12CTL1 = ADC12SHP;                          /* sample timer, software trigger, ADC clock = MODCLK */
  ADC12CTL2 = ADC12RES_2;                        /* 12 bit */
  ADC12MCTL0 = ADC12INCH_12;                     /* A12, reference AVCC */
  ADC12CTL0 |= ADC12ENC;
  __enable_interrupt();
}
#endif  /* !HOST_SIM */

/* ------------------------------------------------------------------ output */
static void pc(char c) { uart_putc(out_port, c); }
static void ps(const char *s) { while (*s) pc(*s++); }
static void pu(uint32_t v) { char b[11]; uint8_t i = 0; do { b[i++] = (char)('0' + v % 10); v /= 10; } while (v); while (i) pc(b[--i]); }
static void px(uint32_t v, uint8_t digits) { while (digits--) pc("0123456789abcdef"[(v >> (4 * digits)) & 15]); }
static void pkv(const char *k, uint32_t v) { ps(k); pu(v); }
static void phz(uint16_t n) {                    /* the carrier of period n [Hz, one decimal] */
  uint32_t h = n ? (smclk_hz * 10 + n / 2) / n : 0;
  pu(h / 10); pc('.'); pu(h % 10);
}

/* ------------------------------------------------------------------ level switch */
static uint8_t adg_write(uint8_t req) {
  uint8_t b = (dry && req != ADG_L0) ? ADG_OPEN : req;             /* rehearsal: no level resistor ever reaches DA */
  if (i2c_write(adg_addr, b)) { cur_adg = req; adg_n++; return 1; }
  adg_err++;
  return 0;
}
static void adg_set(uint8_t b) { if (b != cur_adg) adg_write(b); }  /* step interrupt: only when the byte changes */
static void adg_find(void) {
  uint8_t a;
  adg_found = 0;
  adg_bus = i2c_lines();
  if (adg_bus != 3) { adg_addr = 0x44; return; }  /* rev 2: a line that floats makes the eUSCI report answers at random */
  for (a = 0x44; a <= 0x47 && !adg_found; a++)
    if (i2c_probe(a) && !i2c_probe(0x23) && !i2c_probe(0x5A)) { adg_addr = a; adg_found = 1; }
  i2c_init();                                    /* 2026-11-28: the unanswered probes left the bus 'busy' for the next write */
}

/* ---- bus diagnosis (command 'i2c', rev 2, 2026-11-27: the ADG729 did not answer at the first power-up).
   1) the two lines read as plain port pins: as they are, with the port's pull-down, with its pull-up
        high against the pull-down = an outside pull-up holds the line (as it should: the ADG729 board's 10 k)
        low with pull-down, high with pull-up = the line floats: no wire to the ADG729 board, or the board has no supply
        low against the pull-up = held low: short to GND, or pull-ups going to an unpowered VIN
      and each line pulled low in turn while the other is read (low too = the two lines touch)
   2) an address scan done by hand on the port pins (about 10 kHz) - it does not use the eUSCI at all, so it tells a
      wiring fault from a fault in i2c_probe / i2c_write above - without and with the port's own pull-ups
   3) the eUSCI scan at 100 kHz with the port's pull-ups (the normal one, 400 kHz, follows in the command) */
#ifdef HOST_SIM
static void i2c_diag(void) {}
#else
#define BB_SDA BIT0
#define BB_SCL BIT1
static uint8_t bb_pull = 0;
static void bb_wait(void) { __delay_cycles(800); }                 /* 50 us */
static void bb_line(uint8_t m, uint8_t hi) {                      /* open drain by hand: drive low, or let go */
  if (hi) { P7DIR &= ~m; if (bb_pull) P7OUT |= m; } else { P7OUT &= ~m; P7DIR |= m; }
}
static uint8_t bb_probe(uint8_t addr) {                            /* START, address + write, read the acknowledge, STOP */
  uint8_t i, b = (uint8_t)(addr << 1), ack;
  bb_line(BB_SDA, 1); bb_line(BB_SCL, 1); bb_wait();
  bb_line(BB_SDA, 0); bb_wait(); bb_line(BB_SCL, 0); bb_wait();
  for (i = 0; i < 8; i++) {
    bb_line(BB_SDA, b & 0x80); b <<= 1; bb_wait(); bb_line(BB_SCL, 1); bb_wait(); bb_line(BB_SCL, 0); bb_wait();
  }
  bb_line(BB_SDA, 1); bb_wait(); bb_line(BB_SCL, 1); bb_wait();
  ack = (P7IN & BB_SDA) ? 0 : 1;
  bb_line(BB_SCL, 0); bb_wait();
  bb_line(BB_SDA, 0); bb_wait(); bb_line(BB_SCL, 1); bb_wait(); bb_line(BB_SDA, 1); bb_wait();
  return ack;
}
static void diag_pins(const char *k) { uint8_t v; bb_wait(); bb_wait(); v = P7IN; ps(k); pc((v & BB_SDA) ? '1' : '0'); pc((v & BB_SCL) ? '1' : '0'); }
static void i2c_diag(void) {
  uint8_t a, pass, n;
  UCB2CTLW0 = UCSWRST;
  P7SEL0 &= ~(BIT0 | BIT1); P7SEL1 &= ~(BIT0 | BIT1); P7DIR &= ~(BIT0 | BIT1);
  ps("# i2c pins (SDA P7.0, SCL P7.1; two digits = SDA SCL):");
  P7REN &= ~(BIT0 | BIT1); diag_pins(" as_is=");
  P7OUT &= ~(BIT0 | BIT1); P7REN |= BIT0 | BIT1; diag_pins(" pulldown=");
  P7OUT |= BIT0 | BIT1; diag_pins(" pullup=");
  P7REN &= ~(BIT0 | BIT1); P7OUT &= ~(BIT0 | BIT1);
  bb_pull = 1; P7REN |= BIT0 | BIT1; P7OUT |= BIT0 | BIT1;
  bb_line(BB_SDA, 0); diag_pins(" sda_low="); bb_line(BB_SDA, 1);
  bb_line(BB_SCL, 0); diag_pins(" scl_low="); bb_line(BB_SCL, 1);
  pc('\n');
  for (pass = 0; pass < 2; pass++) {
    bb_pull = pass;
    if (pass) { P7OUT |= BIT0 | BIT1; P7REN |= BIT0 | BIT1; } else { P7REN &= ~(BIT0 | BIT1); P7OUT &= ~(BIT0 | BIT1); }
    P7DIR &= ~(BIT0 | BIT1); bb_wait();
    ps(pass ? "# i2c by hand, port pull-ups on:" : "# i2c by hand, no port pull-ups:");
    for (a = 0x08, n = 0; a < 0x78; a++) { hw_wdt_feed(); if (bb_probe(a)) { n++; if (n <= 12) { ps(" 0x"); px(a, 2); } } }
    if (n > 12) { pkv(" ... answers at ", n); ps(" addresses (a line stuck low reads as 'answer')"); }
    if (!n) ps(" none");
    pc('\n');
  }
  bb_pull = 0;
  i2c_setup(100000UL, 1);
  ps("# i2c eUSCI 100 kHz, port pull-ups on:");
  for (a = 0x08, n = 0; a < 0x78; a++) { hw_wdt_feed(); if (i2c_probe(a)) { n++; if (n <= 12) { ps(" 0x"); px(a, 2); } } }
  if (!n) ps(" none");
  pc('\n');
  i2c_init();
}
#endif

/* ------------------------------------------------------------------ frequency words */
static uint32_t fword_mhz(uint32_t mhz) {        /* milli-Hz -> the AD9833-style word the host puts in a schedule */
  return (uint32_t)((((uint64_t)mhz << 28) + 12500000000ULL) / 25000000000ULL) & 0x0FFFFFFFUL;
}
static uint16_t n_of_word(uint32_t f) {          /* -> carrier period [SMCLK ticks] nearest to the word, 0 = out of range */
  uint64_t den = (uint64_t)f * 25000000ULL;
  uint64_t n = (((uint64_t)smclk_hz << 28) + (den >> 1)) / den;
  return (n < N_MIN || n > N_MAX) ? 0 : (uint16_t)n;
}
static uint16_t entry_of(uint32_t w) {           /* schedule word -> palette entry; 0xFFFF = frequency out of range */
  uint32_t f = w & 0x0FFFFFFFUL; uint16_t e; uint8_t k;
  if (!f) return 0;
  for (k = 0; k < 4; k++) if (c_w[k] == w) return c_e[k];
  e = n_of_word(f);
  e = e ? (uint16_t)(e | ((uint16_t)((w >> 28) & 3) << 14)) : 0xFFFF;
  c_w[c_i] = w; c_e[c_i] = e; c_i = (c_i + 1) & 3;
  return e;
}

/* ------------------------------------------------------------------ schedule store */
static uint8_t sweep_active(void) { return sw_state == S_ARMED || sw_state == S_RUN; }
static uint8_t step_get(uint16_t i) {
  if (wide) return steps[i];
  return (i & 1) ? (uint8_t)(steps[i >> 1] >> 4) : (uint8_t)(steps[i >> 1] & 0x0F);
}
static void step_put(uint16_t i, uint8_t v) {
  if (wide) { steps[i] = v; return; }
  if (i & 1) steps[i >> 1] = (uint8_t)((steps[i >> 1] & 0x0F) | (v << 4));
  else       steps[i >> 1] = (uint8_t)((steps[i >> 1] & 0xF0) | v);
}
static void sched_clear(void) {
  uint8_t k;
  nseg = 0; nw = 0; npal = 0; wide = 0; wsum = 0; sched_bad = 0; sw_state = S_IDLE;
  for (k = 0; k < 4; k++) c_w[k] = 0;
}
static uint8_t seg_open(uint32_t step_us, uint32_t reps, uint32_t n) {
  if (sweep_active() || nseg >= MAXSEG || step_us < STEP_US_MIN || step_us > STEP_US_MAX || reps == 0 || n == 0 ||
      (uint32_t)nw + n > MAXW) return 0;
  segs[nseg].i0 = nw; segs[nseg].n = 0; segs[nseg].want = (uint16_t)n; segs[nseg].step_us = step_us;
  segs[nseg].reps = reps;
  nseg++;
  return 1;
}
static void add_word(uint32_t w) {
  uint16_t e; uint8_t k;
  if (nseg == 0 || sweep_active()) return;
  if (segs[nseg - 1].n >= segs[nseg - 1].want || nw >= MAXW) return;
  w &= 0x3FFFFFFFUL;
  e = entry_of(w);
  if (e == 0xFFFF) { sched_bad |= 1; e = 0; }
  for (k = 0; k < npal; k++) if (pal[k] == e) break;
  if (k == npal) {
    if (npal >= MAXPAL || (npal == 16 && !wide && nw > STEPBUF)) { sched_bad |= 2; return; }
    if (npal == 16 && !wide) {                   /* the 17th different word: one byte per step from here on */
      uint16_t i;
      for (i = nw; i-- > 0;) steps[i] = step_get(i);               /* downwards: a byte never overwrites a nibble still to be read */
      wide = 1;
    }
    pal[npal++] = e;
  }
  if (wide && nw >= STEPBUF) { sched_bad |= 2; return; }
  step_put(nw, k);
  nw++; segs[nseg - 1].n++;
  wsum += w;
}

/* ------------------------------------------------------------------ the step interrupt (crystal timer, CCR0) */
static void arm_next(void) {                     /* interrupts off. Compares further than 1.5 s away go in 1 s hops */
  uint16_t now;
  wake_tick = (next_tick - wake_tick > 0xC000UL) ? wake_tick + 0x8000UL : next_tick;
  step_at((uint16_t)wake_tick);
  now = tick16();
  if ((uint16_t)(now - (uint16_t)wake_tick) < 0x4000 && !step_pending()) step_force();   /* already past: now */
}
static void apply_entry(uint16_t e) {
  uint16_t n = e & 0x3FFF;
  if (!e) {                                      /* no carrier at E+ (the timer keeps running) */
    adg_set(ADG_L0);
    if (off_mode && !gated) { carrier_gate(1); gated = 1; }        /* sweeps: and none on the pin either */
    return;
  }
  if (gated) { carrier_gate(0); gated = 0; }     /* DA is still on VREF: nothing reaches E+ while the pin comes back */
  if (n != cur_n) { carrier_period(n); cur_n = n; }                /* FSK: the next period already has the new length */
  adg_set(ADG_LVL[e >> 14]);
}
static void step_isr(void) {
  uint16_t lt;
  if (!sweep_active()) return;
  if (wake_tick != next_tick) { arm_next(); return; }              /* a hop on the way to a far compare */
  lt = (uint16_t)(tick16() - (uint16_t)wake_tick);
  if (lt > late_max) late_max = lt;
  if (lt > 3) late_n++;
  irq_on();                                      /* the serial receive interrupts may come in during the I2C write;
                                                    this handler cannot: its compare is not armed again until the end */
  if (!eend) {
    apply_entry(pal[step_get(segs[es].i0 + ei)]);
    SIM_MARK("step", ev_done);
    sw_state = S_RUN;
    ev_done++;
    next_tick += segs[es].q;
    acc += segs[es].r;
    if (acc >= 15625) { acc -= 15625; next_tick++; }
    if (++ei >= segs[es].n) { ei = 0; if (++er >= segs[es].reps) { er = 0; if (++es >= nseg) eend = 1; } }
    irq_off();
    arm_next();
  } else {
    SIM_MARK("end", ev_done);
    adg_set(ADG_L0);                             /* DA on VREF, then the carrier off, then the idle byte */
    carrier_stop(adg_idle == ADG_LOAD);
    cur_n = 0; gated = 0;
    adg_set(adg_idle);
    irq_off();
    sw_state = S_DONE;
    step_irq(0);
  }
}
#ifndef HOST_SIM
/* (__interrupt__, not interrupt: mspgcc's legacy header defines a macro of that name) */
__attribute__((__interrupt__(TIMER0_A0_VECTOR))) void msptrx_step_vec(void) { step_isr(); }
__attribute__((__interrupt__(EUSCI_A3_VECTOR))) void msptrx_rx3_vec(void) {
  if (UCA3IFG & UCRXIFG) {
    uint8_t c = (uint8_t)UCA3RXBUF, w = rx_w[0], nx = (uint8_t)((w + 1) & (RXQ - 1));
    if (nx == rx_r[0]) rx_lost++; else { rxq[0][w] = c; rx_w[0] = nx; }
  }
}
__attribute__((__interrupt__(EUSCI_A0_VECTOR))) void msptrx_rx0_vec(void) {
  if (UCA0IFG & UCRXIFG) {
    uint8_t c = (uint8_t)UCA0RXBUF, w = rx_w[1], nx = (uint8_t)((w + 1) & (RXQ - 1));
    if (nx == rx_r[1]) rx_lost++; else { rxq[1][w] = c; rx_w[1] = nx; }
  }
}
#endif

/* ------------------------------------------------------------------ output on / off (main context) */
static uint8_t adg_main(uint8_t b) { return adg_write(b); }         /* nothing else writes while no schedule runs */

static void output_off(void) {
  ni_stage = 0x40;
  step_irq(0);                                   /* main context: the step handler is not in the middle of anything */
  if (sweep_active()) sw_state = S_STOP;
  if (cw_on || cur_n) adg_main(ADG_L0);          /* a running carrier leaves E+ before it stops */
  carrier_stop(adg_idle == ADG_LOAD);
  cur_n = 0; gated = 0;
  adg_main(adg_idle);
  cw_on = 0;
}

static const char *start_cw(uint32_t mhz) {
  uint16_t n = n_of_word(fword_mhz(mhz));
  output_off();
  ni_stage = 0x60;
  if (!n) return "bad frequency (16 MHz / N, N = 8..16383: about 1 kHz .. 2 MHz)";
  if (!adg_main(ADG_L0)) return "bad level switch (ADG729 not answering) - nothing sent";
  carrier_start(n); cur_n = n;
  adg_main(ADG_LVL[cw_amp]);
  cw_on = 1;
  return 0;
}

static const char *sweep_go(uint32_t delay_ms) {
  uint8_t k; uint16_t first = 0;
  if (nseg == 0) return "no schedule";
  for (k = 0; k < nseg; k++) if (segs[k].n == 0 || segs[k].n != segs[k].want || segs[k].reps == 0) return "incomplete segment";
  if (sched_bad & 2) return "schedule not stored completely (more than 2048 steps with more than 16 different words, or more than 128 words)";
  if (sched_bad & 1) return "a frequency is out of range (16 MHz / N, N = 8..16383: about 1 kHz .. 2 MHz)";
  if (!lfxt_ok) return "no 32.768 kHz crystal - no symbol clock";
  output_off();
  adg_err = 0;
  if (!adg_main(ADG_L0)) return "ADG729 not answering (level switch)";
  for (k = 0; k < npal && !first; k++) first = pal[k] & 0x3FFF;    /* the schedule's first frequency: carrier on now, */
  if (first) { carrier_start(first); cur_n = first; }              /* nothing reaches E+ before the first step */
  gated = 0;
  for (k = 0; k < nseg; k++) {
    uint32_t t = segs[k].step_us * 512UL;        /* step in crystal ticks = step_us x 32768 / 1e6 = t / 15625 */
    segs[k].q = t / 15625UL; segs[k].r = (uint16_t)(t % 15625UL);
  }
  es = 0; er = 0; ei = 0; eend = 0; acc = 0; ev_done = 0; late_max = 0; late_n = 0;
  if (delay_ms < 5) delay_ms = 5;
  if (delay_ms > 60000UL) delay_ms = 60000UL;
  irq_off();
  step_irq(0); step_clear();
  wake_tick = tick16();
  next_tick = wake_tick + (delay_ms * 4096UL + 62) / 125;          /* x 32768 / 1000 */
  sw_state = S_ARMED;
  arm_next();
  step_irq(1);
  irq_on();
  return 0;
}

/* ------------------------------------------------------------------ parsing */
static const char *skipsp(const char *p) { while (*p == ' ') p++; return p; }
static int hexval(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}
static const char *num(const char *p, uint32_t *v, uint8_t *ok) {  /* whole number */
  uint32_t x = 0; uint8_t any = 0;
  p = skipsp(p);
  while (*p >= '0' && *p <= '9') { x = x * 10 + (uint32_t)(*p - '0'); p++; any = 1; }
  *v = x; *ok = any;
  return p;
}
static const char *milli(const char *p, uint32_t *v, uint8_t *ok) { /* number with decimals -> x 1000 (up to 4.29e6) */
  uint32_t x = 0, f = 0, scale = 100; uint8_t any = 0;
  p = skipsp(p);
  while (*p >= '0' && *p <= '9') { if (x > 4294966UL) { x = 4294967UL; } else x = x * 10 + (uint32_t)(*p - '0'); p++; any = 1; }
  if (*p == '.') { p++; while (*p >= '0' && *p <= '9') { f += (uint32_t)(*p - '0') * scale; scale /= 10; p++; any = 1; } }
  *v = (x > 4294966UL) ? 0xFFFFFFFFUL : x * 1000 + f; *ok = any;
  return p;
}
static uint8_t is_cmd(const char *l, const char *c) {              /* l starts with the word c */
  while (*c) if (*l++ != *c++) return 0;
  return *l == 0 || *l == ' ';
}

/* ------------------------------------------------------------------ ook / ask2 / ask4 / fsk straight from one command */
static const char *key_go(uint8_t mode, const char *p) {            /* mode 0 ook, 2 ask2, 4 ask4, 1 fsk */
  uint32_t mhz, mhz0 = 0, bm, n = 0, f1, f0 = 0, hexbits, s, bi = 0; uint8_t ok, prbs; const char *hex;
  uint16_t lfsr = 0x1FF;
  if (sweep_active()) return "busy (schedule running)";
  p = milli(p, &mhz, &ok); if (!ok || mhz == 0xFFFFFFFFUL) return "bad frequency";
  if (mode == 1) { p = milli(p, &mhz0, &ok); if (!ok || mhz0 == 0xFFFFFFFFUL) return "bad second frequency"; }
  p = milli(p, &bm, &ok); if (!ok || bm < 1000 || bm > 2000000UL) return "bad baud (1-2000)";
  f1 = fword_mhz(mhz); f0 = mode == 1 ? fword_mhz(mhz0) : 0;
  if (!f1 || !n_of_word(f1) || (mode == 1 && (!f0 || !n_of_word(f0)))) return "bad frequency (16 MHz / N, about 1 kHz .. 2 MHz)";
  p = skipsp(p);
  prbs = !strncmp(p, "prbs", 4);
  hex = p;
  while (*p && *p != ' ') p++;
  hexbits = prbs ? 0 : 4 * (uint32_t)(p - hex);
  p = num(p, &n, &ok);
  if (!ok || n == 0) n = prbs ? 511 : hexbits;
  if (!prbs && (hexbits == 0 || n > hexbits)) return "fewer hex digits than bits";
  if (!prbs) for (s = 0; s < (n + 3) / 4; s++) if (hexval(hex[s]) < 0) return "bad hex";
  if (mode == 4 && (n & 1)) { if (!prbs && n + 1 > hexbits) return "4-ASK needs an even number of bits"; n++; }
  s = mode == 4 ? n / 2 : n;
  if (s < 1 || s > MAXW) return "too many symbols (max 4096)";
  sched_clear();
  ask_step = (1000000000UL + bm / 2) / bm; ask_nsym = (uint16_t)s;
  if (!seg_open(ask_step, 1, s)) return "bad baud (step 500 us .. 8 s)";
  while (s--) {
    uint8_t b[2] = {0, 0}, k, idx;
    for (k = 0; k < (mode == 4 ? 2 : 1); k++, bi++) {
      if (prbs) { uint8_t x = (uint8_t)(((lfsr >> 8) ^ (lfsr >> 4)) & 1); lfsr = (uint16_t)(((lfsr << 1) | x) & 0x1FF); b[k] = x; }
      else b[k] = (uint8_t)((hexval(hex[bi >> 2]) >> (3 - (bi & 3))) & 1);
    }
    if (mode == 1) { add_word(b[0] ? f1 : f0); continue; }
    idx = mode == 4 ? (uint8_t)(b[0] ? (b[1] ? 0 : 1) : (b[1] ? 3 : 2)) : (uint8_t)(b[0] ? 0 : (mode == 0 ? 3 : ask_lo));
    add_word(idx == 3 ? 0x30000000UL : (((uint32_t)idx << 28) | f1));
  }
  return sweep_go(1000);
}

/* ------------------------------------------------------------------ status lines */
static const char *boot_name(void) {
  static const char *const nm[] = {"power", "wdog", "user", "soft", "other"};
  return nm[boot_cause < 5 ? boot_cause : 4];
}
static void help(void) {
  if (!adg_found) adg_find();                    /* rev 2: a board wired after power-up is found at the next '?' (every tool start) */
  ps("MspTRX " FW_TAG " - galvanic transmitter (MSP-EXP430FR5994, carrier P1.3 = 16 MHz / N, RX P3.0 = A12, "
     "ADG729 level switch SDA P7.0 / SCL P7.1: ");
  ps(adg_found ? "found at 0x" : "NOT ANSWERING, expected 0x"); px(adg_addr, 2);
  if (adg_bus != 3) { ps(adg_bus == 0 ? " - SDA and SCL" : adg_bus == 2 ? " - SDA" : " - SCL"); ps(" not pulled up to 3.3 V (no wire to the ADG729 board, or the board has no supply)"); }
  pkv(") smclk=", smclk_hz); ps(clk_ok ? " Hz measured" : " Hz NOT MEASURED");
  ps(lfxt_ok ? ", crystal ok" : ", NO 32.768 kHz CRYSTAL");
  pkv(", watchdog 1 s, cw hold ", (uint32_t)cw_hold2s * 2); ps(" s, last boot "); ps(boot_name()); pc('\n');
  ps("  clk   cw <hz>   off   amp <0-3>   levels 0 = max (0x01)  1 = mid (0x02)  2 = min (0x04)  3 = zero (0x08)\n");
  ps("  ook|ask2|ask4 <hz> <baud> <hex|prbs> [nbits]   fsk <hz1> <hz0> <baud> <hex|prbs> [nbits]   asklo <1-3>\n");
  ps("  sclr   sseg <step_us> <reps> <n>   sw <w1> <w2> ...   sinfo   sgo [delay_ms]   sstop   sstat\n");
  ps("  idle open|load   adg [hex byte]   i2c   dry 0|1   offmode 0|1   cap [n]   fs   fs hold <s>   fs hang\n");
  ps("  td on [f0_hz] | off | m | piece | thr | deb | hold | rep   touch listener (receive only), rev 3\n");
  ps("  duty [ticks] (0 = 50 %)   gate 0|1 (cw only: carrier off the pin)   amplitude sweeps, rev 4\n");
}
static void sinfo(void) {
  uint64_t tot = 0; uint32_t ev = 0, cs = wsum; uint8_t k;
  for (k = 0; k < nseg; k++) {
    cs += segs[k].step_us ^ segs[k].reps ^ segs[k].n;
    tot += (uint64_t)segs[k].step_us * segs[k].n * segs[k].reps;
    ev += (uint32_t)segs[k].n * segs[k].reps;
  }
  pkv("# sched segs=", nseg); pkv(" words=", nw); pkv(" events=", ev);
  pkv(" total_us=", tot > 0xFFFFFFFFULL ? 0xFFFFFFFFUL : (uint32_t)tot); pkv(" checksum=", cs);
  pkv(" distinct=", npal); pkv(" bad=", sched_bad); pc('\n');
}
static void sstat(void) {
  static const char *const nm[] = {"idle", "armed", "run", "done", "stop"};
  uint32_t ev = 0; uint8_t k;
  for (k = 0; k < nseg; k++) ev += (uint32_t)segs[k].n * segs[k].reps;
  ps("# sweep state="); ps(nm[sw_state]); ps(" t0=-1"); pkv(" events=", ev_done); pc('/'); pu(ev);
  pkv(" late_max=", late_max); pkv(" late_n=", late_n);
  ps(" sps=0 wave=square psk_us=0 psk_n=0 psk_mode=off psk_src=prbs"); pkv(" amp=", cw_amp);
  ps(" adg=0x"); px(cur_adg, 2); pkv(" adg_err=", adg_err); pkv(" dry=", dry); pkv(" offmode=", off_mode);
  ps(" fw=" FW_TAG " rev=4"); pkv(" duty=", duty_t); pkv(" n=", cur_n); ps(" hz="); phz(cur_n); pkv(" smclk=", smclk_hz);
  pkv(" rx_lost=", rx_lost); pc('\n');
}
static void fs_line(void) {
  uint8_t k;
  pkv("# fs rev=1 wdt_ms=1000 cw_hold_s=", (uint32_t)cw_hold2s * 2); pkv(" trips=", fs_trips);
  ps(" boot="); ps(boot_name()); pkv(" wdog_resets=", ni_wdog); ps(" last_stage=0x"); px(boot_stage, 2);
  ps(" last_cmd="); for (k = 0; k < 4; k++) pc((boot_cmd[k] >= 0x20 && boot_cmd[k] < 0x7F) ? boot_cmd[k] : '.');
  pkv(" stuck_pc=0x0 stuck_exc=0 mono=0:0/0/0 rx_lost=", rx_lost); pc('\n');
}
static void adg_status(void) {
  int16_t rb = i2c_read(adg_addr);
  ps("# adg addr=0x"); px(adg_addr, 2); pkv(" found=", adg_found); ps(" last=0x"); px(cur_adg, 2); ps(" readback=");
  if (rb < 0) ps("none"); else { ps("0x"); px((uint32_t)rb, 2); }
  ps(" idle=0x"); px(adg_idle, 2); pkv(" asklo=", ask_lo); pkv(" writes=", adg_n); pkv(" adg_err=", adg_err);
  pkv(" dry=", dry); pkv(" i2c_hz=", i2c_hz); pkv(" pull=", i2c_pull); pkv(" why=", i2c_why);
  ps(" ifg=0x"); px(i2c_ifg, 4); ps(" stat=0x"); px(i2c_stat, 4); pkv(" pins=", i2c_pins); pkv(" i2c_rec=", i2c_rec); pc('\n');
}
static void do_cap(uint32_t n) {
  uint16_t k;
  if (n < 16) n = 256;
  if (n > CAP_MAX) n = CAP_MAX;
  sched_clear();                                 /* the samples live in the step store */
  hw_cap(steps16, (uint16_t)n);
  pkv("# cap n=", n); pkv(" period=", cur_n); pkv(" smclk=", smclk_hz); ps(" adg=0x"); px(cur_adg, 2);
  ps(" fmt=pppp+vvv (carrier phase [ticks], 12-bit sample; ffff = no conversion), schedule cleared\n");
  for (k = 0; k < n; k++) {
    if ((k & 15) == 0) ps("c ");
    px(steps16[2 * k], 4); px(steps16[2 * k + 1] & 0x0FFF, 3);
    if ((k & 15) == 15 || (uint32_t)k + 1 == n) { pc('\n'); hw_wdt_feed(); }
  }
  pkv("# cap done n=", n); pc('\n');
}

/* ------------------------------------------------------------------ touch listener (rev 3, receive only) */
static void tq_put(char c) {
  uint8_t nx = (uint8_t)((tq_w + 1) & (TD_TXQ - 1));
  if (nx == tq_r) { td_drop++; return; }
  tq[tq_w] = (uint8_t)c; tq_w = nx;
}
static void tq_s(const char *s) { while (*s) tq_put(*s++); }
static void tq_x(uint32_t v, uint8_t digits) { while (digits--) tq_put("0123456789abcdef"[(v >> (4 * digits)) & 15]); }
static inline void td_tx(void) {                 /* one queued byte, if the port is free (called between samples) */
  if (tq_r != tq_w && uart_try_putc(td_port, (char)tq[tq_r])) tq_r = (uint8_t)((tq_r + 1) & (TD_TXQ - 1));
}
static void tq_flush(void) { while (tq_r != tq_w) { uart_putc(td_port, (char)tq[tq_r]); tq_r = (uint8_t)((tq_r + 1) & (TD_TXQ - 1)); } }

static uint32_t td_block(void) {                 /* one block: td_pieces x td_quads x 4 samples -> sum of I^2 + Q^2 */
  uint32_t e = 0, pw; int16_t i, q, pi = 0, pq = 0, x; uint8_t np, ng, pend = 0;
  hw_td_sync();
  for (np = td_pieces; np; np--) {
    i = 0; q = 0;
    for (ng = td_quads; ng; ng--) {
      td_late += hw_td_trig();
      if (pend) {                                /* the piece before: its power, while this conversion runs */
        pw = (uint32_t)((int32_t)pi * pi) + (uint32_t)((int32_t)pq * pq);
        if (pw > 0xFFFFFFFFUL - e) { e = 0xFFFFFFFFUL; td_sat++; } else e += pw;
        pend = 0;
      } else td_tx();
      x = hw_td_read(); if (x < 0) { td_adcto++; x = 0; } i += x;
      td_late += hw_td_trig(); td_tx(); x = hw_td_read(); if (x < 0) { td_adcto++; x = 0; } q += x;
      td_late += hw_td_trig();          x = hw_td_read(); if (x < 0) { td_adcto++; x = 0; } i -= x;
      td_late += hw_td_trig();          x = hw_td_read(); if (x < 0) { td_adcto++; x = 0; } q -= x;
    }
    pi = i; pq = q; pend = 1;
  }
  pw = (uint32_t)((int32_t)pi * pi) + (uint32_t)((int32_t)pq * pq);
  if (pw > 0xFFFFFFFFUL - e) { e = 0xFFFFFFFFUL; td_sat++; } else e += pw;
  return e;
}

static void td_event(const char *name, uint32_t lvl) {
  tq_s("# td "); tq_s(name); tq_s(" b="); tq_x(td_blocks, 8); tq_s(" e="); tq_x(lvl, 8); tq_s(" base="); tq_x(td_base, 8); tq_put('\n');
}
static void td_detect(uint32_t e) {              /* the on-chip detector; mirrored line by line in msp_touch_rx.py */
  uint32_t lvl, a, b, c;
  td_w[0] = td_w[1]; td_w[1] = td_w[2]; td_w[2] = e;
  if (td_wn < 3) td_wn++;
  if (td_wn < 3) lvl = e;
  else {                                         /* median of three */
    a = td_w[0]; b = td_w[1]; c = td_w[2];
    lvl = a > b ? (b > c ? b : (a > c ? c : a)) : (a > c ? a : (b > c ? c : b));
  }
  if (td_state == 0) {
    td_acc += lvl;
    if (td_blocks + 1 >= TD_INIT) { td_base = (uint32_t)(td_acc >> 7); if (!td_base) td_base = 1; td_state = 1; }
    return;
  }
  if (td_state == 1) {
    if (((uint64_t)lvl << 2) > (uint64_t)td_onq * td_base) {
      if (++td_cnt >= td_onb) { td_state = 2; td_cnt = 0; td_held = 0; td_event("touch", lvl); }
    } else {
      td_cnt = 0;
      if (((uint64_t)lvl << 2) < (uint64_t)td_offq * td_base) {
        uint32_t st = td_base >> 6; if (!st) st = 1;
        if (lvl > td_base) td_base += st; else td_base = td_base > st ? td_base - st : 1;
      }
    }
    return;
  }
  if (td_held < 0xFFFF) td_held++;
  if (td_held == td_holdb) td_event("hold", lvl);
  if (((uint64_t)lvl << 2) < (uint64_t)td_offq * td_base) {
    if (++td_cnt >= td_offb) { td_state = 1; td_cnt = 0; td_event("release", lvl); }
  } else td_cnt = 0;
}
static void td_service(void) {                   /* main loop, while listening: one block */
  uint32_t e = td_block();
  td_detect(e);
  if (td_rep) { tq_put('e'); tq_x(td_blocks, 2); tq_x(e, 8); tq_put((char)('0' + td_state)); tq_put('\n'); }
  td_blocks++;
  hw_td_block_end();
}
static void td_status(void) {
  uint32_t fs = td_p ? (smclk_hz + td_p / 2) / td_p : 0;
  pkv("# td on=", td_on); pkv(" f0=", td_f0); pkv(" m=", td_m); pkv(" p=", td_p); pkv(" fs=", fs);
  pkv(" quads=", td_quads); pkv(" pieces=", td_pieces);
  pkv(" block_us=", fs ? (uint32_t)(((uint64_t)td_quads * 4 * td_pieces * 1000000ULL) / fs) : 0);
  pkv(" thr=", td_onq); pc('/'); pu(td_offq); pkv(" deb=", td_onb); pc('/'); pu(td_offb); pkv(" hold=", td_holdb);
  pkv(" rep=", td_rep); pkv(" state=", td_state); pkv(" base=", td_base); pkv(" blocks=", td_blocks);
  pkv(" late=", td_late); pkv(" sat=", td_sat); pkv(" drop=", td_drop); pkv(" adc_to=", td_adcto);
  ps(" adg=0x"); px(cur_adg, 2); ps(" rev=4\n");
}
static void td_stop(void) {
  if (!td_on) return;
  hw_td_stop();
  tq_flush();
  td_on = 0;
}
static const char *td_start(uint32_t f0) {
  uint32_t p;
  if (sweep_active() || cw_on || cur_n) return "busy (transmitting) - off first";
  if (f0 < 20000UL || f0 > 200000UL) return "bad frequency (20000-200000 Hz)";
  p = ((uint32_t)td_m * smclk_hz + 2 * f0) / (4 * f0);              /* ticks per sample, rounded */
  if (p < 120 || p > 4000) return "sample period out of range (use another m)";
  td_stop();
  carrier_stop(adg_idle == ADG_LOAD);            /* as idle: P1.3 released (or low with 'idle load'); TA1 stopped */
  td_f0 = f0; td_p = (uint16_t)p;
  td_state = 0; td_cnt = 0; td_wn = 0; td_held = 0; td_base = 0; td_acc = 0;
  td_blocks = 0; td_late = 0; td_sat = 0; td_drop = 0; td_adcto = 0;
  tq_w = tq_r = 0;
  td_port = out_port;
  hw_td_start(td_p);
  td_on = 1;
  return 0;
}
static void td_cmd(const char *arg) {
  uint32_t a, b; uint8_t ok, ok2; const char *p;
  if (!*arg) { td_status(); return; }
  if (!strncmp(arg, "off", 3)) { td_stop(); td_status(); return; }
  if (!strncmp(arg, "on", 2)) {
    const char *err;
    num(arg + 2, &a, &ok);
    err = td_start(ok ? a : td_f0);
    if (err) { ps("# td: refused ("); ps(err); ps(")\n"); return; }
    td_status();
    return;
  }
  if (td_on) { ps("# td: refused (listening - td off first)\n"); return; }
  p = arg; while (*p && *p != ' ') p++;
  p = num(p, &a, &ok); num(p, &b, &ok2);
  if (!strncmp(arg, "m ", 2)) { if (ok && (a == 3 || a == 5 || a == 7)) td_m = (uint8_t)a; }
  else if (!strncmp(arg, "piece", 5)) { if (ok && ok2 && a >= 1 && a <= 8 && b >= 1 && b <= 250) { td_quads = (uint8_t)a; td_pieces = (uint8_t)b; } }
  else if (!strncmp(arg, "thr", 3)) { if (ok && ok2 && a >= 5 && a <= 255 && b >= 4 && b < a) { td_onq = (uint8_t)a; td_offq = (uint8_t)b; } }
  else if (!strncmp(arg, "deb", 3)) { if (ok && ok2 && a >= 1 && a <= 250 && b >= 1 && b <= 250) { td_onb = (uint8_t)a; td_offb = (uint8_t)b; } }
  else if (!strncmp(arg, "hold", 4)) { if (ok && a >= 1 && a <= 60000UL) td_holdb = (uint16_t)a; }
  else if (!strncmp(arg, "rep", 3)) { if (ok) td_rep = a ? 1 : 0; }
  td_status();
}

/* ------------------------------------------------------------------ commands */
static void handle_line(char *l) {
  const char *arg; uint32_t v; uint8_t ok;
  while (*l == ' ') l++;
  arg = l;
  while (*arg && *arg != ' ') arg++;
  arg = skipsp(arg);
  memcpy(ni_cmd, "    ", 4); for (v = 0; v < 4 && l[v]; v++) ni_cmd[v] = l[v];
  ni_stage = 0x20;

  if (td_on && !is_cmd(l, "td") && !is_cmd(l, "ka")) td_stop();    /* rev 3: any other command ends the listening first */
  if (is_cmd(l, "td")) { td_cmd(arg); return; }
  if (!strcmp(l, "x") || !strcmp(l, "X")) return;                  /* 'stop the A0 stream' of the old tools: nothing to stop */
  if (l[0] == '?') { help(); return; }
  if (is_cmd(l, "clk")) {
    uint8_t fresh = 0;                           /* while something is sent the carrier timer is busy: the last value */
    if (!(sweep_active() || cw_on || cur_n) && lfxt_ok) {
      uint32_t f = hw_measure_smclk();
      if (f > SMCLK_NOM / 100 * 92 && f < SMCLK_NOM / 100 * 108) { smclk_hz = f; clk_ok = 1; fresh = 1; for (v = 0; v < 4; v++) c_w[v] = 0; }
      else clk_ok = 0;
    }
    pkv("# clk smclk=", smclk_hz); pkv(" measured=", clk_ok); pkv(" fresh=", fresh); pkv(" nominal=", SMCLK_NOM);
    pkv(" crystal=", lfxt_ok); pkv(" nmin=", N_MIN); pkv(" nmax=", N_MAX); pkv(" maxw=", MAXW); pc('\n');
    return;
  }
  if (is_cmd(l, "fs")) {
    if (!strncmp(arg, "hold", 4)) { num(arg + 4, &v, &ok); if (ok && v <= 86400UL) cw_hold2s = (uint16_t)((v + 1) / 2); }
    else if (!strncmp(arg, "hang", 4)) {
      ps("# fs hang: the main loop stops now, the watchdog resets in 1 s\n");
      ni_stage = 0x7F;
#ifdef HOST_SIM
      return;
#else
      for (;;) {}
#endif
    }
    fs_line();
    return;
  }
  if (is_cmd(l, "amp")) {
    if (sweep_active()) { ps("# busy (schedule running)\n"); return; }
    num(arg, &v, &ok);
    if (!ok || v > 3) { ps("# amp: refused (0-3)\n"); return; }
    cw_amp = (uint8_t)v;
    if (cw_on) adg_main(ADG_LVL[cw_amp]);
    pkv("# amp ", cw_amp); pc('\n');
    return;
  }
  if (is_cmd(l, "ook") || is_cmd(l, "ask2") || is_cmd(l, "ask4") || is_cmd(l, "fsk")) {
    uint8_t mode = l[0] == 'o' ? 0 : l[0] == 'f' ? 1 : l[3] == '4' ? 4 : 2;
    const char *nm = mode == 0 ? "# ook" : mode == 1 ? "# fsk" : mode == 4 ? "# ask4" : "# ask2";
    const char *err = key_go(mode, arg);
    ps(nm);
    if (err) { ps(": refused ("); ps(err); ps(")\n"); return; }
    pkv(" armed: ", ask_nsym); pkv(" symbols x ", ask_step); pkv(" us (", (uint32_t)(((uint64_t)ask_nsym * ask_step) / 1000));
    pkv(" ms), low level ", mode == 2 ? ask_lo : 3); ps(", starts in 1000 ms, carrier "); phz(cur_n); pc('\n');
    return;
  }
  if (is_cmd(l, "asklo")) {
    num(arg, &v, &ok);
    if (ok && v >= 1 && v <= 3) ask_lo = (uint8_t)v;
    pkv("# asklo ", ask_lo); pc('\n');
    return;
  }
  if (is_cmd(l, "idle")) {
    if (sweep_active() || cw_on) { ps("# busy (transmitting)\n"); return; }
    if (!strncmp(arg, "load", 4)) adg_idle = ADG_LOAD; else if (!strncmp(arg, "open", 4)) adg_idle = ADG_OPEN;
    carrier_stop(adg_idle == ADG_LOAD);
    ok = adg_main(adg_idle);
    ps(adg_idle == ADG_LOAD ? "# idle load (0x01, P1.3 low)" : "# idle open (0x00)");
    ps(ok ? "\n" : " - ADG729 not answering\n");
    return;
  }
  if (is_cmd(l, "adg")) {
    if (sweep_active() || cw_on) { ps("# busy (transmitting)\n"); return; }
    if (!adg_found) adg_find();
    if (hexval(*arg) >= 0) {
      v = 0;
      while (hexval(*arg) >= 0) { v = v * 16 + (uint32_t)hexval(*arg); arg++; }
      if (v > 0xFF) { ps("# adg: refused (00-ff)\n"); return; }
      if (!adg_main((uint8_t)v)) ps("# adg: write not acknowledged\n");
    }
    adg_status();
    return;
  }
  if (is_cmd(l, "i2c") && *arg) {                 /* diagnosis: i2c hz <10000-400000>   i2c pull 0|1 */
    if (sweep_active() || cw_on) { ps("# busy (transmitting)\n"); return; }
    if (!strncmp(arg, "hz", 2)) { num(arg + 2, &v, &ok); if (ok && v >= 10000UL && v <= 400000UL) i2c_hz = v; }
    else if (!strncmp(arg, "pull", 4)) { num(arg + 4, &v, &ok); if (ok) i2c_pull = v ? 1 : 0; }
    i2c_init();
    pkv("# i2c hz=", i2c_hz); pkv(" pull=", i2c_pull); pc('\n');
    return;
  }
  if (!strcmp(l, "i2c")) {
    uint8_t a;
    if (sweep_active() || cw_on) { ps("# busy (transmitting)\n"); return; }
    i2c_diag();
    ps("# i2c:");
    for (a = 0x08; a < 0x78; a++) { hw_wdt_feed(); if (i2c_probe(a)) { ps(" 0x"); px(a, 2); } }
    pc('\n');
    adg_find();
    return;
  }
  if (is_cmd(l, "offmode")) {                    /* 1 = word-0 steps take the carrier off the pin (sweeps); 0 = default */
    if (sweep_active() || cw_on) { ps("# busy (transmitting)\n"); return; }
    num(arg, &v, &ok);
    if (*arg && ok) off_mode = v ? 1 : 0;
    pkv("# offmode ", off_mode); pc('\n');
    return;
  }
  if (is_cmd(l, "dry")) {
    if (*arg) { dry = 0; output_off(); num(arg, &v, &ok); dry = (ok && v) ? 1 : 0; adg_main(adg_idle); }
    pkv("# dry ", dry); pc('\n');
    return;
  }
  if (is_cmd(l, "duty")) {                       /* rev 4: high time of the carrier, also while one is running */
    num(arg, &v, &ok);
    if (*arg) {
      if (!ok || v > N_MAX) { ps("# duty: refused (0 = 50 %, or 1-16383 ticks)\n"); return; }
      duty_t = (uint16_t)v;
      if (cur_n) carrier_duty(cur_n);            /* gated too: the timer runs on, the pin gets it when it comes back */
    }
    pkv("# duty t=", duty_t); pkv(" n=", cur_n); pkv(" high=", cur_n ? duty_high(cur_n) : 0); pc('\n');
    return;
  }
  if (is_cmd(l, "gate")) {                       /* rev 4: during cw, the carrier off the pin and back */
    num(arg, &v, &ok);
    if (!cw_on) { ps("# gate: refused (only during cw)\n"); return; }
    if (*arg && ok) { carrier_gate(v ? 1 : 0); gated = v ? 1 : 0; }
    pkv("# gate ", gated); pc('\n');
    return;
  }
  if (is_cmd(l, "wave")) { ps("# wave square - the timer output is a square wave, nothing else on this board\n"); return; }
  if (is_cmd(l, "cw")) {
    const char *err;
    milli(arg, &v, &ok);
    if (!ok || v == 0 || v == 0xFFFFFFFFUL) { ps("# cw: bad frequency\n"); return; }
    err = start_cw(v);
    if (err) { output_off(); ps("# cw: "); ps(err); pc('\n'); return; }
    ps("# cw "); phz(cur_n); pkv(" Hz square n=", cur_n); pkv(" level=", cw_amp); pc('\n');
    return;
  }
  if (!strcmp(l, "off") || !strcmp(l, "sstop")) { output_off(); ps("# off\n"); return; }
  if (!strcmp(l, "sclr")) { output_off(); sched_clear(); ps("# sched cleared\n"); return; }
  if (is_cmd(l, "sseg")) {
    uint32_t st, rp, n; const char *p = arg;
    p = num(p, &st, &ok); p = num(p, &rp, &ok); p = num(p, &n, &ok);
    if (!ok || !seg_open(st, rp, n)) ps("# sseg: refused\n");
    return;
  }
  if (!strcmp(l, "sinfo")) { sinfo(); return; }
  if (is_cmd(l, "sgo")) {
    const char *err;
    num(arg, &v, &ok);
    if (!ok || v == 0) v = 1000;
    err = sweep_go(v);
    if (err) { ps("# sgo: "); ps(err); pc('\n'); }
    else { pkv("# sweep armed in ", v); ps(" ms\n"); }
    return;
  }
  if (!strcmp(l, "sstat")) { sstat(); return; }
  if (is_cmd(l, "psk")) {
    num(arg, &v, &ok);
    if (ok && v) ps("# psk: refused - no DBPSK on MspTRX (sym_us stays 0)\n");
    else ps("# psk sym_us=0 order=9 mode=off src=prbs n=0\n");
    return;
  }
  if (is_cmd(l, "mono") || is_cmd(l, "listen")) { ps("# mono: not available on MspTRX (no A0 stream) - use cap\n"); return; }
  if (!strncmp(l, "pb", 2)) { ps("# pb: not available on MspTRX (no DBPSK)\n"); return; }
  if (is_cmd(l, "cap")) {
    if (sweep_active()) { ps("# busy (schedule running)\n"); return; }
    num(arg, &v, &ok);
    do_cap(ok ? v : 256);
    return;
  }
}

static void rx_char(uint8_t p, char c) {
  if (c == '\n' || c == '\r') {
    if (sw_mode[p]) { if (sw_have[p]) add_word(sw_num[p]); }
    else if (over[p]) { out_port = p; ps("# line too long - ignored\n"); }
    else if (ln[p]) { line[p][ln[p]] = 0; out_port = p; handle_line(line[p]); ni_stage = 0x10; }
    ln[p] = 0; over[p] = 0; sw_mode[p] = 0; sw_have[p] = 0;
    return;
  }
  if (sw_mode[p]) {                              /* 'sw ...': the words are taken as they arrive, no line buffer */
    if (c >= '0' && c <= '9') { sw_num[p] = sw_num[p] * 10 + (uint32_t)(c - '0'); sw_have[p] = 1; }
    else if (sw_have[p]) { add_word(sw_num[p]); sw_num[p] = 0; sw_have[p] = 0; }
    return;
  }
  if (ln[p] < LINEMAX - 1) line[p][ln[p]++] = c; else over[p] = 1;
  if (ln[p] == 3 && line[p][0] == 's' && line[p][1] == 'w' && c == ' ') { sw_mode[p] = 1; sw_num[p] = 0; sw_have[p] = 0; ln[p] = 0; }
}

/* ------------------------------------------------------------------ setup / loop */
static void trx_setup(void) {
  uint8_t k;
  hw_init();
  if (ni_magic != 0x4D53 || boot_cause == 0) { ni_magic = 0x4D53; ni_wdog = 0; ni_stage = 0; memcpy(ni_cmd, "....", 4); }
  boot_stage = ni_stage; for (k = 0; k < 4; k++) boot_cmd[k] = ni_cmd[k];
  if (boot_cause == 1) ni_wdog++;
  ni_stage = 0x01;
  sched_clear();
  carrier_stop(0);
  adg_find();
  adg_write(adg_idle);                           /* every switch open (also the ADG729 power-on state) */
  adg_err = 0;
  out_port = 1; help();
  out_port = 0; help();
  hw_wdt_feed();                                 /* watchdog on: from here the loop has to come round every second */
  ni_stage = 0x10;
}

static void trx_loop(void) {
  uint8_t p;
  hw_wdt_feed();
  if (tick_overflow()) up2s++;
  for (p = 0; p < NPORT; p++) {
    while (rx_r[p] != rx_w[p]) {
      char c = (char)rxq[p][rx_r[p]];
      rx_r[p] = (uint8_t)((rx_r[p] + 1) & (RXQ - 1));
      host2s = up2s;
      rx_char(p, c);
    }
  }
  if (td_on) td_service();                       /* rev 3: one block of listening (10 ms), then back here */
  if (cw_on && cw_hold2s && (uint16_t)(up2s - host2s) > cw_hold2s) {   /* nobody has talked to us: carrier off */
    ni_stage = 0x70;
    output_off();
    fs_trips++;
    pkv("# failsafe: cw off, no byte from the host for ", (uint32_t)cw_hold2s * 2); ps(" s\n");
    ni_stage = 0x10;
  }
}

#ifdef HOST_SIM
/* main() is in the simulation */
#elif defined(ENERGIA) || defined(ARDUINO)
void setup() { trx_setup(); }
void loop()  { trx_loop(); }
#else
int main(void) { trx_setup(); for (;;) trx_loop(); }
#endif
