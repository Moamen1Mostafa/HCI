"""
Tests for the Phase IV hub logic (no camera, no network needed).

    python -m unittest discover -s tests -v
"""
import os
import tempfile
import time
import unittest

from common.protocol import load_config
from hub import adaptive, context_engine
from hub.db import DB
from hub.scenario import Scenario


def fresh_db():
    d = tempfile.mkdtemp()
    return DB(os.path.join(d, "t.db"))


def env(**kw):
    e = {"person": True, "hand": False, "in_restaurant": True, "brightness": 120, "hand_size": None,
         "face": True, "emotion": None, "emotion_conf": 0, "emotion_since": None, "gaze_on": False,
         "gaze_item": None, "gaze_item_t": 0, "gaze_interest": {}, "objects": {}, "action": None, "action_t": 0,
         "last_ui": time.time(), "viewing_item": None, "input_mode": "touch", "ar_item": None, "user_source": None}
    e.update(kw)
    return e


class ContentCrud(unittest.TestCase):
    def setUp(self):
        self.db = fresh_db()

    def test_seeded(self):
        self.assertGreaterEqual(len(self.db.contents()), 10)

    def test_create_read_update_delete(self):
        c = self.db.create_content({"title": "Test", "kind": "offer", "item_ids": ["m1"],
                                    "conditions": {"meal_period": ["lunch"]}, "priority": 5}, "mona")
        self.assertEqual(self.db.content(c["id"])["title"], "Test")
        self.db.update_content(c["id"], {"title": "Changed", "active": False}, "mona")
        self.assertFalse(self.db.content(c["id"])["active"])
        self.db.delete_content(c["id"], "mona")
        self.assertIsNone(self.db.content(c["id"]))
        actions = [a["action"] for a in self.db.audit_log()]
        for a in ("content create", "content update", "content delete"):
            self.assertIn(a, actions)

    def test_validation(self):
        bad = [{"title": ""}, {"title": "x", "kind": "nope"}, {"title": "x", "kind": "offer", "item_ids": []},
               {"title": "x", "item_ids": ["zz"]}, {"title": "x", "conditions": {"colour": "red"}},
               {"title": "x", "start_date": "2026-12-31", "end_date": "2026-01-01"}]
        for row in bad:
            with self.assertRaises(ValueError, msg=row):
                self.db.create_content(row, "mona")


class Matching(unittest.TestCase):
    def setUp(self):
        self.db = fresh_db()
        self.cfg = load_config()
        self.menu = self.db.menu()

    def ctx(self, user=None, hour=13, **kw):
        return context_engine.compute(self.menu, user, env(**kw), self.cfg, hour_override=hour,
                                      contents=self.db.contents(), attention=self.db.attention(),
                                      scenario_stage=kw.pop("stage", "browsing") if "stage" in kw else "browsing")

    def titles(self, ctx):
        return [c["title"] for c in ctx["content"]]

    def test_breakfast_offer(self):
        self.assertIn("Slow morning? Shakshuka and a Turkish coffee.", self.titles(self.ctx(hour=8)))
        self.assertNotIn("Slow morning? Shakshuka and a Turkish coffee.", self.titles(self.ctx(hour=13)))

    def test_emotion_rules(self):
        c = self.ctx(emotion="angry", emotion_since=time.time() - 5, input_mode="gesture")
        self.assertTrue(c["adaptive"]["simplify"])
        self.assertTrue(c["adaptive"]["suggest_touch"])
        self.assertTrue(c["large_targets"])
        self.assertIn("Need a hand?", self.titles(c))
        c = self.ctx(emotion="happy", emotion_since=time.time() - 3)
        self.assertTrue(c["adaptive"]["treat"])
        c = self.ctx(emotion="surprise", emotion_since=time.time(), viewing_item="m1")
        self.assertTrue(c["adaptive"]["cheaper"])
        for i in c["adaptive"]["cheaper"]:
            self.assertLess(next(x for x in self.menu["items"] if x["id"] == i)["price"], 280)
        c = self.ctx(last_ui=time.time() - 60)
        self.assertTrue(c["adaptive"]["help_tip"])

    def test_gaze_and_ar(self):
        c = self.ctx(gaze_interest={"m1": time.time()}, gaze_item="m1", gaze_item_t=time.time())
        self.assertEqual(c["adaptive"]["gaze_item"], "m1")
        self.assertEqual(c["adaptive"]["ar_item"], "m1")
        self.assertIn("See the House burger in 3D", self.titles(c))

    def test_attention_rank(self):
        self.db.add_attention("d2", 5000)
        self.db.add_attention("m1", 1000)
        c = self.ctx()
        self.assertEqual(c["adaptive"]["attention_rank"]["d2"], 0)

    def test_objects_and_child(self):
        kid = self.db.user("U003")
        c = self.ctx(user=kid, objects={"cup": 1}, stage="served")
        self.assertIn("Kids eat happy", self.titles(c))

    def test_vegetarian_user_never_sees_meat_offer(self):
        nadia = self.db.user("U002")
        c = self.ctx(user=nadia, emotion="happy", emotion_since=time.time() - 3)
        for row in c["content"]:
            for i in row["item_ids"]:
                self.assertIn(i, c["visible_items"])


class CustomerCrud(unittest.TestCase):
    def test_profile_favourites_saved_orders(self):
        db = fresh_db()
        self.assertTrue(db.toggle_favorite("U001", "d3"))
        self.assertIn("d3", db.user("U001")["favorites"])
        self.assertFalse(db.toggle_favorite("U001", "d3"))
        db.update_profile("U001", {"language": "ar", "diet": ["vegetarian"]})
        self.assertEqual(db.user("U001")["language"], "ar")
        sid = db.save_order("U001", "Lunch", [{"id": "m1", "qty": 2}])
        db.rename_saved_order("U001", sid, "Friday lunch")
        self.assertEqual(db.saved_orders("U001")[0]["name"], "Friday lunch")
        db.delete_saved_order("U001", sid)
        self.assertEqual(db.saved_orders("U001"), [])
        with self.assertRaises(ValueError):
            db.update_profile("U001", {"language": "fr"})


class ScenarioFlow(unittest.TestCase):
    def test_full_story(self):
        db = fresh_db()
        sc = Scenario(db)
        sc.on_presence(True)
        sc.on_identified(db.user("U001"), "face")
        sc.on_screen("menu", db.user("U001"))
        sc.on_order("OT-100")
        sc.on_status("preparing", "OT-100")
        sc.on_objects({"bowl": 1})
        sc.on_status("completed", "OT-100")
        sc.on_game("trivia")
        sc.on_absence_reset()
        stages = [r["stage"] for r in reversed(db.scenario_log())]
        self.assertEqual(stages, ["arrived", "identified", "greeted", "browsing", "ordered", "preparing",
                                  "served", "completed", "playing", "left"])

    def test_one_story_per_table(self):
        db = fresh_db()
        a, b = Scenario(db, "03"), Scenario(db, "11")
        a.on_screen("menu", None)
        a.on_order("OT-200")
        b.on_presence(True)
        self.assertEqual((a.stage, b.stage), ("ordered", "arrived"))
        rows = db.scenario_log_by_table(limit=2)
        self.assertEqual([(r["table_no"], r["stage"]) for r in rows], [("11", "arrived"), ("03", "ordered"), ("03", "browsing")])


class Experiments(unittest.TestCase):
    def test_trial_logging(self):
        db = fresh_db()
        with self.assertRaises(ValueError):
            db.exp_add_participant("P01", ["touch", "gesture"], {})  # no consent
        db.exp_add_participant("p01", ["touch", "gesture"], {"consent": True})
        tid = db.exp_start_trial("P01", "touch", "T1", "Order a burger", 100.0)
        db.exp_event(tid, "P01", "touch", 101.0, "click", "x")
        tr = db.exp_end_trial(tid, 130.5, True, 1, 0, 6, None)
        self.assertAlmostEqual(tr["duration_s"], 30.5)
        db.exp_questionnaire("P01", "touch", "sus", {"1": 4, "2": 2})
        self.assertEqual(len(db.q("SELECT * FROM exp_questionnaires")), 2)


if __name__ == "__main__":
    unittest.main()
