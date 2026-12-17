"""
Keyboard simulator: sends the same socket events as the camera and Bluetooth
services. Use it to rehearse the demo or if the camera/Bluetooth misbehaves.

Run:  python -m tools.simulator

  p  person arrives / leaves        h  hand appears / disappears
  o  open palm (hand control on)    k  pinch-click at the cursor
  wasd move cursor                  l  toggle low light
  1-3 user phone near (Omar/Nadia/Ziad)   0 nobody   b beacon on/off
  gestures:  ←  [  ]  →   (swipe_left/right),  u/n swipe up/down,
             c circle   v check   x cross   t triangle   ? unknown
  q quit
"""
import json
import os

from common.protocol import ROOT, HubClient

KEYS = {"[": "swipe_left", "]": "swipe_right", "u": "swipe_up", "n": "swipe_down", "c": "circle",
        "v": "check", "x": "x", "t": "triangle", "?": "unknown"}


def main():
    users = json.load(open(os.path.join(ROOT, "data", "users.json"), encoding="utf-8"))
    gesture = HubClient("gesture")
    bt = HubClient("bluetooth-sim")
    gesture.connected.wait(5)
    person = hand = dark = False
    beacon, near = True, None
    cx, cy = 0.5, 0.5
    print(__doc__)

    def presence():
        gesture.send({"type": "presence", "person": person, "hand": hand,
                      "brightness": 30.0 if dark else 140.0, "hand_size": 0.2 if hand else None})

    def scan():
        devs = ([{"mac": near["mac"], "name": near["name"], "rssi": -50}] if near else []) + \
               ([{"mac": users["beacons"][0]["mac"], "name": "beacon", "rssi": -70}] if beacon else [])
        bt.send({"type": "bt_scan", "devices": devs})

    scan()
    while True:
        for k in input("> ").strip():
            if k == "q":
                return
            if k == "p": person = not person
            elif k == "h": hand = not hand
            elif k == "l": dark = not dark
            elif k == "o": gesture.send({"type": "palm"})
            elif k == "k": gesture.send({"type": "click", "x": cx, "y": cy})
            elif k in "wasd":
                cx += {"a": -0.05, "d": 0.05}.get(k, 0)
                cy += {"w": -0.05, "s": 0.05}.get(k, 0)
                gesture.send({"type": "cursor", "x": cx, "y": cy, "pinching": False, "active": True})
            elif k in KEYS: gesture.send({"type": "gesture", "name": KEYS[k], "score": 0.9})
            elif k == "b": beacon = not beacon; scan()
            elif k == "0": near = None; scan()
            elif k in "123": near = users["users"][int(k) - 1]; scan()
            presence()


if __name__ == "__main__":
    main()
