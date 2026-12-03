// PC simulation of the MspTRX board (2026-11-27): the firmware source itself (../MspTRX.ino, everything outside its
// hardware layer) compiled for this PC, with the timers, the UART, the I2C switch and the ADC replaced by the code
// below. It opens a pseudo-terminal that the host tools talk to exactly like the real serial port, runs in real
// time, and writes every change of the carrier timer and of the ADG729 byte to a log with the crystal-tick time
// it happened at - so a test can check that what goes on air is the schedule that was uploaded.
//
//   g++ -O1 -o /tmp/msptrx_sim msptrx_sim.cpp
//   /tmp/msptrx_sim --link /tmp/msptrx_pty --log /tmp/msptrx_events.log [--smclk 16043210] [--no-adg]
//   python msp_tx.py id --port /tmp/msptrx_pty
//
// What it does NOT show: anything about the real registers (pin functions, I2C / UART / ADC set-up, the clock
// measurement, interrupt latency) and the MSP430's speed. Serial input is fed at 115200 baud like the real port.
// Log lines: "<tick> <what> <value>"   what = carrier_start N | carrier_period N | carrier_stop 0|1 | adg 0xBB |
//            step k (step k of the schedule was just applied) | end n (the schedule's end, after n steps)
//            tick = crystal ticks (1 / 32768 s) since the simulation started; inside the step interrupt it is
//            the tick the compare matched at (the time the real interrupt is requested).
#define HOST_SIM
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <ctime>
#include <fcntl.h>
#include <unistd.h>
#include <termios.h>

static double   sim_smclk = 16043210.0;          // the pretended RC clock [Hz]
static int      sim_adg = 1;                     // ADG729 present
static int      sim_fd = -1;
static FILE    *sim_log = nullptr;
static timespec sim_t0;
static bool     in_isr = false;
static uint64_t isr_tick = 0, last_checked = 0, match_tick = 0;
static uint16_t cmp16 = 0;
static bool     ccie = false, ccifg = false;
static uint16_t sim_n = 0;                       // carrier period running (0 = stopped)
static uint8_t  sim_byte = 0;                    // last ADG729 byte
static uint64_t ovf_seen = 0;

static uint64_t real_ticks() {
  timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
  double s = (t.tv_sec - sim_t0.tv_sec) + (t.tv_nsec - sim_t0.tv_nsec) * 1e-9;
  return (uint64_t)(s * 32768.0);
}
static uint64_t vnow() { return in_isr ? isr_tick : real_ticks(); }
static void logev(const char *what, unsigned v, bool hex = false) {
  if (!sim_log) return;
  if (hex) fprintf(sim_log, "%llu %s 0x%02x\n", (unsigned long long)vnow(), what, v);
  else     fprintf(sim_log, "%llu %s %u\n", (unsigned long long)vnow(), what, v);
  fflush(sim_log);
}

// ---- the hardware layer the firmware expects
static uint8_t dry_flag();                       // (the firmware's 'dry', defined after the include)
static void hw_wdt_feed(void) {}
static void irq_off(void) {}
static void irq_on(void) {}
static void uart_putc(uint8_t port, char c) { if (port == 0 && sim_fd >= 0) { ssize_t r = write(sim_fd, &c, 1); (void)r; } }
static uint16_t tick16(void) { return (uint16_t)vnow(); }
static uint8_t  tick_overflow(void) { uint64_t o = real_ticks() >> 16; if (o != ovf_seen) { ovf_seen++; return 1; } return 0; }
static void     step_irq(uint8_t on) { ccie = on; }
static void     step_clear(void) { ccifg = false; }
static void     step_at(uint16_t t) { cmp16 = t; last_checked = vnow(); }
static uint8_t  step_pending(void) { return ccifg; }
static void     step_force(void) { ccifg = true; match_tick = vnow(); }
static uint16_t duty_high(uint16_t n);           // (the firmware's, rev 4 'duty')
static uint16_t sim_high = 0;                    // high time of the running carrier [ticks]
static uint8_t  sim_gated = 0;                   // carrier off the pin (gate / offmode)
static void carrier_period(uint16_t n) { sim_n = n; sim_high = duty_high(n); logev("carrier_period", n); logev("carrier_high", sim_high); }
static void carrier_duty(uint16_t n) { sim_high = duty_high(n); logev("carrier_high", sim_high); }
static void carrier_start(uint16_t n) { sim_n = n; sim_high = duty_high(n); sim_gated = 0; logev(dry_flag() ? "carrier_start_dry" : "carrier_start", n); logev("carrier_high", sim_high); }
static void carrier_stop(uint8_t low) { sim_n = 0; sim_gated = 0; logev("carrier_stop", low); }
static void carrier_gate(uint8_t off) { sim_gated = off; logev("carrier_gate", off); }
static uint8_t i2c_write(uint8_t addr, uint8_t b) {
  if (!sim_adg || addr != 0x44) return 0;
  sim_byte = b; logev("adg", b, true);
  return 1;
}
static uint8_t i2c_probe(uint8_t addr) { return sim_adg && addr == 0x44; }
static uint8_t i2c_lines(void) { return 3; }
static void i2c_init(void) {}
static int16_t i2c_read(uint8_t addr) { return (sim_adg && addr == 0x44) ? sim_byte : -1; }
static uint32_t hw_measure_smclk(void) { return (uint32_t)(sim_smclk + 0.5); }
static double sim_half[3] = {1019, 679, 340};
static void hw_cap(uint16_t *buf, uint16_t n) {  // a square carrier at the ADC node, swing by the switch byte
  // ladder circuit (2026-11-30), open circuit: 1.642 / 1.094 / 0.547 Vpp = half swings of 1019 / 679 / 340 counts;
  // --half a,b,c sets other ones (e.g. 2047,2047,2047 = the earlier series resistors with nothing connected)
  double half = sim_byte == 0x01 ? sim_half[0] : sim_byte == 0x02 ? sim_half[1] : sim_byte == 0x04 ? sim_half[2] : 0;
  if (sim_n && dry_flag()) {                     // rehearsal: the timer only stamps the samples (msp_touch_rx.py raw):
    static uint32_t tk = 0;                      // samples 8 us + 0..31 x 0.31 us apart, a 70.6 kHz burst train + noise
    for (uint16_t k = 0; k < n; k++) {
      tk += 128 + ((k * 5) & 31) * 5;
      double t = tk / sim_smclk;
      double v = 2048 + (fmod(t, 0.009) < 0.001 ? 12.0 * sin(2 * M_PI * 70600.0 * t) : 0.0) + 2.0 * ((rand() % 2001) / 1000.0 - 1.0);
      buf[2 * k] = (uint16_t)(tk % sim_n); buf[2 * k + 1] = (uint16_t)lround(v);
    }
    return;
  }
  if (sim_gated) half = 0;                       // carrier off the pin: nothing at E+
  for (uint16_t k = 0; k < n; k++) {             // pulse train, high for sim_high of sim_n ticks, AC-coupled
    uint16_t ph = sim_n ? (uint16_t)(rand() % sim_n) : 0;
    double D = sim_n ? (double)sim_high / sim_n : 0.5;
    double v = 2048 + (sim_n ? 2 * half * ((((ph + 17) % sim_n) < sim_high ? 1.0 : 0.0) - D) : 0);
    v += 3.0 * ((rand() % 2001) / 1000.0 - 1.0) + 3.0 * ((rand() % 2001) / 1000.0 - 1.0);
    buf[2 * k] = ph; buf[2 * k + 1] = (uint16_t)lround(v);
  }
}
// ---- touch listener (rev 3): the samples come from --td-samples FILE (int16, ADC counts, one per sample tick, as
// msp_touch_rx.py model writes them) or, without a file, from noise with a 70.6 kHz burst train that is 12 dB
// stronger while --td-touch A:B (seconds after 'td on') says a finger is on. One block takes 10 ms of real time.
static FILE    *td_file = nullptr;
static double   td_touch_a = 1e9, td_touch_b = 1e9, td_t = 0, td_dt = 1.0 / 94316.0;
static uint64_t td_k = 0;
static timespec td_tb;
static bool     td_eof = false;
static void hw_td_start(uint16_t p) {
  td_dt = p / sim_smclk; td_t = 0; td_k = 0; logev("td_start", p);
  if (td_file) { rewind(td_file); td_eof = false; }
  clock_gettime(CLOCK_MONOTONIC, &td_tb);
}
static void hw_td_stop(void) { logev("td_stop", 0); }
static inline void hw_td_sync(void) {}
static inline uint8_t hw_td_trig(void) { return 0; }
static inline int16_t hw_td_read(void) {
  td_t += td_dt; td_k++;
  if (td_file) { int16_t v; if (fread(&v, 2, 1, td_file) == 1) return v; td_eof = true; return 2048; }
  double burst = fmod(td_t, 0.009) < 0.001 ? 1.0 : 0.0;
  double amp = (td_t >= td_touch_a && td_t < td_touch_b) ? 24.0 : 6.0;
  double v = 2048 + burst * amp * sin(2 * M_PI * 70600.0 * td_t) + 2.5 * ((rand() % 2001) / 1000.0 - 1.0) * 1.7;
  return (int16_t)lround(v);
}
static inline uint8_t uart_try_putc(uint8_t port, char c) { if (port == 0 && sim_fd >= 0) return write(sim_fd, &c, 1) == 1; return 1; }
static inline void hw_td_block_end(void) {       // real time: the block's samples took td_k x td_dt seconds
  if (td_file && !td_eof) return;                // a file is replayed as fast as the link takes it; after its end: 10 ms a block
  if (td_file) { usleep(10000); return; }
  timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
  double el = (t.tv_sec - td_tb.tv_sec) + (t.tv_nsec - td_tb.tv_nsec) * 1e-9, want = td_k * td_dt;
  if (want > el) usleep((useconds_t)((want - el) * 1e6));
}
static void hw_init(void);

#include "../MspTRX.ino"

static uint8_t dry_flag() { return dry; }
static void hw_init(void) { lfxt_ok = 1; clk_ok = 1; smclk_hz = hw_measure_smclk(); boot_cause = 0; }

static void sim_poll() {                         // the compare of the crystal timer
  uint64_t now = real_ticks();
  if (!ccifg && now > last_checked) {
    uint64_t T = (last_checked & ~0xFFFFULL) | cmp16;
    if (T <= last_checked) T += 0x10000;
    if (T <= now) { ccifg = true; match_tick = T; }
  }
  last_checked = now > last_checked ? now : last_checked;
  if (ccifg && ccie) {
    ccifg = false; in_isr = true; isr_tick = match_tick;
    step_isr();
    in_isr = false;
  }
}

int main(int argc, char **argv) {
  const char *link = nullptr, *logp = nullptr;
  for (int i = 1; i < argc; i++) {
    if (!strcmp(argv[i], "--link") && i + 1 < argc) link = argv[++i];
    else if (!strcmp(argv[i], "--log") && i + 1 < argc) logp = argv[++i];
    else if (!strcmp(argv[i], "--smclk") && i + 1 < argc) sim_smclk = atof(argv[++i]);
    else if (!strcmp(argv[i], "--no-adg")) sim_adg = 0;
    else if (!strcmp(argv[i], "--half") && i + 1 < argc) sscanf(argv[++i], "%lf,%lf,%lf", &sim_half[0], &sim_half[1], &sim_half[2]);
    else if (!strcmp(argv[i], "--td-samples") && i + 1 < argc) { td_file = fopen(argv[++i], "rb"); if (!td_file) { perror("--td-samples"); return 1; } }
    else if (!strcmp(argv[i], "--td-touch") && i + 1 < argc) { sscanf(argv[++i], "%lf:%lf", &td_touch_a, &td_touch_b); }
  }
  clock_gettime(CLOCK_MONOTONIC, &sim_t0);
  sim_fd = posix_openpt(O_RDWR | O_NOCTTY);
  if (sim_fd < 0 || grantpt(sim_fd) || unlockpt(sim_fd)) { perror("pty"); return 1; }
  termios tio; tcgetattr(sim_fd, &tio); cfmakeraw(&tio); tcsetattr(sim_fd, TCSANOW, &tio);
  fcntl(sim_fd, F_SETFL, fcntl(sim_fd, F_GETFL) | O_NONBLOCK);
  const char *slave = ptsname(sim_fd);
  if (link) { unlink(link); if (symlink(slave, link)) perror("symlink"); }
  if (logp) sim_log = fopen(logp, "w");
  printf("MspTRX simulation on %s%s%s  (smclk %.0f Hz, ADG729 %s)\n", slave, link ? " = " : "", link ? link : "",
         sim_smclk, sim_adg ? "present" : "absent");
  fflush(stdout);
  trx_setup();
  double fed = 0; timespec tl; clock_gettime(CLOCK_MONOTONIC, &tl);
  for (;;) {
    timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    fed += ((t.tv_sec - tl.tv_sec) + (t.tv_nsec - tl.tv_nsec) * 1e-9) * 11520.0;   // 115200 baud = 11520 bytes / s
    tl = t;
    if (fed > 64) fed = 64;
    while (fed >= 1) {
      uint8_t c; ssize_t r = read(sim_fd, &c, 1);
      if (r != 1) break;
      fed -= 1;
      uint8_t w = rx_w[0], nx = (uint8_t)((w + 1) & (RXQ - 1));                   // as the receive interrupt
      if (nx == rx_r[0]) rx_lost++; else { rxq[0][w] = c; rx_w[0] = nx; }
    }
    trx_loop();
    sim_poll();
    usleep(50);
  }
}
