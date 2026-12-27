#!/usr/bin/env python3
"""
Bluetooth console for the ESP32 iPhone -> iMID bridge (bridge/esp32-duet-tx/console.h).

Connects over Bluetooth LE to the bridge's Nordic UART Service, prints its log (the last ~40
lines first), and sends every line you type as a command:
    p   state                    t Title|Album|Artist   fake track
    r   re-register AMS          o   open pairing for 3 min
    f   forget all bonds         h   help
Ctrl-C or Ctrl-D quits.

The bridge only talks to BONDED devices. The first time, connect within 3 minutes of powering
the bridge (or after sending 'o' from a console that is already paired); macOS then pairs on
its own when the console subscribes. No USB cable involved.

  python3 -m pip install --user bleak      # once
  python3 bridge_console.py                # finds "CRV-iMID"
  python3 bridge_console.py --name OTHER   # a bridge built with another BLE_NAME
  python3 bridge_console.py --log FILE     # also append everything to FILE

Run with plain python3 (not -I), so that the user-installed bleak is found.
"""
import argparse, asyncio, sys, time

NUS_SVC = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
NUS_RX  = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"     # we write commands here
NUS_TX  = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"     # the bridge notifies its log here


async def main():
    ap = argparse.ArgumentParser(description="Bluetooth console for the ESP32 DUET bridge.")
    ap.add_argument("--name", default="CRV-iMID", help="the bridge's Bluetooth name")
    ap.add_argument("--timeout", type=float, default=15.0, help="scan time, seconds")
    ap.add_argument("--log", help="also append the log to this file")
    a = ap.parse_args()
    try:
        from bleak import BleakClient, BleakScanner
    except ImportError:
        sys.exit("bleak is not installed: python3 -m pip install --user bleak")

    print("scanning for %r ..." % a.name, flush=True)
    dev = await BleakScanner.find_device_by_filter(
        lambda d, adv: (d.name == a.name or adv.local_name == a.name or
                        NUS_SVC in [u.lower() for u in adv.service_uuids]),
        timeout=a.timeout)
    if dev is None:
        sys.exit("not found. Is the bridge powered? It advertises while it has a free "
                 "connection slot (it keeps one for the iPhone and up to two consoles).")
    print("found %s (%s), connecting ..." % (dev.name, dev.address), flush=True)

    logf = open(a.log, "a", buffering=1) if a.log else None
    buf = b""

    def on_tx(_, data: bytearray):
        nonlocal buf
        buf += bytes(data)
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            text = line.decode("utf-8", "replace")
            print(text, flush=True)
            if logf:
                logf.write("%s  %s\n" % (time.strftime("%H:%M:%S"), text))

    async with BleakClient(dev) as c:
        try:
            await c.start_notify(NUS_TX, on_tx)          # first use: macOS pairs here
        except Exception as e:
            sys.exit("subscribe failed (%s). If this Mac is not paired yet: power-cycle the "
                     "bridge or send 'o' from a paired console, then retry within 3 minutes." % e)
        print("connected. Type commands (h = help), Ctrl-C to quit.", flush=True)
        loop = asyncio.get_running_loop()
        while c.is_connected:
            line = await loop.run_in_executor(None, sys.stdin.readline)
            if not line:                                 # Ctrl-D
                break
            line = line.strip()
            if line:
                await c.write_gatt_char(NUS_RX, (line + "\n").encode(), response=True)
        print("disconnected")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print()
