# Set up a bench PC

Needs Windows, Python, Git, and the driver of each device: Vector XL Driver, TRACE32, NI-DAQmx. The
DP832 needs only its IP address, a relay module only its COM port.

1. Write the bench file `benches/<name>.yaml` in `ecu-smoke-assets`, see `benches/example.yaml`. Load it on the
   page **Settings**.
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

## Good to know

- The agent keeps its files in `%LOCALAPPDATA%\ecu-smoke-agent`. `agent.json` has the token of this bench: do
  not copy it to another PC.
- It uses the certificates of Windows, also those of your company.
- `Ctrl+C` stops the agent. A run that goes on is canceled, and the ECU is switched off.
- Anybody who can edit tests can switch power, write the variables and start the commands that the project file
  allows. Do not give the account of the agent more rights than it needs.
- Only TRACE32 with the remote API can be used: `RCL=NETTCP` and `PORT=20000` in `config.t32`.

**Not tested yet on a real Windows bench.** Try it with one device after the other, with `ecu-smoke check`.
