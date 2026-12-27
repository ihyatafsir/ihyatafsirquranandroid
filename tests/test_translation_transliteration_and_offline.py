#!/usr/bin/env python3
"""
test_translation_transliteration_and_offline.py - Verification of:
1. Multi-Translation Engine (Haleem, Cleary, Sahih).
2. Dual Word-by-Word Transliteration (Special RTL and Standard Latin).
3. Offline Audio Downloader Service.
4. Deep Ihya Tafsir Commentary Mapping.
"""

import unittest
import json
import os
import re
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
CHUNKS_DIR = os.path.join(ASSETS_DIR, "surahs_chunks")

class TestTranslationTransliterationOffline(unittest.TestCase):
    def test_haleem_and_cleary_translation_integrity(self):
        haleem_path = os.path.join(ASSETS_DIR, "haleem_en.json")
        cleary_path = os.path.join(ASSETS_DIR, "cleary_en.json")

        self.assertTrue(os.path.exists(haleem_path), "Missing haleem_en.json")
        self.assertTrue(os.path.exists(cleary_path), "Missing cleary_en.json")

        with open(haleem_path, "r", encoding="utf-8") as f:
            haleem = json.load(f)
        with open(cleary_path, "r", encoding="utf-8") as f:
            cleary = json.load(f)

        self.assertEqual(len(haleem), 6236, f"Haleem must have 6236 verses, got {len(haleem)}")
        self.assertEqual(len(cleary), 6236, f"Cleary must have 6236 verses, got {len(cleary)}")

        # Verify key opening verses
        self.assertIn("1:1", haleem)
        self.assertIn("1:1", cleary)
        self.assertIn("God", cleary["1:1"])
        print(f"[PASSED] Translation Integrity: Haleem (6236) and Cleary (6236) verified.")

    def test_chunk_dual_transliterations_and_translations(self):
        chunks_checked = 0
        total_words_checked = 0
        total_tafsir_entries = 0

        for s in range(1, 115):
            chunk_file = os.path.join(CHUNKS_DIR, f"surah_{s}.dat")
            self.assertTrue(os.path.exists(chunk_file), f"Missing chunk {chunk_file}")

            with open(chunk_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            verses = data.get("verses", [])
            self.assertGreater(len(verses), 0, f"Surah {s} has no verses")

            for v in verses:
                self.assertIn("translation", v)
                self.assertIn("haleemTranslation", v)
                self.assertIn("clearyTranslation", v)

                words = v.get("words", [])
                for w in words:
                    total_words_checked += 1
                    # Ensure translit (RTL) or latinTranslit is populated
                    self.assertTrue(
                        "translit" in w or "latinTranslit" in w or "transliteration" in w,
                        f"Word missing transliteration in Surah {s} Ayah {v['ayah']}"
                    )

            # Count tafsir entries
            tafsir = data.get("tafsir", {})
            for ayah_str, entries in tafsir.items():
                total_tafsir_entries += len(entries)

            chunks_checked += 1

        self.assertEqual(chunks_checked, 114, "All 114 chunks verified")
        self.assertGreater(total_words_checked, 75000, "All words enriched across 114 Surahs")
        self.assertGreaterEqual(total_tafsir_entries, 640, "Curated v10 non-repeating verse-specific Ihya Tafsir entries populated")
        print(f"[PASSED] Chunk Data: 114 Surahs, {total_words_checked} words with dual translit, {total_tafsir_entries} Ihya v9 tafsir entries.")

    def test_offline_audio_service_module(self):
        service_file = os.path.join(BASE_DIR, "src", "services", "offlineAudioService.ts")
        self.assertTrue(os.path.exists(service_file), "Missing offlineAudioService.ts")

        with open(service_file, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("class OfflineAudioService", content)
        self.assertIn("expo-file-system/legacy", content)
        self.assertIn("downloadSurah", content)
        self.assertIn("getLocalAudioUri", content)
        self.assertIn("isSurahDownloaded", content)
        self.assertIn("getEffectiveRemoteBaseUrl", content)
        print("[PASSED] Offline Audio Service: Validated offline download and local lookup APIs.")

    def test_v7_rootformer_15_5_tafsir_and_ligature_safe_highlighting(self):
        v7_path = os.path.join(ASSETS_DIR, "ihya_tafsir_v7_master.json")
        self.assertTrue(os.path.exists(v7_path), "Missing ihya_tafsir_v7_master.json")
        with open(v7_path, "r", encoding="utf-8") as f:
            v7 = json.load(f)

        self.assertGreaterEqual(len(v7), 2100, f"Expected >= 2100 verses in v7 Tafsir, got {len(v7)}")
        total_entries = sum(len(v) for v in v7.values())
        self.assertGreaterEqual(total_entries, 3800, f"Expected >= 3800 entries in v7 Tafsir, got {total_entries}")

        # Verify multi-book integration (Jawahir al-Quran, Mishkat al-Anwar, Al-Maqsad al-Asna, Ihya)
        all_books = {e.get("book_title", "") for entries in v7.values() for e in entries}
        self.assertTrue(any("Jawahir al-Quran" in b for b in all_books), "Jawahir al-Quran must be integrated")
        self.assertTrue(any("Mishkat al-Anwar" in b for b in all_books), "Mishkat al-Anwar must be integrated")
        self.assertTrue(any("Al-Maqsad al-Asna" in b for b in all_books), "Al-Maqsad al-Asna must be integrated")

        # Verify Rootformer Stage 15.7 Original Arabic Script `(الأصل العربي)` anchors and GPU telemetry exist
        import re
        asl_arabi_count = sum(
            1
            for entries in v7.values()
            for e in entries
            if re.search(r"\([\u0600-\u06FF\s]+\)", e.get("english", ""))
        )
        self.assertGreaterEqual(asl_arabi_count, 1500, f"Expected >= 1500 Stage 15.7 Asl-Arabi anchored passages, got {asl_arabi_count}")

        telem_path = os.path.join(BASE_DIR, "assets", "ihya_tafsir_v7_stage15_7_gpu_telemetry.json")
        self.assertTrue(os.path.exists(telem_path), "ihya_tafsir_v7_stage15_7_gpu_telemetry.json missing")
        with open(telem_path, "r", encoding="utf-8") as f:
            telem = json.load(f)
        self.assertEqual(telem.get("stage"), "15.7")
        self.assertGreaterEqual(telem.get("layer0_grounding_rate_pct", 0), 90.0)

        # Verify ligature-safe letter highlighting in NativeMushafWebView.tsx
        webview_path = os.path.join(BASE_DIR, "components", "NativeMushafWebView.tsx")
        with open(webview_path, "r", encoding="utf-8") as f:
            wv_content = f.read()
        self.assertIn(".char.passed-char", wv_content)
        self.assertIn("clearPassedChars", wv_content)
        print(f"[PASSED] v7 Rootformer Stage 15.7 Tafsir ({len(v7)} verses, {total_entries} passages, {asl_arabi_count} Asl-Arabi anchored, {telem.get('layer0_grounding_rate_pct')}% Layer-0 Grounded) & Ligature-Safe Highlighting verified.")

    def test_v8_rootformer_17_1_verse_specific_tafsir(self):
        v8_path = os.path.join(ASSETS_DIR, "ihya_tafsir_v8_master.json")
        self.assertTrue(os.path.exists(v8_path), "Missing ihya_tafsir_v8_master.json")
        with open(v8_path, "r", encoding="utf-8") as f:
            v8 = json.load(f)

        self.assertGreaterEqual(len(v8), 550, f"Expected >= 550 verses in v8 Tafsir, got {len(v8)}")
        total_entries = sum(len(v) for v in v8.values())
        self.assertGreaterEqual(total_entries, 700, f"Expected >= 700 entries in v8 Tafsir, got {total_entries}")

        telem_path = os.path.join(ASSETS_DIR, "ihya_tafsir_v8_stage17_1_telemetry.json")
        self.assertTrue(os.path.exists(telem_path), "ihya_tafsir_v8_stage17_1_telemetry.json missing")
        with open(telem_path, "r", encoding="utf-8") as f:
            telem = json.load(f)
        self.assertEqual(telem.get("edition"), "v8")
        self.assertEqual(telem.get("verse_list_entries"), 0)
        self.assertGreaterEqual(telem.get("mean_quality_score", 0), 95.0)
        print(f"[PASSED] v8 Rootformer Stage 17.1 Verse-Specific Tafsir ({len(v8)} verses, {total_entries} passages, q={telem.get('mean_quality_score')}, 0 verse-lists) verified.")

    def test_v9_rootformer_17_12_verse_and_consecutive_tafsir(self):
        v9_path = os.path.join(ASSETS_DIR, "ihya_tafsir_v9_master.json")
        self.assertTrue(os.path.exists(v9_path), "Missing ihya_tafsir_v9_master.json")
        with open(v9_path, "r", encoding="utf-8") as f:
            v9 = json.load(f)

        self.assertGreaterEqual(len(v9), 530, f"Expected >= 530 primary opening verses in v10 Tafsir, got {len(v9)}")
        total_entries = sum(len(v) for v in v9.values())
        self.assertGreaterEqual(total_entries, 640, f"Expected >= 640 unique non-repeating entries in v10 Tafsir, got {total_entries}")

        # Verify ZERO repeated multi-ayah commentaries on subsequent ayahs & full range coverage
        covered_vks = set()
        consec_links = 0
        for vk, entries in v9.items():
            s_num, a_num = map(int, vk.split(":"))
            for e in entries:
                rng = e.get("ayah_range")
                if e.get("is_consecutive_range") and isinstance(rng, list) and len(rng) == 2:
                    st_a, en_a = int(rng[0]), int(rng[1])
                    self.assertEqual(
                        a_num, st_a,
                        f"Multi-ayah passage [{st_a}-{en_a}] must NOT repeat on subsequent ayah {vk}!",
                    )
                    self.assertTrue(e.get("range_label_ar"), f"Missing range_label_ar on {vk}")
                    consec_links += 1
                    for a_i in range(st_a, en_a + 1):
                        covered_vks.add(f"{s_num}:{a_i}")
                else:
                    covered_vks.add(vk)

        self.assertGreaterEqual(len(covered_vks), 640, f"Expected >= 640 total covered verses, got {len(covered_vks)}")
        self.assertGreaterEqual(consec_links, 50, f"Expected >= 50 consecutive-ayah range links, got {consec_links}")

        # Verify iconic Surahs/verses are covered cleanly without repeating commentary across Al-Fatihah 1:3-7
        for required_vk in ("1:1", "1:2", "1:4", "1:5", "2:255", "24:35", "112:1", "112:4"):
            self.assertIn(required_vk, covered_vks, f"Expected iconic verse {required_vk} covered in v10 Tafsir")
        self.assertNotIn("1:3", v9, "Al-Fatihah 1:3 must not repeat 1:1-3 / 1:1-7 commentary")
        self.assertNotIn("1:4", v9, "Al-Fatihah 1:4 must not repeat 1:1-7 commentary")
        self.assertNotIn("1:5", v9, "Al-Fatihah 1:5 must not repeat 1:1-7 commentary")
        self.assertNotIn("1:7", v9, "Al-Fatihah 1:7 must not repeat 1:1-7 commentary")

        telem_path = os.path.join(ASSETS_DIR, "ihya_tafsir_v9_stage17_12_telemetry.json")
        self.assertTrue(os.path.exists(telem_path), "ihya_tafsir_v9_stage17_12_telemetry.json missing")
        with open(telem_path, "r", encoding="utf-8") as f:
            telem = json.load(f)
        self.assertIn(telem.get("edition"), ("v9", "v10"))
        self.assertEqual(telem.get("verse_list_entries"), 0)
        self.assertEqual(telem.get("broken_opening_entries"), 0)
        self.assertEqual(telem.get("foreign_script_leaks", 0), 0)
        self.assertEqual(telem.get("mustard_for_dharrah_leaks", 0), 0)
        self.assertEqual(telem.get("corrupt_q_ref_leaks", 0), 0)
        self.assertEqual(telem.get("repeated_multi_ayah_entries", 0), 0)
        self.assertGreaterEqual(telem.get("mean_quality_score", 0), 99.0)

        # Verify v10 supervised fix on Q. 36:9 (Riyadat al-Nafs, clean Companion honorific, no mustard seed)
        self.assertIn("36:9", v9)
        riyadah_36_9 = [e for e in v9["36:9"] if "Riyadat al-Nafs" in e.get("book_title", "")]
        self.assertTrue(riyadah_36_9, "Expected exact Kitab Riyadat al-Nafs attribution for 36:9")
        self.assertNotIn("mustard", riyadah_36_9[0]["english"].lower())
        self.assertNotIn("For this reason he said, may God, exalted be He, be pleased with him", riyadah_36_9[0]["english"])

        # Verify ZERO cut-off / dangling trailing stubs across ALL 666 v10 passages (v9.3.2)
        dangling_re = re.compile(
            r"(\.\.\.|…|:|;|—|-|\[[^\]]*(?:continue|follow|presence of the heart|omitted|etc|was previously|and so on|in the manner|until )[^\]]*\]\.?|continues\.?|\.\.\.\"|…\"|:\")$",
            re.I,
        )
        dangling_hits = []
        for vk, entries in v9.items():
            for e in entries:
                ar_s = (e.get("arabic") or "").strip()
                en_s = (e.get("english") or "").strip()
                if dangling_re.search(en_s) or re.search(r"(\.\.\.|…)", en_s[-120:]) or re.search(r"(\.\.\.|…|:)$", ar_s):
                    dangling_hits.append(vk)
        self.assertEqual(
            len(dangling_hits), 0,
            f"Found {len(dangling_hits)} cut-off/dangling commentary tails: {dangling_hits[:10]}"
        )
        # Spot-check Q. 2:44 (Mizan al-Amal Sec 58 -> 59) restored opening couplet + complete Imam Ali quote
        self.assertIn("2:44", v9)
        en_2_44 = v9["2:44"][0]["english"]
        ar_2_44 = v9["2:44"][0]["arabic"]
        self.assertNotIn("said:...", en_2_44)
        self.assertIn("Do not forbid a moral trait", en_2_44)
        self.assertIn("Two men have broken my back", en_2_44)
        self.assertIn("قصم ظهري رجلان", ar_2_44)

        # Verify TafsirModal direct touch swipe (right -> next ayah / next surah) and non-repeating range pointer UI
        modal_path = os.path.join(BASE_DIR, "src", "components", "TafsirModal.tsx")
        with open(modal_path, "r", encoding="utf-8") as f:
            modal_src = f.read()
        self.assertIn("onTouchStart={handleDirectTouchStart}", modal_src)
        self.assertIn("if (dx > 0)", modal_src)
        self.assertIn("navigate(curVerse.ayah + 1)", modal_src)
        self.assertIn("is_consecutive_range", modal_src)
        self.assertIn("coveredByRanges", modal_src)
        self.assertIn("commentedAyahs", modal_src)
        self.assertIn("tafsirFontScale", modal_src)
        self.assertIn("onChangeTafsirFontScale", modal_src)
        self.assertIn("fontToolbar", modal_src)
        self.assertIn("paddingHorizontal: 5", modal_src)
        self.assertNotIn("سورة {verse.surah} : آية {verse.ayah}", modal_src)
        app_path = os.path.join(BASE_DIR, "App.tsx")
        with open(app_path, "r", encoding="utf-8") as f:
            app_src = f.read()
        self.assertNotIn("surahSubInfo", app_src)
        self.assertIn("viewModeSegmentWrap", app_src)
        print(
            f"[PASSED] v10 Rootformer Stage 17.12 Clean BF16 Tafsir ({len(v9)} primary verses / {len(covered_vks)} covered, "
            f"{total_entries} non-repeating entries, {consec_links} multi-ayah ranges, 0 repeats, q={telem.get('mean_quality_score')}) verified."
        )

if __name__ == "__main__":
    unittest.main()
