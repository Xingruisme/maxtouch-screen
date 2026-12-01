#!/usr/bin/env python3
"""
i2o frame (implant -> outside screen), 2026-11-24: a shorter frame than the i2i one of trx_psk_node, for the PER tests
on the tablet. 128 symbols instead of 256.

  i2i (trx 'cc4'):  preamble 32 | SFD 32 || header 20 (src 4, dst 4, type 4, power 4, frame no. 4) | payload 60 | CRC 16
                    64 uncoded + 96 info bits x 2 = 256 symbols
  i2o ('i2o'):      sync 32 || header 12 (src 4, type 4, frame no. 4) | payload 20 | CRC 16
                    32 uncoded + 48 info bits x 2 = 128 symbols

What changed and why
  - SFD dropped as a field. Its two jobs move into the 32-symbol sync word: marking the frame start, and (for ASK)
    showing the receiver every transmit level. The i2i preamble is 32 alternating symbols on air, which can do neither
    (it is periodic, and in 4-ASK it is one level only), so it is replaced, not kept.
  - Sync word SYNC_WORD = 0xEED09709, given as AIR STATES (1 = high), first state first. Read as 16 pairs it holds
    each 4-ASK level exactly 4 times (the level decoder's minimum for a per-frame level estimate, decode_trx_mfsk
    MIN_SYNC); read as 32 two-level symbols it is balanced 16 / 16. Aperiodic autocorrelation peak sidelobe 5 of 32
    (two-level) and 2.75 of 20 (four-level) - best of 30 million random arrangements (scratchpad sync_search.py).
    It starts on the full level.
  - Dst dropped (one receiver: the screen). Power dropped (no power-control loop towards the screen).
  - Payload 60 -> 20 bits. CRC-16 unchanged (same polynomial, stent_fec.with_crc / crc_ok, over header + payload).
  - Coding unchanged: rate-1/2 convolutional code K = 4 (17,13), zero-terminated and punctured to exactly 2 x 48 = 96
    symbols, body state = code bit, soft Viterbi (stent_fec.Fec(kind='cc4', n_info=48, interleave=False)).

No-preamble variant 'i2o_np' (2026-11-24, asked for the PER tests): the same frame WITHOUT the 32 sync symbols -
  i2o_np:           header 12 (src 4, type 4, frame no. 4) | payload 20 | CRC 16
                    48 info bits x 2 = 96 symbols, all coded, nothing known to the receiver
The receiver then has no known symbol: no level / threshold reference and no start mark in the frame. The frozen
decoders cannot decode it (both take their reference from the sync); decode_trx_nopre.py does, with the levels
estimated blind from the data symbols and the frame start taken from the known schedule (as the PER tests always did).

Short layout 'i2o_np8' (2026-12-01, asked for by the user; a SEPARATE frame type, chosen with --send i2o_np8):
  i2o_np8:          header 10 (src 3, type 3, frame no. 4) | payload 20 | CRC 8
                    38 info bits x 2 = 76 symbols, all coded, no preamble (38 four-level symbols in 4-ASK)
  - CRC-8, polynomial 0x2F (x^8 + x^5 + x^3 + x^2 + x + 1), start value 0xFF, MSB first, over header + payload.
    On this frame length it catches every error of up to 3 bits (checked by enumeration); of the others it misses
    about 1 in 256 - the CRC-16 of the frames above misses about 1 in 65536. A decoder that tries several
    alignments per frame and keeps the one whose CRC passes gets that many more chances for a wrong frame to pass.
  - The payload is left at 20 bits (not asked to change). Same code as above with n_info = 38.
  - i2o and i2o_np are unchanged, and every existing recording decodes as before.

Rate-2/3 layouts (2026-12-01, asked for by the user; two more SEPARATE frame types, header 3 | 3 | 4, payload 16):
  i2o_r23_p4c4:     preamble 4 (uncoded, air states 1101) || header 10 | payload 16 | CRC 4
                    4 + 30 info bits -> 46 code bits = 50 symbols (25 four-level symbols in 4-ASK)
  i2o_r23_c8:       header 10 | payload 16 | CRC 8
                    34 info bits -> 52 code bits = 52 symbols (26 four-level symbols), no preamble
  - Code: the same K = 4 (17,13) code, zero-terminated, punctured evenly by stent_fec.Fec itself (n_air) to 46 / 52
    bits. 1.5 x 30 = 45 and 1.5 x 34 = 51 are odd and 4-ASK carries two code bits per symbol, so each layout keeps
    one more code bit: rates 30/46 and 34/52 = 0.65. Lightest code word 3 (rate 1/2 above: 5), by enumeration.
  - Preamble 1101: in 4-ASK the full level, then OFF; in OOK on on off on. Four states are no level or timing
    reference for the sync-referenced decoders and no frame mark either (random data shows the same two 4-ASK
    symbols once in 16 positions), so these frames go to the blind decoder, which skips the preamble states
    (blind_only()). No decoder uses the preamble yet.
  - CRC-4: polynomial 0x3 (x^4 + x + 1), start value 0xF. Of wrong decodes it passes about 1 in 16.
  i2o_r12_c8:       header 10 | payload 16 | CRC 8   (third experimental frame, 2026-12-01)
                    34 info bits x 2 = 68 code bits = 68 symbols (34 four-level symbols), no preamble
  - The same header, payload and CRC as i2o_r23_c8 at rate 1/2 (the code of i2o / i2o_np with n_info = 34), so that
    the two differ in the code rate only. Compared offline with frame_compare.py.
  i2o_r12_c8_il:    i2o_r12_c8 with BIT INTERLEAVING (2026-12-01, asked for by the user; a SEPARATE frame type so that
                    it can be compared with i2o_r12_c8, chosen with --send i2o_r12_c8_il)
  - Everything as i2o_r12_c8 (fields, CRC-8, code, 68 code bits = 34 four-level symbols, no preamble); the only change
    is the ORDER of the 68 code bits on air: stent_fec.Fec(interleave="rand"), the fixed pseudo-random permutation of
    trx_psk_node (seed 0x5EED + 68), applied after the convolutional code and undone before the Viterbi decoder - the
    paper's "convolution coding -> bit filling & interleaving" / "bit reordering -> Viterbi decoding". Random, not
    the 16-column block: trx_psk_node found that a block's regular spacing can line up with a periodic disturbance.
  - Same seed -> the same info bits as an i2o_r12_c8 session, frame for frame (only the air order differs), so the
    two sessions compare directly. Every decoder takes its code bits through make_fec (encode / decode), so the frozen
    trx-nopre-2 and adapt-1 / adapt-2 de-interleave without any change.
  - Offline estimate before building it (on the i2o_np chest sessions, reliability transplant): PER changed by about
    one frame either way - the failed frames there had 11-58 wrong code bits of 96 (whole-frame losses), not short
    bursts. The recording is the real test.

Nothing in trx_psk_node or in the frozen decoders is edited. register() adds the frames to trx_psk_link_v2's tables in
this process and wraps three lookups (make_fec, decode_trx_tablet.frame_layout, build_seq) so that the frozen
decoders see the i2o layouts. A session is one frame type - the frame types are not mixed in one recording or one
analysis: select(keys) names the session's frame type, and use() then sets the info length (trx_psk_link_v2.N_INFO:
48, or 38 for i2o_np8) and, for i2o_np8 only, lets stent_fec.with_crc / crc_ok compute the 8-bit CRC for the
session (the decoders call these two for 'the frame's CRC'; for every other frame type they are stent_fec's own).
A tool that never calls select() keeps the earlier behaviour and stops with a message if it meets an i2o_np8 frame.
"""
from __future__ import annotations

import numpy as np

import decode_trx_tablet as T                   # frozen; only called / wrapped

TV2, F = T.TV2, T.F
KEY = "i2o"
KEY_NP = "i2o_np"                               # the same frame without the sync word
KEY_NP8 = "i2o_np8"                             # short layout: header 3 | 3 | 4, payload 20, CRC-8, no sync word
SYNC_WORD = 0xEED09709
SYNC = np.array([(SYNC_WORD >> (31 - i)) & 1 for i in range(32)], np.uint8)     # air states, first state first
FIELDS = (("src", 4), ("type", 4), ("frame_no", 4), ("payload", 20), ("crc", 16))
N_INFO = sum(n for _, n in FIELDS)              # 48
N_CODED = 2 * N_INFO                            # 96
N_AIR = len(SYNC) + N_CODED                     # 128
N_INFO_I2I = TV2.N_INFO                         # 96
LABEL = "i2o short frame (sync 32 + 48 info bits, conv K=4)"
LABEL_NP = "i2o frame without preamble (48 info bits, conv K=4, 96 symbols)"
FIELDS8 = (("src", 3), ("type", 3), ("frame_no", 4), ("payload", 20), ("crc", 8))
N_INFO8 = sum(n for _, n in FIELDS8)            # 38
N_CODED8 = 2 * N_INFO8                          # 76
CRC8_POLY, CRC8_INIT = 0x2F, 0xFF
LABEL_NP8 = "i2o short frame without preamble (38 info bits, CRC-8, conv K=4, 76 symbols)"
NO_SYNC = np.zeros(0, np.uint8)


class I2OFec(F.Fec):
    nsync = len(SYNC)

    def __init__(self, quant=None):
        super().__init__(kind="cc4", n_info=N_INFO, interleave=False, quant=quant)

    def frame(self, u):
        """info (B, 48) -> the bits whose running XOR is the air state row [SYNC | code bits] (what build_seq expects)"""
        c = self.encode(u)
        s = np.concatenate([np.repeat(SYNC[None], c.shape[0], 0), c], 1)
        return s ^ np.concatenate([np.zeros((len(s), 1), np.uint8), s[:, :-1]], 1)


class I2ONoPreFec(I2OFec):
    nsync = 0

    def frame(self, u):
        """info (B, 48) -> the bits whose running XOR is the air state row [code bits] (no sync)"""
        s = self.encode(u)
        return s ^ np.concatenate([np.zeros((len(s), 1), np.uint8), s[:, :-1]], 1)


# ---- rate-2/3 layouts of 2026-12-01 (header 3 | 3 | 4, payload 16): the same K = 4 code punctured further
KEY_P4C4 = "i2o_r23_p4c4"                       # 4-state preamble | 30 info bits (CRC-4) -> 46 code bits
KEY_R23C8 = "i2o_r23_c8"                        # 34 info bits (CRC-8) -> 52 code bits, no preamble
KEY_R12C8 = "i2o_r12_c8"                        # the same 34 info bits at rate 1/2 -> 68 code bits, no preamble
KEY_R12C8_IL = "i2o_r12_c8_il"                  # i2o_r12_c8 with its 68 code bits interleaved (fixed random permutation)
PRE4 = np.array([1, 1, 0, 1], np.uint8)         # air states: 4-ASK MAX then OFF (full scale, then the off level);
#                                                 OOK / FSK on on off on
HDR334 = (("src", 3), ("type", 3), ("frame_no", 4))
# key: fields, sync states sent uncoded ahead of the code bits, code bits on air, CRC (bits, polynomial, start value)
LAYOUTS = {
    KEY:       dict(fields=FIELDS, sync=SYNC, n_air=N_CODED, crc=(16, None, None), label=LABEL),
    KEY_NP:    dict(fields=FIELDS, sync=NO_SYNC, n_air=N_CODED, crc=(16, None, None), label=LABEL_NP),
    KEY_NP8:   dict(fields=FIELDS8, sync=NO_SYNC, n_air=N_CODED8, crc=(8, CRC8_POLY, CRC8_INIT), label=LABEL_NP8),
    KEY_P4C4:  dict(fields=HDR334 + (("payload", 16), ("crc", 4)), sync=PRE4, n_air=46, crc=(4, 0x3, 0xF),
                    label="i2o rate-2/3 frame: preamble 4 + 30 info bits (CRC-4) -> 46 code bits, conv K=4 punctured"),
    KEY_R23C8: dict(fields=HDR334 + (("payload", 16), ("crc", 8)), sync=NO_SYNC, n_air=52, crc=(8, CRC8_POLY, CRC8_INIT),
                    label="i2o rate-2/3 frame without preamble: 34 info bits (CRC-8) -> 52 code bits, conv K=4 punctured"),
    KEY_R12C8: dict(fields=HDR334 + (("payload", 16), ("crc", 8)), sync=NO_SYNC, n_air=68, crc=(8, CRC8_POLY, CRC8_INIT),
                    label="i2o rate-1/2 frame without preamble: 34 info bits (CRC-8) -> 68 code bits, conv K=4"),
    KEY_R12C8_IL: dict(fields=HDR334 + (("payload", 16), ("crc", 8)), sync=NO_SYNC, n_air=68,
                       crc=(8, CRC8_POLY, CRC8_INIT), interleave="rand",
                       label="i2o rate-1/2 frame without preamble, bits interleaved: 34 info bits (CRC-8) -> 68 code "
                             "bits, conv K=4, random interleaver"),
}
KEYS = tuple(LAYOUTS)
LEGACY = (KEY, KEY_NP)                          # 48 info bits, CRC-16 of stent_fec: what use(True) always meant
BLIND_ONLY = (KEY_P4C4,)                        # a preamble too short to be a level / timing reference: these frames go
#                                                 to the blind decoder, which skips the preamble states


def fields(key=KEY):
    return LAYOUTS[key]["fields"]


def n_info(key=KEY):
    return sum(n for _, n in fields(key))


def n_code(key=KEY):
    return LAYOUTS[key]["n_air"]


def crc_len(key=KEY):
    return LAYOUTS[key]["crc"][0]


class LayoutFec(F.Fec):
    """any layout of LAYOUTS: K = 4 code, zero-terminated, punctured evenly to the layout's code bits (stent_fec.Fec's
    own n_air), body state = code bit, the layout's sync states uncoded in front"""

    def __init__(self, key, quant=None):
        super().__init__(kind="cc4", n_info=n_info(key), n_air=n_code(key),
                         interleave=LAYOUTS[key].get("interleave", False), quant=quant)
        self.sync = LAYOUTS[key]["sync"]
        self.nsync = len(self.sync)

    def frame(self, u):
        """info (B, n_info) -> the bits whose running XOR is the air state row [sync | code bits]"""
        s = self.encode(u)
        if self.nsync:
            s = np.concatenate([np.repeat(self.sync[None], s.shape[0], 0), s], 1)
        return s ^ np.concatenate([np.zeros((len(s), 1), np.uint8), s[:, :-1]], 1)


class I2ONoPre8Fec(LayoutFec):
    def __init__(self, quant=None):
        super().__init__(KEY_NP8, quant)


# ---- CRC-8 / CRC-4 of the newer layouts (the CRC-16 of the other frames is stent_fec's, untouched)
def crc_scalar(bits, nb, poly, init):
    r, top, mask = init, 1 << (nb - 1), (1 << nb) - 1
    for b in bits:
        fb = (1 if r & top else 0) ^ int(b)
        r = (r << 1) & mask
        if fb:
            r ^= poly
    return r


def crc8_scalar(bits, init=CRC8_INIT):
    return crc_scalar(bits, 8, CRC8_POLY, init)


_CRCM = {}


def crc_bits(msg, nb=8, poly=CRC8_POLY, init=CRC8_INIT):
    """(B, n) 0/1 -> (B, nb) CRC bits, MSB first (the CRC is affine in the message: crc = m M + c0)"""
    msg = np.atleast_2d(np.asarray(msg, np.uint8))
    n = msg.shape[1]
    if (n, nb, poly, init) not in _CRCM:
        tob = lambda v: np.array([(v >> (nb - 1 - i)) & 1 for i in range(nb)], np.uint8)       # noqa: E731
        M = np.array([tob(crc_scalar(np.eye(n, dtype=np.uint8)[i], nb, poly, 0)) for i in range(n)], np.uint8)
        _CRCM[(n, nb, poly, init)] = (M, tob(crc_scalar(np.zeros(n, np.uint8), nb, poly, init)))
    M, c0 = _CRCM[(n, nb, poly, init)]
    return ((msg.astype(np.int32) @ M) % 2).astype(np.uint8) ^ c0


def crc_pair(key):
    """(with_crc, crc_ok) of a layout, with stent_fec's signatures"""
    nb, poly, init = LAYOUTS[key]["crc"]
    if nb == 16:
        return _with_crc16, _crc16_ok

    def with_crc(msg):
        msg = np.atleast_2d(np.asarray(msg, np.uint8))
        return np.concatenate([msg, crc_bits(msg, nb, poly, init)], 1)

    def crc_ok(body):
        body = np.atleast_2d(body)
        return (crc_bits(body[:, :-nb], nb, poly, init) == body[:, -nb:]).all(1)
    return with_crc, crc_ok


def crc8_bits(msg):
    return crc_bits(msg, 8, CRC8_POLY, CRC8_INIT)


def with_crc8(msg):
    return crc_pair(KEY_NP8)[0](msg)


def crc8_ok(body):
    return crc_pair(KEY_NP8)[1](body)


_make_fec, _frame_layout, _build_seq = TV2.make_fec, T.frame_layout, TV2.build_seq
_with_crc16, _crc16_ok = F.with_crc, F.crc_ok
_SESSION = None                                 # select(): the session's frame type if it is one of the newer layouts


def _check(key):
    """one session = one frame type: stop before a frame is decoded with another layout's length and CRC"""
    want = key if key in KEYS and key not in LEGACY else None
    if want != _SESSION:
        raise RuntimeError(f"frame type '{key}' in a session set up for {_SESSION or 'the earlier frame types'}: "
                           "call i2o_frame.select(keys) with the recording's frame types first "
                           "(msp_trx_ber.py / ask_trx_ber.py do; a recording of the newer frame types cannot be "
                           "analysed by a tool that does not)")


def _mk(key, quant=None):
    if key in KEYS or _SESSION:
        _check(key)
    if key in KEYS and key not in LEGACY:
        return LayoutFec(key, quant)
    return I2OFec(quant) if key == KEY else I2ONoPreFec(quant) if key == KEY_NP else _make_fec(key, quant)


def _layout(key):
    if key in KEYS:
        return len(LAYOUTS[key]["sync"]), False, "bpsk", LAYOUTS[key]["sync"].copy()
    return _frame_layout(key)


def _build(send, rounds, seed, k):
    """trx_psk_link_v2.build_seq; for the newer layouts the same steps with that layout's info bits (random + its CRC)"""
    new = [x for x in send if x in KEYS and x not in LEGACY]
    if not new:
        return _build_seq(send, rounds, seed, k)
    if len(send) != 1:
        raise SystemExit(f"one frame type per session: got {list(send)}")
    key = send[0]
    _check(key)
    rng = np.random.default_rng([seed, k])
    enc = np.concatenate([rng.permutation(1) for _ in range(rounds)])
    u = crc_pair(key)[0](rng.integers(0, 2, (len(enc), n_info(key) - crc_len(key))).astype(np.uint8))
    ph = (np.cumsum(_mk(key).frame(u), 1) % 2).astype(np.uint8)
    length = np.full(len(enc), ph.shape[1])
    phase = ph.reshape(-1)
    flips = phase ^ np.concatenate([[0], phase[:-1]]).astype(np.uint8)
    return dict(keys=[key], enc=enc, start=np.concatenate([[0], np.cumsum(length)[:-1]]), length=length, u=u,
                phase=phase, flips=flips)


def register():
    for key, lay in LAYOUTS.items():
        TV2.ENCODINGS[key] = (dict(kind="cc4", n_info=n_info(key), interleave=lay.get("interleave", False)), False,
                              lay["label"])
        TV2.DECODERS[key] = (key, None, lay["label"])
    TV2.make_fec = _mk
    TV2.build_seq = _build
    T.frame_layout = _layout


def select(keys):
    """name the session's frame types (one type per session); call before use()"""
    global _SESSION
    keys = [keys] if isinstance(keys, str) else list(keys)
    new = sorted({x for x in keys if x in KEYS and x not in LEGACY})
    if new and len(set(keys)) > 1:
        raise SystemExit(f"one frame type per session / analysis: got {sorted(set(keys))}")
    _SESSION = new[0] if new else None
    use(bool(set(keys) & set(KEYS)))


def use(on=True):
    """info length and CRC of the session: 48 + CRC-16 (i2o, i2o_np), the selected newer layout's (after select()),
    or back to 96 + CRC-16 (i2i)"""
    key = _SESSION if on else None
    TV2.N_INFO = (n_info(key) if key else N_INFO) if on else N_INFO_I2I
    F.with_crc, F.crc_ok = crc_pair(key) if key else (_with_crc16, _crc16_ok)


def blind_only(key):
    """True for a frame whose preamble is too short for the sync-referenced decoders"""
    return key in BLIND_ONLY


def pack(src, ftype, frame_no, payload, key=KEY):
    """field values -> the frame's info bits (MSB first per field, the layout's CRC appended)"""
    bits = []
    for v, (name, n) in zip((src, ftype, frame_no, payload), fields(key)[:-1]):
        if not 0 <= v < 1 << n:
            raise ValueError(f"{name} = {v} does not fit {n} bits")
        bits += [(v >> (n - 1 - i)) & 1 for i in range(n)]
    return crc_pair(key)[0](np.array(bits, np.uint8))[0]


def unpack(bits, key=KEY):
    bits, out, i = np.asarray(bits, np.uint8), {}, 0
    for name, n in fields(key)[:-1]:
        out[name] = int("".join(map(str, bits[i:i + n])), 2)
        i += n
    out["crc_ok"] = bool(crc_pair(key)[1](bits)[0])
    return out


def describe(key=KEY):
    ni, nc, ns = n_info(key), n_code(key), len(LAYOUTS[key]["sync"])
    body = " | ".join(f"{n} {b}" for n, b in fields(key)) + f" = {ni} info bits -> {nc} coded"
    if key == KEY:
        return f"i2o frame: sync {ns} (0x{SYNC_WORD:08X}, uncoded) | {body}; {N_AIR} symbols"
    if key == KEY_NP:
        return f"i2o frame without preamble: {body}; {nc} symbols (no sync, nothing uncoded)"
    if key == KEY_NP8:
        return f"i2o short frame without preamble: {body}; {nc} symbols (no sync, nothing uncoded, CRC-8)"
    pre = f"preamble {ns} ({''.join(map(str, LAYOUTS[key]['sync']))}, uncoded) | " if ns else ""
    rate = "1/2" if nc == 2 * ni else "2/3"
    il = LAYOUTS[key].get("interleave")
    return (f"i2o rate-{rate} frame: {pre}{body} (code rate {ni}/{nc} = {ni / nc:.2f}); {ns + nc} symbols"
            + ("" if ns else " (no preamble)")
            + (f"; code bits INTERLEAVED ({'random' if il == 'rand' else il} permutation)" if il else ""))



if __name__ == "__main__":
    register(); use()
    print(describe())
    rng = np.random.default_rng(1)
    u = pack(3, 1, 7, 0xABCDE)
    print("pack / unpack:", unpack(u))
    f = I2OFec()
    st = np.cumsum(f.frame(u), 1)[0] % 2
    assert np.array_equal(st[:32], SYNC) and len(st) == N_AIR
    d = T.code_soft(KEY, 2.0 * st - 1)          # state soft values (positive = state 1) -> code-bit soft (positive = 0)
    assert np.array_equal(d, 1.0 - 2.0 * st[32:])
    print("noiseless decode:", T.decode_frame(KEY, d, u))
    print("noisy decode    :", T.decode_frame(KEY, d + rng.normal(0, 0.8, N_CODED), u))
    print(describe(KEY_NP))
    st = np.cumsum(I2ONoPreFec().frame(u), 1)[0] % 2
    assert len(st) == N_CODED == TV2.air_len(KEY_NP) and np.array_equal(st, f.encode(u)[0])
    d = T.code_soft(KEY_NP, 2.0 * st - 1)
    print("no preamble, noiseless decode:", T.decode_frame(KEY_NP, d, u))
    # short layout: 38 info bits, CRC-8
    select([KEY_NP8])
    print(describe(KEY_NP8))
    u8 = pack(5, 2, 9, 0xABCDE, KEY_NP8)
    assert len(u8) == N_INFO8 == TV2.N_INFO and F.crc_ok(u8)[0]
    print("pack / unpack:", unpack(u8, KEY_NP8))
    st = np.cumsum(I2ONoPre8Fec().frame(u8), 1)[0] % 2
    assert len(st) == N_CODED8 == TV2.air_len(KEY_NP8)
    d = T.code_soft(KEY_NP8, 2.0 * st - 1)
    print("short, noiseless decode:", T.decode_frame(KEY_NP8, d, u8))
    print("short, noisy decode    :", T.decode_frame(KEY_NP8, d + rng.normal(0, 0.8, N_CODED8), u8))
    seq = TV2.build_seq([KEY_NP8], 50, 1027, 15)
    assert seq["u"].shape == (50, N_INFO8) and F.crc_ok(seq["u"]).all() and len(seq["phase"]) == 50 * N_CODED8
    bad = seq["u"].copy(); bad[:, 3] ^= 1
    assert not F.crc_ok(bad).any()
    for key in (KEY_P4C4, KEY_R23C8, KEY_R12C8):    # rate 2/3, and the same 34 info bits at rate 1/2
        select([key])
        print(describe(key))
        uu = pack(5, 2, 9, 0xABCD, key)
        f2 = LayoutFec(key)
        assert len(uu) == n_info(key) == TV2.N_INFO and F.crc_ok(uu)[0] and TV2.air_len(key) % 2 == 0
        st = np.cumsum(f2.frame(uu), 1)[0] % 2
        assert len(st) == TV2.air_len(key) and np.array_equal(st[:f2.nsync], LAYOUTS[key]["sync"])
        d = T.code_soft(key, 2.0 * st - 1)        # strips the preamble states itself
        print("  pack / unpack:", unpack(uu, key))
        print("  noiseless decode:", T.decode_frame(key, d, uu), " noisy:", T.decode_frame(key, d + rng.normal(0, 0.6, n_code(key)), uu))
        seq = TV2.build_seq([key], 50, 1027, 15)
        assert seq["u"].shape == (50, n_info(key)) and F.crc_ok(seq["u"]).all() and len(seq["phase"]) == 50 * TV2.air_len(key)
    # interleaved twin: same info bits for the same seed, same code bits in another order, decodes back
    select([KEY_R12C8])
    s0, c0 = TV2.build_seq([KEY_R12C8], 50, 1027, 15), T.code_bits(KEY_R12C8, pack(5, 2, 9, 0xABCD, KEY_R12C8))[0]
    select([KEY_R12C8_IL])
    print(describe(KEY_R12C8_IL))
    s1, c1 = TV2.build_seq([KEY_R12C8_IL], 50, 1027, 15), T.code_bits(KEY_R12C8_IL, pack(5, 2, 9, 0xABCD, KEY_R12C8_IL))[0]
    perm = LayoutFec(KEY_R12C8_IL).perm
    assert np.array_equal(s0["u"], s1["u"]) and not np.array_equal(s0["phase"], s1["phase"])
    assert perm is not None and np.array_equal(c1, c0[perm])
    uu = pack(5, 2, 9, 0xABCD, KEY_R12C8_IL)
    d = T.code_soft(KEY_R12C8_IL, 2.0 * (np.cumsum(LayoutFec(KEY_R12C8_IL).frame(uu), 1)[0] % 2) - 1)
    assert T.decode_frame(KEY_R12C8_IL, d, uu)[2][KEY_R12C8_IL]["info_err"] == 0
    print("  same info bits as i2o_r12_c8 for the same seed, code bits = i2o_r12_c8's in the interleaver's order, "
          "noiseless decode 0 errors")
    select([KEY_NP])
    assert TV2.N_INFO == N_INFO and F.crc_ok is _crc16_ok and unpack(u)["crc_ok"]
    print("back to i2o_np: 48 info bits, CRC-16")
