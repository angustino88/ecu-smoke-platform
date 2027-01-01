# Set up a bench PC

Needs Windows, Python, Git, and the driver of each device: Vector XL Driver, TRACE32, NI-DAQmx. The
DP832 needs only its IP address, a relay module only its COM port.

1. Write the bench file `benches/<name>.yaml` in `ecu-smoke-assets`, see `benches/example.yaml`. Load it on the
   page **Settings**. After step 2, `.\ecu-smoke scan` lists the CAN channels, serial ports and SCPI devices of this
   PC with their settings for this file.
2. Install the agent on the PC:

   ```
   git clone https://github.com/angustino88/ecu-smoke-platform.git C:\ecu-smoke
   cd C:\ecu-smoke
   python setup_venv.py
   ```

   It installs the versions of `uv.lock` in the folder `.venv`. Any Python from 3.8 on can start it. After an
   update with `git pull`, run it again.

3. On the page **Benches**, press **Set up agent** and **Make a token**. Run the command that it shows, in this
   folder. The token works once, for one hour.
4. Start the agent: `.\ecu-smoke-agent run`
5. Press **Check devices**. Each device answers with its name.

## Behind a company proxy

```
git -c http.proxy=http://proxy.example.com:8080 clone https://github.com/angustino88/ecu-smoke-platform.git C:\ecu-smoke
python setup_venv.py --proxy http://proxy.example.com:8080
```

- Without `--proxy`, the variable `HTTPS_PROXY` counts.
- With a password: `http://user:password@proxy…`. Special characters need their code, such as `%40` for `@`. A password
  in a command stays in the history of the shell, so prefer the variable.
- The proxy must allow `pypi.org` and `files.pythonhosted.org`, and `releases.astral.sh` if the PC has no Python 3.14.
- The certificates of Windows count, so also that of a proxy that opens HTTPS.
- The agent finds the proxy by itself, in the variables or the settings of Windows. It calls `localhost` and all
  addresses in `NO_PROXY`, or in the exceptions of Windows, directly.

## Start with Windows

TRACE32 and the license of the Vector interface often belong to the person who is signed in. So start the agent
when this person signs in, and not as a Windows service:

```
schtasks /Create /TN "ECU smoke agent" /SC ONLOGON /TR "C:\ecu-smoke\.venv\Scripts\ecu-smoke-agent.exe run"
```

Let the PC sign in by itself after a restart, and switch off its sleep mode.

## TRACE32

It has to be open, with the remote API in `config.t32`. Both kinds work:

| `config.t32` | Bench file |
|---|---|
| `RCL=NETTCP`, `PORT=20000` | `{driver: trace32}` |
| `RCL=NETASSIST`, `PORT=20000`, `PACKLEN=1024` | `{driver: trace32, protocol: UDP}` |

`t32.record` uses the SNOOPer trace and changes its settings. The debugger must be able to read the memory while the
CPU runs, and TRACE32 has to run on the same PC as the agent.

## CAN interfaces of Vector

There are two ways to name a channel:

- `channel: 0` with `options: {app_name: ECU-Smoke}`: the channel that the Vector Hardware Manager gives to this name.
- `channel: 0` with `options: {serial: 585416}`: the first channel of the interface with this serial number. It needs no
  entry in the Hardware Manager and stays the same when somebody connects a second interface.

For CAN FD, set `fd: true` and `data_bitrate`. Without `data_bitrate`, the data is sent with the slow bit rate too. The sample point is 70 % then. For another one, write the segments into
`options`, as in the CAN description of the vehicle: `tseg1_abr`, `tseg2_abr`, `sjw_abr` for the arbitration and
`tseg1_dbr`, `tseg2_dbr`, `sjw_dbr` for the data. The sample point is (1 + tseg1) / (1 + tseg1 + tseg2).

## Power supplies

| Device | Bench file |
|---|---|
| Rigol DP832 | `profile: rigol-dp832`, `address: TCPIP::192.168.10.20::INSTR` |
| Toellner TOE 8952-20 | `profile: toellner-toe8952`, `address: telnet://192.168.10.21:<port>`, or `ASRL5::INSTR` with `baud` |

For a Toellner with another voltage, see [extending.md](extending.md). After each switching the supply is asked whether
its output is really on or off. An output that its protection has switched off is an error of the bench, not of the ECU.

## Protection

What the bench does by itself, because nobody looks at night. All of it belongs into the bench file:

```yaml
rails:
  KL30:
    {device: dp832, channel: 1, voltage: 13.5, current: 3.0, min_voltage: 6, max_voltage: 16,
     trip_current: 2.5, trip_time: 500ms}
safety:
  period: 500ms
  never_together:
    - {lines: [KL30_TO_PIN7, GND_TO_PIN7], reason: Short circuit of the battery}
  max_active: {STARTER_RELAY: 5s}
```

| Setting | What happens |
|---|---|
| `current` | The supply itself limits the current. This works also if the PC hangs, so keep it as low as the ECU allows |
| `trip_current`, `trip_time` | If the ECU takes more for this time, all rails are switched off. The test fails, the rest does not run, and on the server the bench is blocked until somebody has looked. It must be lower than `current` |
| `never_together` | Only one of these lines can be active. The command for the second one is never sent, and the test is an error |
| `max_active` | A line that is active for longer is released, and the test is an error |
| `period` | How often voltage and current are read. Each time takes some ms of the connection to the supply |

With `safety` or a `trip_current`, each run has the file `supply.csv` and the report shows voltage and current over the whole
run. This is a protection of ECU and bench, not of people: for that, a bench needs a fuse and an emergency stop.

**A device that gets lost.** After a test with an error, each supply, IO device and debugger is asked whether it is still there. If
not, it is connected again, up to three times, and switched off. The test stays an error, and the next one starts with a new
power-on. If a power supply does not come back, the run ends. If something cannot be switched off at the end, report and command line
say **Not safe** with the name of the rail, and the server blocks the bench.

## Self-test

`ecu-smoke check` asks each device who it is. This does not show that a relay switches or that a cable is right. So give the
bench some steps of its own:

```yaml
self_test:
  - power.on:
  - power.expect: {rail: KL30, quantity: voltage, min: 13.3, max: 13.7, within: 1s}
  - io.set: {line: TEST_OUT, active: true}
  - io.expect: {line: TEST_IN, equals: 1, within: 100ms}        # a wire from one to the other
```

`ecu-smoke check --self-test -p <project> -b <bench>` runs them and writes a report. It ends with 1 if the bench does not work, so it can
stand before a run at night. `validate` finds mistakes in these steps without the bench.

## Pins and measuring devices

[peripherals.md](peripherals.md) has the lines of NI devices, dividers, PWM, and how a multimeter or an electronic load is
connected.

## Calibration

Name the devices that measure in `equipment`, with serial number, certificate and the last valid day. Each report shows them, and
a project can want a calibrated bench before a release: [release.md](release.md).

## Good to know

- The agent keeps its files in `%LOCALAPPDATA%\ecu-smoke-agent`. `agent.json` has the token of this bench: do
  not copy it to another PC.
- It uses the certificates of Windows, also those of your company.
- `Ctrl+C` stops the agent. A run that goes on is canceled, and the ECU is switched off.
- Anybody who can edit tests can switch power, write the variables and start the commands that the project file
  allows. Do not give the account of the agent more rights than it needs.

**Not tested yet on a real Windows bench.** Try it with one device after the other, with `ecu-smoke check`.
