"""Run with:  python -m unittest discover -s tests -v"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import ImageDraw

from vtf.core import STYLES, rng_for
from vtf.dataset import build, make_scene, render_variant
from vtf.evaluate import evaluate, run_one
from vtf.families import FAMILIES
from vtf.grading import grade
from vtf.verify import agrees, verify_image


class Grading(unittest.TestCase):
    def g(self, t, ans, text, tol=0):
        return grade(t, ans, tol, text)

    def test_answer_line(self):
        self.assertTrue(self.g("int", "7", "I see some.\nANSWER: 7")["correct"])
        self.assertTrue(self.g("int", "7", "ANSWER: 3\nActually...\nANSWER: **7**")["correct"])  # last one wins
        self.assertFalse(self.g("int", "7", "ANSWER: 8")["correct"])

    def test_fallback_and_words(self):
        r = self.g("int", "7", "Looking closely.\nI count seven.")
        self.assertTrue(r["correct"] and not r["on_format"])

    def test_ambiguous_is_parse_failure(self):
        r = self.g("int", "7", "ANSWER: 7 or 8")
        self.assertFalse(r["correct"] or r["parse_ok"])
        self.assertFalse(self.g("int", "7", "")["parse_ok"])

    def test_number_tolerance(self):
        self.assertTrue(self.g("number", "42", "ANSWER: 43.5", tol=1.5)["correct"])
        self.assertFalse(self.g("number", "42", "ANSWER: 44", tol=1.5)["correct"])

    def test_label(self):
        self.assertTrue(self.g("label", "Q", "ANSWER: q")["correct"])
        self.assertTrue(self.g("label", "Q", "ANSWER: bar Q")["correct"])
        self.assertFalse(self.g("label", "Q", "ANSWER: Q or R")["parse_ok"])

    def test_pair(self):
        self.assertTrue(self.g("pair", "4x6", "ANSWER: 4 x 6")["correct"])
        self.assertTrue(self.g("pair", "4x6", "ANSWER: 4×6")["correct"])
        self.assertTrue(self.g("pair", "4x6", "The grid has 6 columns and 4 rows.")["correct"])
        self.assertFalse(self.g("pair", "4x6", "ANSWER: 6x4")["correct"])


class Generation(unittest.TestCase):
    def test_every_family_and_variant_verifies(self):
        for name, fam in FAMILIES.items():
            for level in (1, 3, fam.max_level):
                scene, _, _ = make_scene(name, level, 7, "t", 0)
                for variant in ("base", "restyle", "rephrase", "mirror"):
                    if variant == "mirror" and not fam.mirror_safe:
                        continue
                    img, q, style = render_variant(name, scene, variant)
                    got = verify_image(name, img, scene["layout"], style)
                    self.assertTrue(agrees(name, got, scene["answer"], scene["layout"]), (name, level, variant, got))
                    self.assertIn("ANSWER:", q)

    def test_deterministic(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            _, r1 = build(Path(a), 11, 2, 2)
            _, r2 = build(Path(b), 11, 2, 2)
            _, r3 = build(Path(b), 12, 2, 2)
        self.assertEqual(r1["manifest_sha256"], r2["manifest_sha256"])
        self.assertNotEqual(r1["manifest_sha256"], r3["manifest_sha256"])

    def test_shipped_images_carry_no_hidden_tags(self):
        """The saved file must not reveal the count through distinct ink colours."""
        import numpy as np
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            items, _ = build(Path(d), 5, 2, 1)
            for it in items:
                a = np.asarray(Image.open(Path(d) / it.image).convert("RGB")).reshape(-1, 3)
                r, g, b = STYLES["restyle" if it.variant == "restyle" else "base"]["ink"]
                near = a[(a[:, 1] == g) & (a[:, 2] == b) & (a[:, 0] >= r) & (a[:, 0] < r + 64)]
                self.assertLessEqual(len(set(near[:, 0].tolist())), 1, it.id)

    def test_answers_are_spread_out(self):
        """No single answer should dominate, or a model could score by always guessing it."""
        for name in FAMILIES:
            answers = [FAMILIES[name].build(rng_for(3, name, i), 2)["answer"] for i in range(120)]
            top = max(answers.count(a) for a in set(answers))
            self.assertLess(top / len(answers), 0.6, name)


class VerifierCatchesErrors(unittest.TestCase):
    """The pixel check must notice when the picture does not match the label."""

    def test_extra_circle(self):
        scene, _, _ = make_scene("circle_count", 2, 5, "t", 0)
        img, _, _ = render_variant("circle_count", scene, "base")
        ImageDraw.Draw(img).ellipse([10, 10, 90, 90], outline=(60, 24, 40), width=3)
        self.assertFalse(agrees("circle_count", verify_image("circle_count", img, {}, "base"), scene["answer"], {}))

    def test_extra_crossing(self):
        scene, _, _ = make_scene("line_intersections", 2, 5, "t", 0)
        scene["geom"]["a"][0][1], scene["geom"]["b"][0][1] = scene["geom"]["b"][0][1], scene["geom"]["a"][0][1]
        img = FAMILIES["line_intersections"].render(scene, STYLES["base"])
        self.assertNotEqual(verify_image("line_intersections", img, {}, "base"), scene["answer"])

    def test_wrong_bar_label(self):
        scene, _, _ = make_scene("bar_chart", 2, 5, "t", 0)
        scene["geom"]["values"].reverse()
        img = FAMILIES["bar_chart"].render(scene, STYLES["base"])
        self.assertNotEqual(verify_image("bar_chart", img, scene["layout"], "base"), scene["answer"])

    def test_moved_needle(self):
        scene, _, _ = make_scene("gauge_read", 3, 5, "t", 0)
        truth = scene["answer"]
        scene["geom"]["value"] = (int(truth) + 30) % 100
        img = FAMILIES["gauge_read"].render(scene, STYLES["base"])
        self.assertFalse(agrees("gauge_read", verify_image("gauge_read", img, scene["layout"], "base"), truth, scene["layout"]))

    def test_swapped_paths(self):
        scene, _, _ = make_scene("path_trace", 3, 5, "t", 0)
        truth, q = scene["answer"], scene["layout"]["query"]
        p = scene["geom"]["perm"]
        other = (q + 1) % len(p)
        p[q], p[other] = p[other], p[q]
        img = FAMILIES["path_trace"].render(scene, STYLES["base"])
        self.assertNotEqual(verify_image("path_trace", img, scene["layout"], "base"), truth)


    def test_changed_familiar_layout(self):
        """Every layout: draw one more than the label says; the check must report the drawn count."""
        fam = FAMILIES["prior_conflict"]
        for kind, n in (("chessboard", 8), ("die", 6), ("star", 5), ("clock", 12), ("traffic_light", 3)):
            layout = dict(kind=kind, usual=n)
            for style in ("base", "restyle"):
                img = fam.render(dict(geom=dict(n=n + 1, turn=40.0), layout=layout), STYLES[style])
                self.assertEqual(verify_image("prior_conflict", img, layout, style), str(n + 1), (kind, style))


class EndToEnd(unittest.TestCase):
    def test_perfect_and_blind_models(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            items, _ = build(d / "ds", 3, 2, 2)
            res, missing = evaluate("mock:perfect", items, d / "ds", d / "runs", log=lambda *_: None)
            self.assertEqual(missing, 0)
            self.assertTrue(all(r["correct"] for r in res if r["mode"] == "image"))
            blind = [r for r in res if r["mode"] == "blind"]
            self.assertLess(sum(r["correct"] for r in blind) / len(blind), 0.5)

    def test_a_smaller_run_keeps_the_replies_of_the_larger_one(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            items, _ = build(d / "ds", 3, 2, 2)
            evaluate("mock:perfect", items, d / "ds", d / "runs", log=lambda *_: None)
            path = d / "runs" / "mock_perfect" / "responses.jsonl"
            full = sorted(path.read_text().splitlines())
            evaluate("mock:perfect", items[:3], d / "ds", d / "runs", log=lambda *_: None)
            self.assertEqual(sorted(path.read_text().splitlines()), full)

    def test_a_reply_that_cannot_be_graded_is_a_failed_call_not_a_crash(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            items, _ = build(d / "ds", 1, 1, 2)
            with mock.patch("vtf.evaluate.ask", return_value="ANSWER: " + "9" * 400):
                r = run_one("mock:x", items[0], "image", d / "ds")
            self.assertFalse(r["correct"])


if __name__ == "__main__":
    unittest.main()
