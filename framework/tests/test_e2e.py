"""End-to-end protection. The expected values are the examples of AUTOSAR R25-11: "E2E Protocol
Specification" (document 849) and "Specification of CRC Routines" (document 16)."""

import pytest
import yaml
from cantools.database.can import Message, Signal
from cantools.database.conversion import BaseConversion

from ecu_smoke.can import crc
from ecu_smoke.can.formula import Formula
from ecu_smoke.can.protection import AUTOSAR, STANDARD, Place, Protector
from ecu_smoke.errors import SpecError
from ecu_smoke.simulation.world import DEMO
from ecu_smoke.spec.models import OwnProfile, Protection

HEX = bytes.fromhex


def signal(name, start, length, big=False):
    order = "big_endian" if big else "little_endian"
    raw = BaseConversion.factory(1, 0, None, False)
    return Signal(name, start, length, order, conversion=raw)


def protector(profile, length=8, signals=(), own=None, folder=None, **config):
    message = Message(0x123, "Msg", length, list(signals))
    config = Protection.model_validate({"profile": profile, **config})
    own = {k: OwnProfile.model_validate(v) for k, v in (own or {}).items()}
    return Protector(message, config, own, *([folder.joinpath] if folder else []))


# ---- CRC


BYTES = ["00000000", "F20183", "0FAA0055", "00FF5511", "332255AABBCCDDEEFF", "926B55", "FFFFFFFF"]


@pytest.mark.parametrize(
    ("function", "check", "results"),
    [
        (crc.CRC8_J1850, 0x4B, "59 37 79 B8 CB 8C 74"),
        (crc.CRC8_H2F, 0xDF, "12 C2 C6 77 11 33 6C"),
        (crc.CRC16, 0x29B1, "84C0 D374 2023 B8F9 F53F 0745 1D0F"),
        (crc.Crc(16, 0x8005, 0, 0, True), 0xBB3D, "0000 C2E1 0BE3 6CCF AE98 E24E 9401"),
        (
            crc.Crc(32, 0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF, True),
            0xCBF43926,
            "2144DF1C 24AB9D77 B6C9B287 32A06212 B0AE863D 9CDEA29B FFFFFFFF",
        ),
        (
            crc.CRC32_P4,
            0x1697D06A,
            "6FB32240 4F721A25 20662DF8 9BD7996E A65A343D EE688A78 FFFFFFFF",
        ),
        (
            crc.CRC32_J1939,
            0x4DB36B68,
            "FFD18D4D 22E39B5D 1E7F978E E3574865 09ADD524 93057FCD 00000000",
        ),
        (
            crc.CRC64,
            0x995DC9BBDF1939FA,
            "F4A586351E1B9F4B 319C27668164F1C6 54C5D0F7667C1575 A63822BE7E0704E6"
            " 701ECEB219A8E5D5 5FAA96A9B59F3E4E FFFFFFFF00000000",
        ),
    ],
)
def test_crc(function, check, results):
    assert function(b"123456789") == check
    expected = [int(x, 16) for x in results.split()]
    assert [function(HEX(x)) for x in BYTES] == expected


# ---- The examples of every profile

ID = {"data_id": 0x0A0B0C0D}
LIST = {"data_ids": list(range(1, 17))}
CLIENT = ID | {"source_id": 0x0123456}
RESPONSE = CLIENT | {"message_type": "response"}
ERROR = RESPONSE | {"message_result": "error"}
EXAMPLES = [
    ("e2e-p01", {"data_id": 0x123}, 0, "CC 00 000000000000"),
    ("e2e-p01", {"data_id": 0x123}, 1, "91 01 000000000000"),
    ("e2e-p01", {"data_id": 0x123, "data_id_mode": "alternating"}, 0, "CE 00 000000000000"),
    ("e2e-p01", {"data_id": 0x123, "data_id_mode": "alternating"}, 1, "02 01 000000000000"),
    ("e2e-p01", {"data_id": 0x23, "data_id_mode": "low"}, 0, "CE 00 000000000000"),
    ("e2e-p01", {"data_id": 0x23, "data_id_mode": "low"}, 1, "93 01 000000000000"),
    ("e2e-p01", {"data_id": 0x123, "data_id_mode": "nibble"}, 0, "2A 10 000000000000"),
    ("e2e-p01", {"data_id": 0x123, "data_id_mode": "nibble"}, 1, "77 11 000000000000"),
    *(
        (profile, LIST, counter, f"{checksum} {counter:02X} 000000000000")
        for profile in ("e2e-p02", "e2e-p22")
        for counter, checksum in enumerate(
            "0E 1B 98 31 0D 18 9B 65 08 1D 9E 37 0B 1E 9D CD".split()
        )
    ),
    ("e2e-p22", LIST | {"offset": 64}, 1, "0000000000000000 14 01 000000000000"),
    ("e2e-p04", ID, 0, "0010 0000 0A0B0C0D 862B0556 00000000"),
    ("e2e-p04", ID | {"offset": 64}, 0, "0000000000000000 0018 0000 0A0B0C0D 69D7502E 00000000"),
    ("e2e-p05", {"data_id": 0x1234}, 0, "1CCA 00 0000000000"),
    ("e2e-p05", {"data_id": 0x1234, "offset": 64}, 0, "0000000000000000 2891 00 0000000000"),
    ("e2e-p06", {"data_id": 0x1234}, 0, "B155 0008 00 000000"),
    ("e2e-p06", {"data_id": 0x1234, "offset": 64}, 0, "0000000000000000 4EB7 0010 00 000000"),
    ("e2e-p07", ID, 0, "1FB2E737FCEDBCD9 00000018 00000000 0A0B0C0D 00000000"),
    (
        "e2e-p07",
        ID | {"offset": 64},
        0,
        "0000000000000000 17F7C817323865A8 00000020 00000000 0A0B0C0D 00000000",
    ),
    ("e2e-p08", ID, 0, "41494E52 00000014 00000000 0A0B0C0D 00000000"),
    (
        "e2e-p08",
        ID | {"offset": 64},
        0,
        "0000000000000000 E891E5A8 0000001C 00000000 0A0B0C0D 00000000",
    ),
    ("e2e-p11", {"data_id": 0x123}, 0, "CC 00 000000000000"),
    ("e2e-p11", {"data_id": 0x123}, 1, "91 01 000000000000"),
    ("e2e-p11", {"data_id": 0x123, "data_id_mode": "nibble"}, 0, "2A 10 000000000000"),
    ("e2e-p11", {"data_id": 0x123, "data_id_mode": "nibble"}, 1, "77 11 000000000000"),
    (
        "e2e-p11",
        {"data_id": 0x123, "data_id_mode": "nibble", "offset": 64},
        0,
        "0000000000000000 7D 10 000000000000",
    ),
    ("e2e-p44", ID, 0, "0010 0000 0A0B0C0D 862B0556 00000000"),
    ("e2e-p44", ID | {"offset": 64}, 0, "0000000000000000 0018 0000 0A0B0C0D 69D7502E 00000000"),
    # The tables have the bytes of the checksum the other way round, and 87 for 78.
    ("e2e-p76", {}, 0, "00 7D5350C5 0001020304050607"),
    ("e2e-p76", {}, 0, "00 273A71D7 123456789ABCDEF0"),
    *(
        example
        for profile in ("e2e-p04m", "e2e-p44m")
        for example in (
            (profile, CLIENT, 0, "0014 0000 0A0B0C0D AE674CA0 00123456 00000000"),
            (profile, RESPONSE, 0, "0014 0000 0A0B0C0D 85257619 40123456 00000000"),
            (profile, ERROR, 0, "0014 0000 0A0B0C0D 2345570F 50123456 00000000"),
        )
    ),
    *(
        ("e2e-p07m", config, 0, f"{checksum} 0000001C 00000000 0A0B0C0D {client} 00000000")
        for config, checksum, client in (
            (CLIENT, "AE96A7D0A5017594", "00123456"),
            (RESPONSE, "A62D6486E83F2CAF", "40123456"),
            (ERROR, "09D9E80C47343202", "50123456"),
        )
    ),
    *(
        ("e2e-p08m", config, 0, f"{checksum} 00000018 00000000 0A0B0C0D {client} 00000000")
        for config, checksum, client in (
            (CLIENT, "6DF05EBA", "00123456"),
            (RESPONSE, "46B26403", "40123456"),
            (ERROR, "E0D24515", "50123456"),
        )
    ),
]


@pytest.mark.parametrize(("profile", "config", "counter", "expected"), EXAMPLES)
def test_example_of_autosar(profile, config, counter, expected):
    expected = HEX(expected)
    p = protector(profile, len(expected), **config)
    data = bytes(8) if profile != "e2e-p76" else expected[5:]
    message = bytes(len(expected) - len(data)) + data
    assert p.protect(message, counter).hex(" ") == expected.hex(" ")
    assert p.wrong(expected) == ""


def test_every_profile_has_an_example():
    assert {x[0] for x in EXAMPLES} == set(AUTOSAR)


# ---- What a sender can do wrong


def settings(profile):
    known = AUTOSAR[profile]
    if known.list:
        return LIST
    if not known.id_bits:
        return {}
    more = {"source_id": 5} if known.message else {}
    return {"data_id": 0x0123} | more


@pytest.mark.parametrize("profile", AUTOSAR)
def test_every_error_is_found(profile):
    size = max(AUTOSAR[profile].size + 4, 8)
    p = protector(profile, size, **settings(profile))
    content = bytes(range(0x11, 0x11 + size))
    for counter in (p.lowest, p.lowest + 1, p.highest):
        right = p.protect(content, counter)
        assert p.wrong(right) == "" and p.counter_of(right) == counter
        assert p.protect(right, counter) == right  # nothing else depends on the old protection
        assert "checksum" in p.wrong(p.protect(content, counter, "checksum"))
        if not p.cannot("data_id"):
            assert p.wrong(p.protect(content, counter, "data_id"))
        if not p.cannot("length_field"):
            assert "length" in p.wrong(p.protect(content, counter, "length_field"))
        for i in range(AUTOSAR[profile].only_payload, size):  # any changed byte
            changed = right[:i] + bytes([right[i] ^ 0x10]) + right[i + 1 :]
            assert p.wrong(changed), i
    assert p.wrong(right[:-1]) == f"{size - 1} bytes instead of {size}"


@pytest.mark.parametrize("mode", ["both", "alternating", "low", "nibble"])
@pytest.mark.parametrize("counter", range(15))
def test_another_data_id_changes_every_message(mode, counter):
    p = protector("e2e-p01", data_id=0x23, data_id_mode=mode)
    assert p.wrong(p.protect(bytes(8), counter, "data_id"))


def test_counter():
    p = protector("e2e-p01", data_id=1)
    assert [p.next(None), p.next(0), p.next(14), p.next(3, 5), p.next(12, 5)] == [0, 1, 0, 8, 2]
    assert [p.distance(14, 0), p.distance(3, 3), p.distance(2, 1)] == [1, 0, 14]
    assert p.wrong(HEX("00 0F 000000000000")) == "counter 15, but it goes from 0 to 14"


# ---- Places


def test_places():
    assert Place.at(8, 16).read(HEX("00 34 12")) == 0x1234
    assert Place.at(8, 16, True).read(HEX("00 12 34")) == 0x1234
    for big, start in ((False, 4), (True, 3)):
        s = signal("X", start, 12, big)
        data = Message(1, "M", 4, [s]).encode({"X": 0xABC})
        assert Place.of(s).read(data) == 0xABC
        changed = bytearray(data)
        Place.of(s).write(changed, 0x123)
        assert Message(1, "M", 4, [s]).decode(bytes(changed)) == {"X": 0x123}


def test_signals_say_where_counter_and_checksum_are():
    signals = [signal("Chk", 56, 8), signal("Cnt", 4, 4)]
    p = protector("e2e-p01", signals=signals, data_id=0x123, checksum="Chk", counter="Cnt")
    data = p.protect(HEX("00 22 33 44 55 66 77 88"), 5)
    assert data == HEX("50 22 33 44 55 66 77") + bytes([crc.CRC8_P01(HEX("2301") + data[:7])])
    p = protector(
        "e2e-p01", signals=signals, data_id=0x123, checksum="Chk", counter="Cnt",
        data_id_mode="nibble",
    )  # fmt: skip
    assert p.protect(bytes(8), 5)[0] == 0x51  # beside the counter


def test_byte_order_is_that_of_the_profile():
    """A database often gives the checksum the byte order of the other signals."""
    for big, start in ((False, 0), (True, 7)):
        signals = [signal("Chk", start, 16, big)]
        p = protector("e2e-p05", signals=signals, data_id=0x1234, checksum="Chk")
        assert p.protect(bytes(8), 0) == HEX("1CCA000000000000")


def test_only_a_part_is_protected():
    p = protector("e2e-p05", 16, data_id=0x1234, first_byte=4, last_byte=11)
    data = p.protect(bytes([0xAA] * 4 + [0] * 8 + [0xAA] * 4), 0)
    assert data == HEX("AAAAAAAA 1CCA 00 0000000000 AAAAAAAA")
    assert str(p) == "e2e-p05, bytes 4 to 11, checksum in bytes 4 to 5, counter in byte 6, 0 to 255"


@pytest.mark.parametrize(
    ("profile", "config", "reason"),
    [
        ("e2e-p03", {}, "no profile e2e-p03. There are: own, alive"),
        ("e2e-p01", {}, "needs `data_id`"),
        ("e2e-p01", {"data_id": 0x12345}, "can have 16 bits"),
        ("e2e-p01", {"data_id": 0x123, "data_id_mode": "low"}, "can have 8 bits"),
        ("e2e-p01", {"data_id": 0x1234, "data_id_mode": "nibble"}, "can have 12 bits"),
        ("e2e-p01", {"data_id": 1, "data_ids": [1]}, "either `data_id` or `data_ids`"),
        ("e2e-p11", {"data_id": 1, "data_id_mode": "low"}, "does not belong to e2e-p11"),
        ("e2e-p02", {"data_id": 1}, "`data_ids` with 16 numbers"),
        ("e2e-p02", {"data_ids": [0x100] * 16}, "can have 8 bits"),
        ("e2e-p04", {"data_id": 1}, "needs 12 to 4096 bytes, but 8 bytes are protected"),
        ("e2e-p05", {"data_id": 1, "offset": 4}, "in bits, as in AUTOSAR"),
        ("e2e-p05", {"data_id": 1, "last_byte": 8}, "bytes 0 to 8 are not in its 8 bytes"),
        ("e2e-p05", {"data_id": 1, "checksum": "Chk"}, "the checksum in bytes 0 to 1, but Chk"),
        ("e2e-p05", {"data_id": 1, "counter": "Nothing"}, "no signal Nothing"),
        ("e2e-p05", {"data_id": 1, "source_id": 1}, "has no source ID"),
        ("e2e-p05", {"data_id": 1, "values": {"A": 1}}, "`values` do not belong"),
        ("e2e-p76", {"data_id": 1}, "has no data ID"),
        ("e2e-p76", {"offset": 8}, "begins with its header"),
        ("sum", {}, "name the signal of the `checksum`"),
        ("sum", {"checksum": "Chk", "offset": 8}, "`offset` only belongs"),
        ("own", {"checksum": "Chk"}, "own needs Key in `values`"),
        ("alive", {"checksum": "Chk", "counter": "Cnt"}, "calculates no checksum"),
        ("alive", {}, "name the signal of the `counter`"),
        ("alive", {"counter": "Cnt"}, "from 0 to 20, but it has 4 bits"),
        ("broken", {"checksum": "Chk"}, "there is no byte 9"),
        ("code", {"checksum": "Chk"}, "There is no file 'nothing.py'"),
    ],
)
def test_wrong_settings(profile, config, reason):
    own = {
        "own": {"formula": "sum(data, Key)"},
        "alive": {"counter_max": 20},
        "broken": {"formula": "byte(9)"},
        "code": {"python": "nothing.py:x"},
    }
    signals = [signal("Chk", 8, 8), signal("Cnt", 0, 4)]
    with pytest.raises(SpecError) as error:
        protector(profile, 8, signals, own, **config)
    assert str(error.value).startswith("protection of Msg: ") and reason in str(error.value)


def test_method_profiles_need_a_source():
    with pytest.raises(SpecError, match="needs `source_id`"):
        protector("e2e-p04m", 20, data_id=1)
    with pytest.raises(SpecError, match="only a response"):
        protector("e2e-p04m", 20, data_id=1, source_id=1, message_result="error")


# ---- Protection of a manufacturer


FRAME = HEX("00 25 01 02 03 04 05 06")
OEM = "crc8(0x2F, 0xFF, 0xFF, data, DataID >> 8, DataID)"


def own(formula, **config):
    signals = [signal("Chk", 0, 8), signal("Cnt", 8, 4), signal("Speed", 16, 16)]
    config = {"checksum": "Chk", "counter": "Cnt"} | config
    return protector("own", 8, signals, {"own": {"formula": formula, "counter_max": 14}}, **config)


def test_formula_of_a_manufacturer():
    p = own(OEM, data_id=0x1234)
    data = p.protect(FRAME, 5)
    assert data[0] == crc.CRC8_H2F(FRAME[1:] + HEX("1234")) and p.wrong(data) == ""
    assert p.wrong(p.protect(FRAME, 5, "data_id"))
    assert (p.cannot("data_id"), p.cannot("length_field")) == (
        "",
        "own of Msg has no field for the length",
    )
    assert own("sum(data)").cannot("data_id") == "Msg has no data ID"


def test_a_formula_knows_signals_and_values():
    p = own("Speed + Counter + sum(Key) + id + length + frame[0]", values={"Key": [1, 2]})
    assert p.protect(FRAME, 5)[0] == (0x0201 + 5 + 3 + 0x123 + 8) & 0xFF


def test_a_counter_without_a_checksum_and_the_other_way_round():
    signals = [signal("Cnt", 0, 8), signal("Chk", 56, 8)]
    alive = {"alive": {"counter_min": 1, "counter_max": 9}}
    p = protector("alive", 8, signals, alive, counter="Cnt")
    assert [p.next(None), p.next(9), p.cannot("checksum")] == [1, 1, "Msg has no checksum"]
    assert p.wrong(p.protect(bytes(8), 3)) == ""
    p = protector("xor", 8, signals, checksum="Chk")
    assert p.protect(FRAME, 0)[7] == 0x25 ^ 1 ^ 2 ^ 3 ^ 4 ^ 5
    assert p.cannot("counter") == "Msg has no counter"


def test_a_python_function(tmp_path):
    (tmp_path / "oem.py").write_text(
        "def checksum(data, values):\n"
        "    return sum(data) + values['DataID'] * values['Counter'] + values['Add']\n"
        "def broken(data, values):\n    return 1 // 0\n"
    )
    signals = [signal("Chk", 0, 8), signal("Cnt", 8, 4)]
    config = {"checksum": "Chk", "counter": "Cnt", "data_id": 3, "values": {"Add": 7}}
    code = {"own": {"python": "oem.py:checksum"}}
    p = protector("own", 8, signals, code, tmp_path, **config)
    assert p.protect(bytes(8), 5)[0] == 5 + 15 + 7
    for name, reason in (("broken", "ZeroDivisionError"), ("none", "no function none")):
        p = protector("own", 8, signals, {"own": {"python": f"oem.py:{name}"}}, tmp_path, **config)
        with pytest.raises(SpecError, match=reason):
            p.protect(bytes(8), 5)


def test_checksum_with_three_bits():
    """TSC1 of J1939: the checksum shares a byte with the counter."""
    signals = [signal("Cnt", 24, 4), signal("Chk", 28, 4)]
    p = protector("j1939-tsc1", 4, signals, checksum="Chk", counter="Cnt")
    data = p.protect(HEX("01 02 03 00"), 6)
    total = 1 + 2 + 3 + 6 + 0x23 + 0x01
    assert data[3] == 6 | (((total >> 6 & 3) + (total >> 3) + total) & 7) << 4


@pytest.mark.parametrize("name", STANDARD)
def test_standard_formulas(name):
    wide = {"crc16-ccitt": 16, "crc32-ethernet": 32}.get(name, 8)
    p = protector(name, 13, [signal("Chk", 72, wide)], checksum="Chk")
    text = b"123456789" + bytes(4)
    known = {
        "crc8-j1850": 0x4B, "crc8-07": 0xF4, "crc16-ccitt": 0x29B1, "crc32-ethernet": 0xCBF43926,
        "sum": 0xDD, "inverted-sum": 0x22, "xor": 0x31,
    }  # fmt: skip
    p.last = 8 + wide // 8  # as if the message ended there
    if name in known:
        assert p.checksum.read(p.protect(text, 0)) == known[name]


# ---- The language


def value(text, frame="010203F4", **names):
    data = HEX(frame)
    return Formula(text)(data, data, 0x123, names)


BITWISE = """
    # as it is often written in C
    c = 0xFF
    for b in data:
        c ^= b
        for i in range(8):
            if c & 0x80:
                c = (c << 1 ^ 0x1D) & 0xFF
            else:
                c <<= 1

    return c ^ 0xFF
"""


@pytest.mark.parametrize(
    ("text", "result"),
    [
        (BITWISE, crc.CRC8_J1850(HEX("010203F4"))),
        ("sum(nibbles(byte(3), 0x21))", 15 + 4 + 2 + 1),
        ("reversed(frame)[0]", 0xF4),
        ("sum(frame[1:3]) + sum(frame[:-1]) + len(data)", 5 + 6 + 4),
        ("sum(bytes(1, 2))", 5),
        ("pick(Counter, 7, 8)", 8),
        ("T = [4, 5, 6]\nT[Counter]", 4),
        ("where(frame[0] == 1, 5, 6) if Counter > 2 and not 0 else 0", 5),
        ("0x8000000000000000 >> 63", 1),
        ("1 << 100", 0),
        ("1 // 0", 0),
        ("(-sum(data)) & 0xFF", 6),
        ("~sum(data) & 0xFF", 5),
        ("crc16r(0x8005, 0, 0, data) == 0 or 7 <= 7", 1),
    ],
)
def test_formula(text, result):
    assert value(text, Counter=3) == result


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "write how"),
        ("sum(data", "cannot be read"),
        ("sum(data) / 2", "write //"),
        ("0.5", "whole numbers"),
        ("data[0]", "write frame[1]"),
        ("frame[4]", "ends at 3"),
        ("x = 1", "last line must be the result"),
        ("sum(data)\n1", "line 1: only the last line"),
        ("data = 1\n1", "has a meaning already"),
        ("import os\n1", "line 1 is not supported"),
        ("data.hex()", "not supported"),
        ("[x for x in data]", "not supported"),
        ("2 ** 99999999", "not supported"),
        ("__import__(1)", "no function __import__"),
        ("sum", "sum is a function"),
        ("crc8(data)", "needs the polynomial"),
        ("crc8(0x11D, 0, 0, data)", "8 bits"),
        ("crc8(0x1D, 0, 0, 0x1234, data)", "0x34, 0x12"),
        ("byte(1, 2)", "byte(3)"),
        ("bytes(3, 1)", "first byte comes first"),
        ("where(1, 2)", "needs 3 values"),
        ("data", "several bytes"),
        ("data + 1", "need a function"),
        ("id[0]", "needs several numbers"),
        ("for i in 5:\n    x = i\n1", "needs several values"),
        ("if id == 0:\n    x = 1\nx", "used before it has a value"),
        ("range(5000)", "1024 values"),
        ("range(1, 2, 0)", "cannot be 0"),
        ("c = 0\nfor i in range(1000):\n    for j in range(1000):\n        c += 1\nc", "steps"),
        ("9" * 30, "64 bits"),
        ("+".join("1" * 6000), "characters"),
        ("Unknown", "Unknown has no value"),
    ],
)
def test_wrong_formula(text, reason):
    with pytest.raises(SpecError) as error:
        value(text)
    assert reason in str(error.value)


# ---- On the simulated bench


START = """
      - can.restbus: start
      - power.cycle:
      - can.expect: {message: BodyStatus, within: 1s, since: power_on}
"""
ONE = f"tests:\n  - id: COM-001\n    title: t\n    steps:{START}"
OWN = {"oem": {"formula": OEM, "counter_max": 14}}


def _database(tmp_path, checksum, counter):
    """The demo database with the header of another profile"""
    text = (DEMO / "demo.dbc").read_text()
    for name in ("VehicleSpeed", "BodyStatus"):
        text = text.replace(f"{name}_CRC : 0|8@1+", f"{name}_CRC : {checksum}")
        text = text.replace(f"{name}_Counter : 8|4@1+", f"{name}_Counter : {counter}")
    for old, new in (
        ("Speed : 16|16@1+", "Speed : 40|16@1+"),
        ("DoorState : 16", "DoorState : 40"),
    ):
        text = text.replace(old, new)
    (tmp_path / "own.dbc").write_text(text)
    return str(tmp_path / "own.dbc")


@pytest.mark.parametrize(
    ("config", "checksum", "counter"),
    [
        ({"profile": "e2e-p01", "data_id_mode": "alternating"}, "0|8@1+", "8|4@1+"),
        ({"profile": "e2e-p01", "data_id_mode": "nibble"}, "0|8@1+", "8|4@1+"),
        ({"profile": "e2e-p02", "data_ids": list(range(0x30, 0x40))}, "0|8@1+", "8|4@1+"),
        ({"profile": "e2e-p05"}, "0|16@1+", "16|8@1+"),
        ({"profile": "e2e-p06"}, "7|16@0+", "32|8@1+"),
        ({"profile": "oem"}, "0|8@1+", "8|4@1+"),
    ],
    ids=["p01-alternating", "p01-nibble", "p02", "p05", "p06", "own"],
)
def test_a_run_with_other_profiles(files, tmp_path, config, checksum, counter):
    database = _database(tmp_path, checksum, counter)
    protection = {
        name: config
        | ({} if "data_ids" in config else {"data_id": number})
        | {"checksum": f"{name}_CRC", "counter": f"{name}_Counter"}
        for name, number in (("VehicleSpeed", 0x456), ("BodyStatus", 0x123))
    }
    if config["profile"] == "e2e-p06":  # its length is where the demo has no signal
        protection["VehicleSpeed"]["counter"] = "VehicleSpeed_Counter"
    body = files.project_data["buses"]["body"]
    body |= {"database": database, "protection": protection}
    files.project_data["e2e_profiles"] = OWN
    ecu = yaml.safe_load((DEMO / "ecu.yaml").read_text())
    ecu["network"] |= {"database": database, "protection": protection}
    ecu["e2e_profiles"] = OWN
    (files.folder / "ecu.yaml").write_text(yaml.safe_dump(ecu))
    files.bench_data["simulation"] = "ecu.yaml"
    files.tests(
        ONE
        + """      - can.protection: {message: BodyStatus, frames: 35}
      - can.signal: {message: VehicleSpeed, signal: Speed, value: 50}
      - t32.expect: {variable: Vehicle_Speed, equals: 50, within: 200ms}
"""
        + "".join(
            f"      - can.message: {{message: VehicleSpeed, action: corrupt, error: {error}}}\n"
            "      - t32.expect: {variable: Vehicle_Speed, equals: 0, within: 400ms}\n"
            "      - can.message: {message: VehicleSpeed, action: start}\n"
            "      - t32.expect: {variable: Vehicle_Speed, equals: 50, within: 200ms}\n"
            for error in ("checksum", "data_id", "counter_jump")
        )
    )
    [result] = files.run().tests
    assert (result.verdict, result.reason) == ("passed", "")


FEW = """
      - can.signal: {message: VehicleSpeed, signal: Speed, value: 50}
      - t32.expect: {variable: Vehicle_Speed, equals: 50, within: 200ms}
      - can.message: {message: VehicleSpeed, action: corrupt, error: ERROR, frames: 4}
      - t32.expect: {variable: Vehicle_Speed, equals: 50, holds: 300ms}
"""


@pytest.mark.parametrize("error", ["checksum", "counter", "counter_jump", "data_id", "length"])
def test_a_few_wrong_messages(files, error):
    files.tests(ONE + FEW.lstrip(chr(10)).replace("ERROR", error))
    files.project_data["buses"]["body"]["protection"]["BodyStatus"] = {"data_id": 0x123}
    [result] = files.run().tests
    assert (result.verdict, result.reason) == ("passed", "")


def test_exactly_so_many_messages_are_wrong(files):
    """What is really on the bus"""
    from ecu_smoke.can.database import Database
    from ecu_smoke.can.restbus import Restbus

    project, _, _ = files.load()
    config = project.buses["body"]
    database = Database(config, project.path(config.database))
    restbus = Restbus(database, bus=None)
    entry = restbus._entries["VehicleSpeed"]
    check = database.protection["VehicleSpeed"]

    def sent(count):
        return [bytes(restbus._frame(entry).data) for _ in range(count)]

    assert [check.counter_of(x) for x in sent(16)] == [*range(15), 0]
    restbus.corrupt("VehicleSpeed", "checksum", 3)
    frames = sent(5)
    assert ["checksum" in check.wrong(x) for x in frames] == [True, True, True, False, False]
    assert [check.counter_of(x) for x in frames] == [1, 2, 3, 4, 5]
    restbus.corrupt("VehicleSpeed", "counter", 2)
    assert [check.counter_of(x) for x in sent(4)] == [5, 5, 6, 7]
    restbus.corrupt("VehicleSpeed", "counter_jump", 1)
    assert [check.counter_of(x) for x in sent(3)] == [14, 0, 1]
    restbus.corrupt("VehicleSpeed", "counter_jump", 2, 4)
    assert [check.counter_of(x) for x in sent(3)] == [5, 9, 10]
    restbus.corrupt("VehicleSpeed", "length", 1)
    assert [len(x) for x in sent(2)] == [7, 8]


@pytest.mark.parametrize(
    ("step", "status", "reason"),
    [
        ("message: BodyCmd, action: corrupt, error: checksum", "not set up", "no `protection`"),
        ("message: VehicleSpeed, action: corrupt, error: length_field", "not set up", "no field"),
        ("message: VehicleSpeed, action: stop, frames: 3", "invalid", "`frames` belongs"),
        ("message: VehicleSpeed, action: corrupt, error: length, jump: 3", "invalid", "`jump`"),
        (
            "message: VehicleSpeed, action: corrupt, error: counter_jump, jump: 15",
            "invalid",
            "has 15 values, so jump less far",
        ),
    ],
)
def test_errors_that_a_message_cannot_have(files, step, status, reason):
    files.tests(f"tests:\n  - {{id: A-001, title: t, steps: [{{can.message: {{{step}}}}}]}}")
    [planned] = files.plan()
    assert planned.status == status and reason in planned.reason


def test_can_fd_with_a_long_header(files, tmp_path):
    """Profile 4 in a message with 24 bytes, whose header has no signals"""
    text = (
        (DEMO / "demo.dbc")
        .read_text()
        .replace("BO_ 512 VehicleSpeed: 8", "BO_ 512 VehicleSpeed: 24")
    )
    text = text.replace(' SG_ VehicleSpeed_CRC : 0|8@1+ (1,0) [0|255] "" BCM\n', "")
    text = text.replace(' SG_ VehicleSpeed_Counter : 8|4@1+ (1,0) [0|14] "" BCM\n', "")
    text = text.replace("Speed : 16|16@1+", "Speed : 128|16@1+")
    (tmp_path / "own.dbc").write_text(text)
    protection = {"VehicleSpeed": {"profile": "e2e-p04", "data_id": 0x0A0B0C0D}}
    more = {"database": str(tmp_path / "own.dbc"), "protection": protection}
    files.project_data["buses"]["body"] |= more
    ecu = yaml.safe_load((DEMO / "ecu.yaml").read_text())
    ecu["network"] |= more
    (files.folder / "ecu.yaml").write_text(yaml.safe_dump(ecu))
    files.bench_data["simulation"] = "ecu.yaml"
    files.tests(ONE + FEW.lstrip(chr(10)).replace("ERROR", "length_field"))
    [result] = files.run().tests
    assert (result.verdict, result.reason) == ("passed", "")


def test_defect_of_the_counter_is_found(files):
    files.tests(
        ONE
        + """      - can.signal: {message: VehicleSpeed, signal: Speed, value: 50}
      - t32.expect: {variable: Vehicle_Speed, equals: 50, within: 200ms}
      - can.message: {message: VehicleSpeed, action: corrupt, error: counter}
      - t32.expect: {variable: Vehicle_Speed, equals: 0, within: 400ms}
"""
    )
    project, config, tests = files.load()
    from ecu_smoke.bench import Bench
    from ecu_smoke.engine.plan import Planner
    from ecu_smoke.engine.runner import Runner

    bench = Bench(config, project)
    bench.break_simulation(["accepts-wrong-counter"])
    [result] = Runner(bench, tests, None).run(Planner(tests, project).plan(config)).tests
    assert result.verdict == "failed"


# ---- The command


def test_command_lists_the_profiles(capsys):
    from ecu_smoke.cli import main

    assert main(["e2e"]) == 0
    text = capsys.readouterr().out
    assert all(name in text for name in [*AUTOSAR, *STANDARD])


def test_command_checks_frames_and_finds_a_mistake(files, capsys):
    from ecu_smoke.cli import main

    protection = files.project_data["buses"]["body"]["protection"]["VehicleSpeed"]
    files.load()
    command = ["e2e", "-p", str(files.folder / "project.yaml")]
    assert main(command) == 0
    assert "VehicleSpeed: e2e-p01, bytes 0 to 7, checksum in byte 0" in capsys.readouterr().out
    message = Message(0x200, "Msg", 8, [])
    sent = Protection.model_validate({"data_id": 0x0456, "data_id_mode": "nibble"})
    frames = [Protector(message, sent).protect(bytes(8), n).hex() for n in range(4)]
    assert main([*command, "VehicleSpeed", *frames]) == 1
    text = capsys.readouterr().out
    assert "instead of 0x" in text and "profile: e2e-p01, data_id_mode: nibble" in text
    protection["data_id"] = 0x5604  # its bytes are the wrong way round
    protection["data_id_mode"] = "both"
    files.load()
    sent = Protection.model_validate({"data_id": 0x0456})
    frames = [Protector(message, sent).protect(bytes(8), n).hex() for n in range(4)]
    assert main([*command, "VehicleSpeed", *frames]) == 1
    assert "data_id: 0x0456" in capsys.readouterr().out
    protection["data_id"] = 0x0456
    files.load()
    assert main([*command, "VehicleSpeed", *frames]) == 0
    assert "right, counter 3" in capsys.readouterr().out
    for wrong in (["Nothing", "00"], ["VehicleSpeed", "XY"]):
        assert main([*command, *wrong]) == 2
    assert main(["e2e", "VehicleSpeed"]) == 2
