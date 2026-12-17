"""
Bluetooth service: discovers nearby devices and sends them to the hub.
The hub maps each MAC address to a registered user (data/users.json) and
checks whether the restaurant beacon is in range.

Run:
  python -m services.bluetooth_service            # real scanning
  python -m services.bluetooth_service --list     # just print nearby devices (to find your phone's MAC)
  python -m services.bluetooth_service --simulate # type commands instead of scanning (demo fallback)

Backends (tried in this order with "auto"):
  pybluez  - classic Bluetooth discovery: bluetooth.discover_devices()
             (phone must be "visible/discoverable": open its Bluetooth settings screen)
  bleak    - Bluetooth Low Energy scan, also gives RSSI (signal strength)

Message sent to the hub:
  {"type":"bt_scan","devices":[{"mac":"AA:BB:..","name":"Omar's phone","rssi":-55}, ...]}
"""
import argparse
import asyncio
import json
import os
import sys
import time

from common.protocol import ROOT, HubClient, load_config


def scan_pybluez(duration):
    import bluetooth  # pip install pybluez2   (or pybluez)
    found = bluetooth.discover_devices(duration=max(1, int(duration)), lookup_names=True, flush_cache=True)
    return [{"mac": mac.upper(), "name": name, "rssi": None} for mac, name in found]


def scan_bleak(duration):
    from bleak import BleakScanner  # pip install bleak

    async def run():
        res = await BleakScanner.discover(timeout=duration, return_adv=True)
        return [{"mac": d.address.upper(), "name": d.name or adv.local_name or "",
                 "rssi": adv.rssi} for d, adv in res.values()]
    return asyncio.run(run())


def pick_backend(name):
    if name in ("pybluez", "auto"):
        try:
            import bluetooth  # noqa: F401
            return "pybluez", scan_pybluez
        except ImportError:
            if name == "pybluez":
                raise
    if name in ("bleak", "auto"):
        try:
            import bleak  # noqa: F401
            return "bleak", scan_bleak
        except ImportError:
            if name == "bleak":
                raise
    return None, None


def simulate(hub):
    users = json.load(open(os.path.join(ROOT, "data", "users.json"), encoding="utf-8"))
    print("Simulated Bluetooth. Commands:")
    for i, u in enumerate(users["users"], 1):
        print(f"  {i}  -> {u['name']}'s phone is near ({u['mac']})")
    print("  b  -> toggle restaurant beacon\n  0  -> nobody nearby\n  q  -> quit")
    near, beacon = None, True
    while True:
        devs = []
        if near:
            devs.append({"mac": near["mac"], "name": f"{near['name']}'s phone", "rssi": -50})
        if beacon:
            devs.append({"mac": users["beacons"][0]["mac"], "name": "beacon", "rssi": -70})
        hub.send({"type": "bt_scan", "devices": devs})
        cmd = input(f"[bt-sim] near={near['name'] if near else '-'} beacon={'on' if beacon else 'off'} > ").strip().lower()
        if cmd == "q":
            break
        if cmd == "b":
            beacon = not beacon
        elif cmd == "0":
            near = None
        elif cmd.isdigit() and 1 <= int(cmd) <= len(users["users"]):
            near = users["users"][int(cmd) - 1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--simulate", action="store_true")
    ap.add_argument("--backend", default=None)
    args = ap.parse_args()
    cfg = load_config()["bluetooth"]

    if args.simulate:
        hub = HubClient("bluetooth-sim")
        hub.connected.wait(10)
        simulate(hub)
        return

    name, scan = pick_backend(args.backend or cfg["backend"])
    if not scan:
        print("No Bluetooth library found. Install one:\n  pip install pybluez2     (classic discovery)\n"
              "  pip install bleak        (BLE)\nor run with --simulate for the demo.")
        sys.exit(1)
    print(f"[bluetooth] backend: {name}")

    if args.list:
        for d in sorted(scan(cfg["scan_duration_s"]), key=lambda d: -(d["rssi"] or -999)):
            print(f"  {d['mac']}  rssi={d['rssi']}  {d['name']}")
        return

    hub = HubClient("bluetooth")
    while True:
        t = time.time()
        try:
            devices = scan(cfg["scan_duration_s"])
            print(f"[bluetooth] {len(devices)} devices: " + ", ".join(d["name"] or d["mac"] for d in devices[:8]))
            hub.send({"type": "bt_scan", "devices": devices})
        except Exception as e:  # adapter off, permission problem...
            print("[bluetooth] scan failed:", e)
        time.sleep(max(0.5, cfg["scan_interval_s"] - (time.time() - t)))


if __name__ == "__main__":
    main()
