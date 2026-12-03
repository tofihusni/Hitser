"""Pruebas sin Blender: correr con `python3 -m unittest test_all -v` desde esta carpeta."""

import json
import math
import time
import unittest
import urllib.error
import urllib.request

import motion
import server


class MotionTests(unittest.TestCase):
    def test_no_input_keeps_pose(self):
        p = motion.Pose(x=1, y=2, z=3, yaw=0.5, pitch=0.2, lens=50)
        motion.step(p, {}, 1 / 30)
        self.assertEqual((p.x, p.y, p.z, p.yaw, p.pitch, p.lens), (1, 2, 3, 0.5, 0.2, 50))

    def test_forward_at_yaw_zero_moves_plus_y(self):
        p = motion.Pose()
        motion.step(p, {"my": 1}, 1.0)
        self.assertAlmostEqual(p.x, 0, places=6)
        self.assertAlmostEqual(p.y, motion.SPEED, places=6)

    def test_right_strafe_at_yaw_zero_moves_plus_x(self):
        p = motion.Pose()
        motion.step(p, {"mx": 1}, 1.0)
        self.assertAlmostEqual(p.x, motion.SPEED, places=6)
        self.assertAlmostEqual(p.y, 0, places=6)

    def test_forward_follows_yaw(self):
        p = motion.Pose(yaw=math.pi / 2)  # mirando hacia -X
        motion.step(p, {"my": 1}, 1.0)
        self.assertAlmostEqual(p.x, -motion.SPEED, places=6)
        self.assertAlmostEqual(p.y, 0, places=6)

    def test_right_stick_right_turns_clockwise(self):
        p = motion.Pose()
        motion.step(p, {"rx": 1}, 0.5)
        self.assertLess(p.yaw, 0)

    def test_pitch_is_clamped(self):
        p = motion.Pose()
        for _ in range(1000):
            motion.step(p, {"ry": 1}, 0.1)
        self.assertLessEqual(p.pitch, motion.PITCH_MAX + 1e-9)

    def test_lens_is_clamped(self):
        p = motion.Pose(lens=motion.LENS_MAX - 1)
        motion.step(p, {"lens": 1}, 10.0)
        self.assertEqual(p.lens, motion.LENS_MAX)

    def test_deadzone_ignores_small_noise(self):
        p = motion.Pose()
        motion.step(p, {"mx": 0.03, "my": -0.03}, 1.0)
        self.assertEqual((p.x, p.y), (0.0, 0.0))

    def test_euler_horizontal_looks_plus_y(self):
        # Con X = 90° y yaw 0, el vector de vista de Blender (-Z) apunta a +Y.
        ex, ey, ez = motion.Pose().euler()
        self.assertAlmostEqual(ex, math.pi / 2)
        self.assertEqual((ey, ez), (0.0, 0.0))


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.srv = server.PhoneServer(host="127.0.0.1", port=0)
        self.srv.start()
        self.base = f"http://127.0.0.1:{self.srv.port}"
        self.token = self.srv.state.token

    def tearDown(self):
        self.srv.stop()

    def _req(self, method, path, body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if token is not None:
            req.add_header("X-Token", token)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""

    def test_page_is_served(self):
        code, body = self._req("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b"<html", body)

    def test_input_requires_token(self):
        code, _ = self._req("POST", "/input", {"mx": 1})
        self.assertEqual(code, 403)
        self.assertEqual(self.srv.state.get_axes(time.monotonic())["mx"], 0.0)

    def test_wrong_token_rejected(self):
        code, _ = self._req("POST", "/input", {"mx": 1}, token="nope")
        self.assertEqual(code, 403)

    def test_input_updates_axes_and_is_sanitized(self):
        code, _ = self._req("POST", "/input", {"mx": 5, "my": -0.5, "bogus": 1}, token=self.token)
        self.assertEqual(code, 204)
        axes = self.srv.state.get_axes(time.monotonic())
        self.assertEqual(axes["mx"], 1.0)
        self.assertEqual(axes["my"], -0.5)

    def test_stale_input_is_zeroed(self):
        self._req("POST", "/input", {"mx": 1}, token=self.token)
        axes = self.srv.state.get_axes(time.monotonic() + server.AXIS_TIMEOUT + 0.1)
        self.assertEqual(axes["mx"], 0.0)

    def test_commands_are_queued_and_whitelisted(self):
        code, _ = self._req("POST", "/command", {"name": "record_start"}, token=self.token)
        self.assertEqual(code, 204)
        self.assertEqual(self.srv.state.commands.get_nowait(), "record_start")
        code, _ = self._req("POST", "/command", {"name": "shutdown"}, token=self.token)
        self.assertEqual(code, 400)
        self.assertTrue(self.srv.state.commands.empty())

    def test_bad_json_rejected(self):
        req = urllib.request.Request(self.base + "/input", data=b"{nope", method="POST")
        req.add_header("X-Token", self.token)
        req.add_header("Content-Length", "5")
        try:
            urllib.request.urlopen(req)
            self.fail("debió rechazar JSON inválido")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)

    def test_frame_503_until_a_frame_exists(self):
        code, _ = self._req("GET", f"/frame?t={self.token}")
        self.assertEqual(code, 503)

    def test_frame_requires_token_in_query(self):
        self.srv.state.set_frame(b"\xff\xd8jpeg")
        code, _ = self._req("GET", "/frame?t=wrong")
        self.assertEqual(code, 403)
        code, body = self._req("GET", f"/frame?t={self.token}&n=123")
        self.assertEqual(code, 200)
        self.assertEqual(body, b"\xff\xd8jpeg")

    def test_status_requires_token(self):
        self.srv.state.status = {"recording": True, "frame": 12}
        code, _ = self._req("GET", "/status")
        self.assertEqual(code, 403)
        code, body = self._req("GET", "/status", token=self.token)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), {"recording": True, "frame": 12})


if __name__ == "__main__":
    unittest.main()
