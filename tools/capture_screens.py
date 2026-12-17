"""
Captures screenshots of every screen for the report / heuristic evaluation (headless Chrome).

    python -m hub.hub                    (terminal 1, with a fresh database)
    python -m tools.capture_screens      -> reports/screenshots/*.png and web/img/menu_screenshot.png

Each shot first puts the hub into a demo state over the WebSocket (same messages as the
Context panel), then loads the page and optionally runs a bit of JavaScript.
"""
import os
import shutil
import time

from common.protocol import ROOT
from tests.smoke_live import WS
from tools.browser_check import run

OUT = os.path.join(ROOT, "reports", "screenshots")
BASE = "http://localhost:8000/"
STAFF_LOGIN = ("document.querySelector('#u').value='mona';document.querySelector('#p').value='1234';"
               "document.querySelector('#login-form').requestSubmit();")


def state(ws, *msgs):
    ws.drain()
    for m in msgs:
        ws.send(m)
        time.sleep(0.15)
    time.sleep(0.5)


def shot(name, url, js=None, wait=2.5):
    WS_REF[0].drain()
    run([BASE + url], [os.path.join(OUT, name + ".png")], js=js, wait=wait)


WS_REF = [None]


def main():
    os.makedirs(OUT, exist_ok=True)
    ws = WS()
    WS_REF[0] = ws
    reset = [{"type": "demo_set_emotion", "emotion": ""}, {"type": "demo_set_objects", "objects": []},
             {"type": "demo_set_beacon", "on": True}, {"type": "demo_set_presence", "person": True, "hand": False},
             {"type": "demo_set_light", "brightness": 140}]
    state(ws, *reset, {"type": "demo_set_user", "user_id": ""}, {"type": "demo_set_hour", "hour": 13})
    shot("01_welcome_guest", "")
    state(ws, {"type": "demo_set_user", "user_id": "U001"})
    shot("02_home_omar", "?screen=home")
    shot("03_menu_lunch", "?screen=menu&cat=mains")
    run([BASE + "?screen=menu&cat=mains"], [os.path.join(ROOT, "web", "img", "menu_screenshot.png")], wait=2.5)
    shot("04_item_sheet", "?screen=menu&cat=mains&sheet=m1")
    state(ws, {"type": "demo_set_emotion", "emotion": "happy"})
    time.sleep(2.5)
    shot("05_emotion_happy_treat", "?screen=menu&cat=mains")
    state(ws, {"type": "demo_set_emotion", "emotion": "angry"})
    time.sleep(3.5)
    shot("06_emotion_angry_simplified", "?screen=menu&cat=mains", js="setInputMode('gesture'); render(); 1")
    state(ws, {"type": "demo_set_emotion", "emotion": "surprise"})
    shot("07_emotion_surprise_cheaper", "?screen=menu&cat=mains&sheet=m1")
    state(ws, {"type": "demo_set_emotion", "emotion": ""}, {"type": "demo_gaze_item", "item_id": "m1"})
    shot("08_gaze_dwell_ar", "?screen=menu&cat=mains")
    state(ws, {"type": "demo_set_objects", "objects": ["cup"]})
    shot("09_context_panel", "?screen=menu&cat=mains&panel=1")
    state(ws, {"type": "demo_set_user", "user_id": "U002"}, {"type": "demo_set_hour", "hour": 8})
    shot("10_nadia_breakfast_arabic", "?screen=menu")
    state(ws, {"type": "demo_set_user", "user_id": "U003"}, {"type": "demo_set_hour", "hour": 13})
    shot("11_ziad_kids", "?screen=home")
    state(ws, {"type": "demo_set_user", "user_id": "U001"})
    shot("12_profile_crud", "?screen=home", js="document.querySelector('#btn-profile').click(); 1", wait=3)
    shot("13_review", "?screen=menu", js="addToCart('m1'); addToCart('d1'); go('review'); 1")
    shot("14_rewards", "?screen=rewards")
    state(ws, {"type": "demo_set_beacon", "on": False})
    shot("15_games_locked", "?screen=games")
    state(ws, {"type": "demo_set_beacon", "on": True})
    shot("16_experiment_setup", "", js="document.querySelector('#btn-exp').click(); 1")
    shot("17_gaze_calibration", "", js="openCalibration(); 1")
    shot("18_help", "?screen=menu&modal=help")
    for view, name in [("orders", "20_staff_orders"), ("content", "21_staff_context_content"),
                       ("attention", "22_staff_attention"), ("study", "23_staff_scenario_study"), ("menu", "24_staff_menu")]:
        shot(name, "staff.html", js=STAFF_LOGIN + f"new Promise(r => setTimeout(() => {{ show('{view}'); setTimeout(() => r(1), 900); }}, 1300))", wait=2.5)
    shot("25_web_ar_preview", "ar.html?preview=1", wait=4)
    state(ws, *reset, {"type": "demo_set_hour", "hour": None}, {"type": "demo_set_user", "user_id": ""})
    print("done:", OUT)


if __name__ == "__main__":
    main()
