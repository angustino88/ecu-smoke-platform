# Pins, peripherals and the CAN bus

How a test gets to the pins of the ECU, and what the platform tests check there.

| Peripheral of the ECU | How it is tested | Platform tests |
|---|---|---|
| Digital input | The bench drives the pin, the debugger reads the variable | IO-001 |
| Digital output | The debugger writes the variable, the bench reads the pin | IO-002 |
| ADC | The bench sets several voltages | IO-003 |
| Timer with PWM output | The bench measures frequency and duty cycle | IO-004 |
| Timer with input capture, speed sensor | The bench sends a frequency | IO-005 |
| SPI, I2C, LIN, EEPROM and others inside of the ECU | The error counter of their driver stays at 0 | IO-006 |
| CAN controller and transceiver | Error frames, bus-off, sleep and wake-up, load, protection | COM-001 to COM-017 |
| Outputs over diagnostics | `uds.io` | DIAG-018 |

The project gives one row for each pin: `digital_inputs`, `digital_outputs`, `analog_inputs`, `pwm_outputs`,
`frequency_inputs` and `peripherals`. `platform/interface.yaml` has their fields.

There is no LIN and no Ethernet interface yet: a fault on these buses shows only in the error counters of the ECU.

## Lines of the bench

A line has the name of the pin and not of the device, so a test runs on each bench that has this line:

```yaml
devices:
  ni:
    driver: ni-daqmx
    lines:
      DOOR_SWITCH: {channel: Dev1/port0/line0, type: digital-output, active_low: true}
      LOW_BEAM: {channel: Dev1/ai0, type: analog-input, max: 10, factor: 4}     # divider with 30 kOhm and 10 kOhm
      TEMPERATURE: {channel: Dev1/ao0, type: analog-output, max: 5, safe: 2.5}
      WHEEL: {channel: Dev1/ctr0, type: pwm-output}
      FAN: {channel: Dev1/ctr1, type: pwm-input, min_frequency: 50, max_frequency: 1000}
```

| Type | Steps |
|---|---|
| `digital-output` | `io.set` with `active` |
| `digital-input` | `io.expect` with 0 or 1 |
| `analog-output` | `io.set` with `value`. `safe` is the level at the start and at the end |
| `analog-input` | `io.expect` |
| `pwm-output` | `io.pwm` |
| `pwm-input` | `io.pwm_expect`, and `io.expect` for the frequency alone |

- `value = volts * factor + offset`, and `unit` is its unit. So a test works with the real value, such as 2.5 A of a current
  clamp. `min` and `max` are always the volts at the device, and nothing outside of them is ever sent.
- A line of the wrong type is found before the run.
- PWM needs a device with counters that can do it, such as a USB-6341. A USB-6001 cannot.
- A PWM line that stands still has 0 Hz. This is a result and no error of the bench. So is a signal below
  `min_frequency`, because the device does not wait that long.
- The pins of most of these devices take 5 V or 10 V. For 12 V signals, use a divider, a relay or an optocoupler.

## Measuring devices, loads and generators

`scpi-io` is for each device with SCPI commands. Its commands are in the bench file, so a new model needs no code:

```yaml
  meter:
    driver: scpi-io
    address: TCPIP::192.168.10.21::INSTR
    identity: 34465A                    # a part of its answer to *IDN?
    lines:
      LAMP_CURRENT: {read: "MEAS:CURR:DC?", unit: A}
  load:
    driver: scpi-io
    address: TCPIP::192.168.10.22::INSTR
    identity: IT8512
    lines:
      MOTOR_LOAD: {set: "CURR {value}", activate: INP ON, release: INP OFF, max: 5, unit: A}
```

| Field | Meaning |
|---|---|
| `read` | A question whose answer is one number |
| `set` | Command with `{value}`. It needs `max`, and a value outside of `min` and `max` is never sent |
| `activate`, `release` | Commands for on and off. An output must have `release`: it is sent before the first test and after the last one |
| `factor`, `unit` | Of a shunt or a current clamp |
| `setup` | Of the device: commands after connecting |
| `check_error`, `error_bits` | As for a power supply, see [extending.md](extending.md). The device is asked after each command |

Take the commands from the manual of your device. Those above are examples.

## The supply as a peripheral

| Question | Step |
|---|---|
| Does the ECU work at this voltage? | `power.set` |
| Does it start again after a weak battery? | `power.ramp` |
| Does it go on while the engine starts? | `power.profile` with time and voltage of each point |
| How much current does it take? | `power.expect` |

A bench supply needs some 10 ms for each value, and some models more. `power.profile` measures how late each point has come: more than
`max_delay` is an error of the bench, because the ECU has then seen something else. This is the time of the command. The output itself can
be slower, above all downwards without a load, so look at it once with an oscilloscope. Pulses of some ms, as in ISO 7637-2, need a generator.

## The CAN bus

| Question | Step |
|---|---|
| Does a message come in time? | `can.cycle` |
| Was it ever missing while other steps were running? | `can.gap` |
| Is a signal right? | `can.expect`, `can.signal` |
| Are counter and checksum right? | `can.protection` |
| How busy is the bus? | `can.load` |
| Does the ECU send something that nobody knows? | `can.unknown` |
| Is the wiring and the bit timing right? | `can.errors` |
| What does the ECU do with a wrong or missing message? | `can.message` |

**Error frames.** CAN repeats a broken frame by itself, so all messages can look right while the bus has a problem.
`can.errors` counts them. Anybody on the bus can send one, so they do not say whose fault it is: compare the sample points, and
look at the cable and the two resistors. After a failure of any test, the report shows the error frames of the 10 s before.

**CAN FD.** With `fd: true` and `data_bitrate`, the bench sends its data with the fast bit rate. Without `data_bitrate`, FD
frames stay slow. `can.send` with `fd: false` sends a classic frame on the same bus.
