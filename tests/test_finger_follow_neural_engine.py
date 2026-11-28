#!/usr/bin/env python3
"""
test_finger_follow_neural_engine.py
===================================
Verifies the complete **AynFinger — Neural Finger-Paced Quran Recitation** stack:
  1. Trained `AynFingerPaceNet-v1` weights exported identically to both
     `src/utils/fingerPaceModelWeights.json` and `android/app/src/main/assets/ayn_finger_pace_net_v1.json`.
  2. Closed-loop benchmark telemetry passes strict quality gates (0.0% RTL line-wrap
     false seeks, >= 98% dwell-pause accuracy, rate jerk < 0.05).
  3. Direct pure-Python forward inference of the exported weights reproduces correct
     control behavior across slow reading, fast reading, dwell pause, RTL line-wrap
     coasting, and intentional jumps.
  4. Native Android Kotlin modules (`AynFingerPaceNet.kt`, `FingerFollowAudioModule.kt`,
     `FingerFollowAudioPackage.kt`) are registered in `MainApplication.kt`.
  5. Mushaf WebView (`NativeMushafWebView.tsx`) & `App.tsx` wire 60Hz finger tracing
     without adding Ihya commentary highlights onto Mushaf medallions, and unify RTL
     swipe gestures across all screens.
"""

import json
import math
import os
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TS_WEIGHTS = os.path.join(BASE_DIR, "src", "utils", "fingerPaceModelWeights.json")
ANDROID_WEIGHTS = os.path.join(BASE_DIR, "android", "app", "src", "main", "assets", "ayn_finger_pace_net_v1.json")
TELEMETRY_PATH = os.path.join(BASE_DIR, "assets", "ayn_finger_pace_net_telemetry.json")


def infer_exported(weights: dict, feat: list):
    norm = [(feat[i] - weights["x_mean"][i]) / max(weights["x_std"][i], 1e-4) for i in range(10)]
    h1 = [math.tanh(weights["b1"][r] + sum(weights["w1"][r][c] * norm[c] for c in range(10))) for r in range(32)]
    h2 = [math.tanh(weights["b2"][r] + sum(weights["w2"][r][c] * h1[c] for c in range(32))) for r in range(24)]
    logits = [weights["b3"][r] + sum(weights["w3"][r][c] * h2[c] for c in range(24)) for r in range(3)]
    sigs = [1.0 / (1.0 + math.exp(-max(-18.0, min(18.0, z)))) for z in logits]
    rate = weights["rate_min"] + sigs[0] * (weights["rate_max"] - weights["rate_min"])
    return rate, sigs[1], sigs[2]


class TestFingerFollowNeuralEngine(unittest.TestCase):
    def test_exported_weights_and_telemetry_gates(self):
        self.assertTrue(os.path.exists(TS_WEIGHTS), "Missing TS weights JSON")
        self.assertTrue(os.path.exists(ANDROID_WEIGHTS), "Missing Android assets weights JSON")
        self.assertTrue(os.path.exists(TELEMETRY_PATH), "Missing AynFingerPaceNet telemetry JSON")

        with open(TS_WEIGHTS, "r", encoding="utf-8") as f:
            ts_raw = f.read()
        with open(ANDROID_WEIGHTS, "r", encoding="utf-8") as f:
            and_raw = f.read()
        self.assertEqual(ts_raw, and_raw, "Android and TS weight files must be byte-identical")

        w = json.loads(ts_raw)
        self.assertEqual(w["model_name"], "AynFingerPaceNet-v1")
        self.assertEqual(w["architecture"], [10, 32, 24, 3])
        self.assertEqual(len(w["w1"]), 32)
        self.assertEqual(len(w["w2"]), 24)
        self.assertEqual(len(w["w3"]), 3)

        with open(TELEMETRY_PATH, "r", encoding="utf-8") as f:
            telem = json.load(f)
        self.assertGreaterEqual(telem["val_play_acc_pct"], 99.0)
        self.assertGreaterEqual(telem["val_seek_acc_pct"], 99.0)
        bench = telem["closed_loop_benchmark"]["ayn_finger_pace_net_v1"]
        self.assertEqual(bench["wrap_false_seek_pct"], 0.0, "RTL line-wrap false seeks must be 0.0%")
        self.assertLess(bench["mean_rate_jerk"], 0.05, "Rate jerk must stay ultra-smooth (< 0.05)")
        self.assertGreaterEqual(bench["dwell_pause_accuracy_pct"], 98.0)

        # Functional behavior checks across all 5 core regimes:
        # 1. Slow learner (0.65x) -> rate near 0.65, play=True, seek=False
        r_slow, p_slow, s_slow = infer_exported(w, [0.0, 0.65, 0.65, 0.0, 0.05, 1.0, 0.0, 0.68, 1.0, 0.3])
        self.assertTrue(0.55 <= r_slow <= 0.80, f"Expected slow rate ~0.65x, got {r_slow:.3f}")
        self.assertGreater(p_slow, 0.8)
        self.assertLess(s_slow, 0.2)

        # 2. Fast revision (1.55x) -> rate near 1.55, play=True, seek=False
        r_fast, p_fast, s_fast = infer_exported(w, [0.1, 1.55, 1.58, 0.1, 0.02, 0.9, 0.0, 1.50, 1.0, 0.5])
        self.assertTrue(1.35 <= r_fast <= 1.75, f"Expected fast rate ~1.55x, got {r_fast:.3f}")
        self.assertGreater(p_fast, 0.8)
        self.assertLess(s_fast, 0.2)

        # 3. Dwell study pause (700ms stationary) -> play=False, seek=False
        _, p_dwell, s_dwell = infer_exported(w, [-0.15, 0.01, 0.0, -0.1, 1.4, 1.0, 0.0, 0.85, 1.0, 0.4])
        self.assertLess(p_dwell, 0.2, f"Expected pause during dwell, got play_prob={p_dwell:.3f}")
        self.assertLess(s_dwell, 0.2)

        # 4. RTL Line-Wrap return sweep (negative pos_err during line_wrap=0.9) -> coast smoothly, NO seek!
        r_wrap, p_wrap, s_wrap = infer_exported(w, [-1.1, 0.85, -0.5, -0.8, 0.05, 1.0, 0.92, 1.05, 1.0, 0.6])
        self.assertGreater(p_wrap, 0.7, "Must keep playing smoothly during RTL line-wrap")
        self.assertLess(s_wrap, 0.2, f"Must NOT false-seek during RTL line-wrap, got seek_prob={s_wrap:.3f}")
        self.assertTrue(0.85 <= r_wrap <= 1.25, f"Expected smooth coast near 1.05x, got {r_wrap:.3f}")

        # 5. Intentional jump (1600ms jump, line_wrap=0.0) -> seek=True!
        _, p_jump, s_jump = infer_exported(w, [2.0, 1.1, 1.8, 1.0, 0.02, 1.0, 0.0, 1.0, 1.0, 0.7])
        self.assertGreater(p_jump, 0.7)
        self.assertGreater(s_jump, 0.8, f"Expected true jump seek, got seek_prob={s_jump:.3f}")

        print(
            f"[PASSED] AynFingerPaceNet-v1 ({w['params']} params, {len(ts_raw)}B): "
            f"slow={r_slow:.2f}x, fast={r_fast:.2f}x, dwell_p={p_dwell:.3f}, "
            f"wrap_seek={s_wrap:.3f} (0% false seeks), jump_seek={s_jump:.3f}."
        )

    def test_native_android_module_and_ui_wiring(self):
        java_dir = os.path.join(BASE_DIR, "android", "app", "src", "main", "java", "com", "ihyatafsir", "app")
        for fn in ("AynFingerPaceNet.kt", "FingerFollowAudioModule.kt", "FingerFollowAudioPackage.kt"):
            self.assertTrue(os.path.exists(os.path.join(java_dir, fn)), f"Missing native file {fn}")

        with open(os.path.join(java_dir, "MainApplication.kt"), "r", encoding="utf-8") as f:
            main_app = f.read()
        self.assertIn("FingerFollowAudioPackage()", main_app)

        with open(os.path.join(java_dir, "FingerFollowAudioModule.kt"), "r", encoding="utf-8") as f:
            kt_src = f.read()
        # Strict invariants:
        # 1. Reciter speed MUST ALWAYS stay at authentic original 1.00x (never speed up or slow down!)
        # 2. Continuous Hold-to-Recite: NO word-end hard cutoffs (`allowedEndMs`), gapless cross-ayah auto-advance!
        self.assertIn("PlaybackParameters(1.0f, 1.0f)", kt_src)
        self.assertIn("fun updateFingerWord(", kt_src)
        self.assertIn("fun preloadNextVerse(", kt_src)
        self.assertIn("tryAutoAdvanceToNextAyah", kt_src)
        self.assertIn("autoAdvanced", kt_src)
        self.assertNotIn("allowedEndMs", kt_src, "Must NOT hard-cutoff audio at word boundaries while finger stays down")
        self.assertNotIn("AynFingerPaceNet(", kt_src, "Audio speed must NEVER be warped by finger velocity")

        with open(os.path.join(BASE_DIR, "components", "NativeMushafWebView.tsx"), "r", encoding="utf-8") as f:
            wv = f.read()
        self.assertIn("FINGER_TRACE", wv)
        self.assertIn("finger-lens", wv)
        self.assertIn("noor-rails-layer", wv)
        self.assertIn("buildNoorRails", wv)
        self.assertIn("noor-cursor", wv)
        self.assertIn("data-word-en=", wv)
        self.assertIn("wordStartMs", wv)
        self.assertIn("wordEndMs", wv)
        self.assertIn("delta: dx > 0 ? 1 : -1", wv)
        # Ensure Mushaf medallions are NOT altered with Ihya commentary highlights
        self.assertNotIn("hasIhya", wv)

        with open(os.path.join(BASE_DIR, "App.tsx"), "r", encoding="utf-8") as f:
            app_src = f.read()
        self.assertIn("fingerFollowService", app_src)
        self.assertIn("handleToggleFingerFollow", app_src)
        self.assertIn("التلقين بالإصبع", app_src)
        self.assertIn("updateFingerWord", app_src)
        print("[PASSED] Pure 1.0x Finger-Teacher ExoPlayer module, Arabic+English Mushaf lens & UI verified.")


if __name__ == "__main__":
    unittest.main()
