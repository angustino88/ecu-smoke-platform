# End-to-end protection (E2E)

The bench protects the messages that it sends, and checks those of the ECU. The project file says how each
message is protected:

```yaml
buses:
  body:
    database: can/my.dbc
    node: MY_ECU
    protection:
      VehicleSpeed: {data_id: 0x0456, counter: VehicleSpeed_Counter, checksum: VehicleSpeed_CRC}  # e2e-p01
      EngineTorque: {profile: e2e-p02, data_ids: [0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18,
                                                  0x19, 0x1A, 0x1B, 0x1C, 0x1D, 0x1E, 0x1F, 0x20]}
      BrakeStatus: {profile: e2e-p05, data_id: 0x1234}
      CameraObjects: {profile: e2e-p04, data_id: 0x0A0B0C0D}
      SupplierMessage: {profile: oem, data_id: 0x0123, counter: Alive, checksum: Chk}   # own profile
```

## Profiles of AUTOSAR

| `profile` | Checksum | Counter | Data ID | Also in the message | Header in bytes |
|---|---|---|---|---|---|
| `e2e-p01` | CRC-8 0x1D | 0 to 14 | 16 bits, four modes | with `nibble`: 4 bits of the data ID | 2 |
| `e2e-p02`, `e2e-p22` | CRC-8 0x2F | 0 to 15 | 16 numbers in `data_ids` | | 2 |
| `e2e-p04`, `e2e-p44` | CRC-32 0xF4ACFB13 | 16 bits | 32 bits | length, data ID | 12 |
| `e2e-p05` | CRC-16 0x1021 | 8 bits | 16 bits | | 3 |
| `e2e-p06` | CRC-16 0x1021 | 8 bits | 16 bits | length | 5 |
| `e2e-p07` | CRC-64 | 32 bits | 32 bits | length, data ID | 20 |
| `e2e-p08` | CRC-32 0xF4ACFB13 | 32 bits | 32 bits | length, data ID | 16 |
| `e2e-p11` | CRC-8 0x1D | 0 to 14 | 16 bits, `both` or `nibble` | with `nibble`: 4 bits of the data ID | 2 |
| `e2e-p76` | CRC-32 0x6938392D | 5 bits | none | | 5 |
| `e2e-p04m`, `e2e-p07m`, `e2e-p08m`, `e2e-p44m` | as without `m` | | | message type, message result, source ID | 4 more |

The rules are from the *E2E Protocol Specification* of AUTOSAR, release R25-11. The tests of this repository
calculate all of its examples.

| Setting | Meaning |
|---|---|
| `data_id_mode` | Profiles 1 and 11: `both` bytes, `alternating`, only the `low` byte, or `nibble` |
| `counter`, `checksum` | Names of the signals. If they are empty, the place of the profile counts. Profiles with a CRC-8 can also have other places. For all others, a signal at a wrong place is an error |
| `first_byte`, `last_byte` | When only a part of the message is protected. The first byte is 0 |
| `offset` | From the first protected byte to the header, **in bits** as in AUTOSAR: 64 for a header behind 8 other bytes |
| `source_id`, `message_type`, `message_result` | Profiles with an `m`: `request` or `response`, `ok` or `error` |

The byte order of counter and checksum is always that of the profile, whatever the database says.

**Profile 76** is a draft. The text of the specification and its examples do not agree, so the bench follows SAE
J1939-76: the checksum is only about the payload, and its lowest byte comes first. On the bus, J1939-76 sends the
header and the data as two messages. The bench does not split them.

## Protection of a manufacturer

Give it a name in `e2e_profiles` of the project file:

```yaml
e2e_profiles:
  oem: {formula: "crc8(0x2F, 0xFF, 0xFF, data, DataID >> 8, DataID)", counter_max: 14}
  gateway:
    formula: |
      c = Key
      for b in data:
          c = (c + b) & 0xFF
      0xFF - c
  secret: {python: "e2e/secret.py:checksum"}
  alive: {counter_min: 1, counter_max: 15}      # only a counter, without a checksum
```

A message uses it with `profile: gateway`, names its signals `checksum` and `counter`, and gives what the formula
needs in `values: {Key: 0x5A}`. A message can also have only one of the two signals. A checksum can have any size
and place, also a few bits beside a counter.

| Part of a formula | Meaning |
|---|---|
| `data` | All protected bytes without the checksum. In a byte that also has other signals, the bits of the checksum are 0 |
| `frame[0]`, `frame[1:8]`, `bytes(1, 7)` | One byte, or byte 1 to 7 |
| `DataID`, `DataIDList[Counter]`, `Counter` | From `data_id` and `data_ids`, and the value of the counter |
| `id`, `length` | ID of the message and its number of bytes |
| Any other name | From `values`, or a signal of the message as it is sent |
| `crc8(0x1D, 0xFF, 0xFF, data)` | Polynomial, start value, final XOR, then the bytes in their order. Also `crc16`, `crc32`, `crc64`, and `crc8r` … with reflected bits |
| `sum`, `xor`, `nibbles`, `reversed`, `len`, `pick`, `where(a == b, x, y)`, `range` | Of bytes and numbers |
| `+ - * // % & \| ^ << >> ~`, `== < and or not` | Whole numbers with 64 bits |
| `name = …`, `for`, `if`, `else`, `#` | Several steps. The last line is the result |

`meas-viewer` has the same language. Try an algorithm there with a recording, then copy it. A formula can only
calculate, so the server also accepts one from others. Use `crc8` and its relatives for long messages: a loop over
every bit takes 4 ms for 64 bytes.

A Python function gets the same bytes and names. It runs only on the PC of the bench, never on the server. It can also
call a DLL with `ctypes`.

```python
def checksum(data: bytes, values: dict) -> int:
    return (sum(data) + values["DataID"] * values["Counter"]) & 0xFF
```

These are ready to use: `crc8-j1850`, `crc8-07`, `crc16-ccitt`, `crc32-ethernet`, `sum`, `inverted-sum`, `xor`,
`j1939-tsc1`. `ecu-smoke e2e` lists all of them.

## Is the setting right?

Take a few frames of the message from a log, before you blame the ECU:

```
> ecu-smoke e2e -p project.yaml VehicleSpeed "A3 03 00 00 00 00 00 00" "2D 04 00 00 00 00 00 00"
```

It says for each frame what is wrong. If other settings fit all frames, such as another mode or a data ID with its bytes
the other way round, it lists them. With fewer than three frames that can be chance. Without a message, the command
lists all protected messages of the project and where their fields are.

## Errors on purpose

```yaml
- can.message: {message: VehicleSpeed, action: corrupt, error: checksum}              # until `start`
- can.message: {message: VehicleSpeed, action: corrupt, error: counter, frames: 3}    # exactly 3 frames
- can.message: {message: VehicleSpeed, action: corrupt, error: counter_jump, jump: 4}
```

| `error` | What the bench sends | What the receiver should see |
|---|---|---|
| `checksum` | Every bit of the checksum is wrong | Wrong checksum |
| `counter` | The counter stands still | Repeated message |
| `counter_jump` | The counter leaves out values, half of its range if `jump` is empty | Lost messages |
| `data_id` | All is right, but for another data ID | Wrong checksum, or wrong data ID in profiles that send it |
| `length_field` | The length in the header is one too high, the checksum is right for it | Wrong length |
| `length` | The message is one byte too short | Rejected by COM |

With `frames`, the step ends after the last wrong frame. So a test can check both sides of the limits of the E2E
state machine:

```yaml
- can.message: {message: VehicleSpeed, action: corrupt, error: checksum, frames: 2}
- t32.expect: {variable: Vehicle_Speed, equals: 50, holds: 200ms}     # two errors are allowed
- can.message: {message: VehicleSpeed, action: corrupt, error: checksum, frames: 5}
- t32.expect: {variable: E2E_State, equals: 4, within: 50ms}          # five are not
```

`can.protection` checks a message of the ECU: checksum, data ID and length in every frame, and that the counter goes up
by one.

## Limits

- One protection for each message, not several protected parts with a checksum each.
- PDUs in containers are not supported.
- Settings are not read from an ARXML file. They have to be in the project file.
