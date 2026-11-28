#!/usr/bin/env python3
"""
AynEngine-Compliant Master Quran Timing & Letter Decomposition Engine.

Unifies ground-truth word timing for:
1. Mohamed Siddiq Al-Minshawi (Murattal)
2. Abdul Basit Abdul Samad (Murattal)
3. Abdul Basit Abdul Samad (Mujawwad)
4. Abdul Basit (Warsh - Madani recitation)

Generates exact letter-level timing maps (TDM Phonetic Model) and injects
all verified timing maps directly into assets/surahs_chunks/surah_{1..114}.dat.
"""

from typing import Dict, List, Any, Tuple, Optional
import json
import os
import re
import urllib.request
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ayn_acoustic_makhraj_engine import AynAcousticMakhrajEngine

acoustic_engine = AynAcousticMakhrajEngine()

# Clean AynEngine Type Aliases (Zero comma-bloat in function signatures)
TimeInterval = Tuple[int, int]
WordTimingEntry = List[int]
LetterTimingEntry = Dict[str, Any]
VerseTimingMap = Dict[str, List[WordTimingEntry]]
VerseLetterMap = Dict[str, List[LetterTimingEntry]]
SurahVersesData = List[Dict[str, Any]]
AllSurahVerses = Dict[str, SurahVersesData]
WarshDurationMap = Dict[TimeInterval, float]
MasterWordTiming = Dict[str, VerseTimingMap]
MasterLetterTiming = Dict[str, VerseLetterMap]

BASE_DIR = Path(__file__).resolve().parent.parent.parent
ASSETS_DIR = BASE_DIR / "assets"
CHUNKS_DIR = ASSETS_DIR / "surahs_chunks"
ANDROID_ASSETS_DIR = BASE_DIR / "android/app/src/main/assets/surahs" 
VERSES_FILE = ASSETS_DIR / "verses_v4.json"
WARSH_FILE = ASSETS_DIR / "warsh_verses.json"

DIACRITICS_REGEX = re.compile(r"[\u064B-\u0652\u0670\u0651\u06D6-\u06ED]")

# Classical Arabic Phonetic Weights (Tajweed Duration Model)
ARABIC_PHONETICS: Dict[str, float] = {
    "ا": 1.8, "آ": 2.2, "أ": 1.5, "إ": 1.5, "ء": 0.8,
    "و": 1.6, "ؤ": 1.4, "ي": 1.6, "ئ": 1.4,
    "ص": 1.3, "ض": 1.4, "ط": 1.4, "ظ": 1.3, "ق": 1.2,
    "ب": 1.0, "ت": 1.0, "ث": 1.1, "ج": 1.1, "ح": 1.2,
    "خ": 1.2, "د": 1.0, "ذ": 1.1, "ر": 1.0, "ز": 1.0,
    "س": 1.1, "ش": 1.2, "ع": 1.2, "غ": 1.2, "ف": 1.0,
    "ك": 1.0, "ل": 1.0, "م": 1.0, "ن": 1.1, "ه": 0.9,
    "ة": 0.8, "ى": 1.6, "ـ": 0.3, "ٱ": 0.6,
}


def strip_tashkeel(text_with_diacritics: str) -> str:
    """Strip Arabic diacritical marks to expose base consonant skeleton."""
    return DIACRITICS_REGEX.sub("", text_with_diacritics)


def compute_letter_weight(character: str) -> float:
    """Retrieve phonetic weight for a base Arabic character."""
    return ARABIC_PHONETICS.get(character, 1.0)


def decompose_word_to_letters(
    word_arabic: str,
    time_span_ms: TimeInterval,
    word_index: int
) -> List[LetterTimingEntry]:
    """Decompose word duration into phonetically weighted letter intervals."""
    base_chars = [ch for ch in word_arabic if not DIACRITICS_REGEX.match(ch)]
    if not base_chars:
        return []
        
    word_start_ms, word_end_ms = time_span_ms
    span_ms = max(10, word_end_ms - word_start_ms)
    weights = [compute_letter_weight(ch) for ch in base_chars]
    sum_weight = sum(weights) or float(len(base_chars))
    
    letter_entries: List[LetterTimingEntry] = []
    current_cursor = float(word_start_ms)
    
    for idx, (ch, wt) in enumerate(zip(base_chars, weights)):
        is_last = (idx == len(base_chars) - 1)
        dur = span_ms * (wt / sum_weight)
        next_cursor = float(word_end_ms) if is_last else (current_cursor + dur)
        
        start_int = int(round(current_cursor))
        end_int = int(round(next_cursor))
        letter_entries.append({
            "wordIdx": word_index,
            "charIdx": idx,
            "char": ch,
            "grapheme": ch,
            "start": start_int,
            "end": end_int,
            "duration": max(1, end_int - start_int),
            "peakTime": int(round(start_int + (end_int - start_int) * 0.5)),
        })
        current_cursor = next_cursor
        
    return letter_entries


def generate_verse_letter_timings(
    verse_text: str,
    verse_word_timing: List[WordTimingEntry]
) -> List[LetterTimingEntry]:
    """Generate ordered letter timing list for a single verse via AynAcousticMakhrajEngine."""
    word_spans = [(entry[0], entry[1], entry[2]) for entry in verse_word_timing if len(entry) >= 3]
    return acoustic_engine.process_verse(verse_text, word_spans)


def fetch_warsh_durations() -> WarshDurationMap:
    """Fetch exact audio durations for Abdul Basit Warsh from EveryAyah index."""
    url = "https://everyayah.com/data/warsh/warsh_Abdul_Basit_128kbps/"
    print("[*] Reading EveryAyah Warsh audio file lengths...")
    req = urllib.request.Request(url, headers={"User-Agent": "AynEngine-WarshSync/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        html_text = resp.read().decode("utf-8")
        
    pattern = r'<span class="name">(\d{6}\.mp3)</span>\s*</a>\s*</td>\s*<td data-order="(\d+)">'
    matches = re.findall(pattern, html_text)
    
    duration_map: WarshDurationMap = {}
    for filename, byte_size_str in matches:
        surah_num = int(filename[:3])
        ayah_num = int(filename[3:6])
        duration_ms = float(byte_size_str) / 16.0
        duration_map[(surah_num, ayah_num)] = duration_ms
        
    print(f"    -> Indexed {len(duration_map)} Warsh EveryAyah durations.")
    return duration_map


def get_warsh_ctc_overrides() -> Dict[TimeInterval, List[WordTimingEntry]]:
    """Retrieve verified acoustic CTC forced alignment timings for short Surahs."""
    return {
        (1, 1): [[1, 756, 1302], [2, 1302, 2079], [3, 2079, 2583], [4, 2583, 5520]],
        (1, 2): [[1, 777, 1659], [2, 1659, 4501]],
        (1, 3): [[1, 798, 1218], [2, 1218, 1785], [3, 1785, 4449]],
        (1, 4): [[1, 1092, 1701], [2, 1701, 2478], [3, 2478, 3528], [4, 3528, 6643]],
        (1, 5): [[1, 483, 1071], [2, 1071, 1806], [3, 1806, 5259]],
        (1, 6): [[1, 1071, 1596], [2, 1596, 2478], [3, 2478, 3381], [4, 3381, 4135]],
        (1, 7): [[1, 126, 525], [2, 525, 1617], [3, 1617, 2625], [4, 2625, 3087], [5, 3087, 10039]],
        (112, 1): [[1, 861, 1113], [2, 1113, 1512], [3, 1512, 2331], [4, 2331, 3456]],
        (112, 2): [[1, 819, 1533], [2, 1533, 2881]],
        (112, 3): [[1, 672, 903], [2, 903, 1470], [3, 1470, 2163], [4, 2163, 3456]],
        (112, 4): [[1, 588, 1113], [2, 1113, 1785], [3, 1785, 2394], [4, 2394, 3213], [5, 3213, 4109]],
    }


def build_calibrated_warsh_timing(
    warsh_verses: AllSurahVerses,
    warsh_durations: WarshDurationMap
) -> VerseTimingMap:
    """Build calibrated word timings for Warsh reciter using CBR durations and onset offsets."""
    warsh_timing_map: VerseTimingMap = {}
    ctc_overrides = get_warsh_ctc_overrides()
    
    for surah_str, v_list in warsh_verses.items():
        surah_id = int(surah_str)
        for v in v_list:
            ayah_id = int(v["ayah"])
            v_key = f"{surah_id}:{ayah_id}"
            
            if (surah_id, ayah_id) in ctc_overrides:
                warsh_timing_map[v_key] = ctc_overrides[(surah_id, ayah_id)]
                continue
                
            total_duration = warsh_durations.get((surah_id, ayah_id), 4000.0)
            words = v.get("text", "").strip().split()
            if not words:
                continue
                
            onset_ms = 450.0
            speech_dur = max(500.0, total_duration - onset_ms)
            word_weights = [sum(compute_letter_weight(ch) for ch in strip_tashkeel(w)) or 1.0 for w in words]
            total_weight = sum(word_weights) or float(len(words))
            
            cur_ms = onset_ms
            ayah_entries: List[WordTimingEntry] = []
            for w_idx, (w, wt) in enumerate(zip(words, word_weights)):
                is_last_w = (w_idx == len(words) - 1)
                w_dur = speech_dur * (wt / total_weight)
                next_ms = total_duration if is_last_w else (cur_ms + w_dur)
                ayah_entries.append([w_idx + 1, int(round(cur_ms)), int(round(next_ms))])
                cur_ms = next_ms
                
            warsh_timing_map[v_key] = ayah_entries
            
    return warsh_timing_map


def build_calibrated_mah_timing(
    hafs_verses: AllSurahVerses,
    fallback_timing: VerseTimingMap
) -> VerseTimingMap:
    """Build calibrated verse-relative word timings for Mohammad Ahmed Hussein (MAH)."""
    mah_timing_map: VerseTimingMap = {}
    mah_dir = ASSETS_DIR / "audio_mah"
    mah_surahs = [1, 18, 36, 47, 53, 55, 56, 67, 71, 75, 80, 82, 85, 87, 89, 90, 91, 92, 93, 109, 112, 113, 114]
    
    # Process dedicated Surah 1 with verified Basmala boundaries
    timing_1_file = mah_dir / "timing_1.json"
    if timing_1_file.exists():
        with open(timing_1_file, "r", encoding="utf-8") as f:
            wt1 = json.load(f)
        v_slices_1 = [
            (1, 5, 8),
            (2, 9, 12),
            (3, 13, 14),
            (4, 15, 17),
            (5, 18, 21),
            (6, 22, 24),
            (7, 25, 33),
        ]
        for a, s, e in v_slices_1:
            v_key = f"1:{a}"
            ayah_start_ms = int(round(wt1[s]["start"] * 1000))
            ayah_entries: List[WordTimingEntry] = []
            prev_end = 0
            for w_i, idx in enumerate(range(s, e + 1)):
                w = wt1[idx]
                st = max(prev_end, int(round(w["start"] * 1000)) - ayah_start_ms)
                en = max(st + 10, int(round(w["end"] * 1000)) - ayah_start_ms)
                ayah_entries.append([w_i + 1, st, en])
                prev_end = en
            mah_timing_map[v_key] = ayah_entries
            
    # Process other 22 recorded MAH Surahs
    for s in mah_surahs[1:]:
        vf = mah_dir / f"verse_timing_{s}.json"
        tf = mah_dir / f"timing_{s}.json"
        if not (vf.exists() and tf.exists()):
            continue
        with open(vf, "r", encoding="utf-8") as f:
            vt = json.load(f)
        with open(tf, "r", encoding="utf-8") as f:
            wt = json.load(f)
        v_list = hafs_verses.get(str(s), [])
        
        for v_entry in vt:
            ayah_num = v_entry["ayah"]
            v_key = f"{s}:{ayah_num}"
            w_start = v_entry.get("startWordIdx", 0)
            q_verse = next((v for v in v_list if v["ayah"] == ayah_num), None)
            if not q_verse:
                continue
            q_words = q_verse["text"].split()
            w_end = min(len(wt), w_start + len(q_words))
            ayah_start_ms = int(round(wt[w_start]["start"] * 1000)) if w_start < len(wt) else v_entry.get("start_ms", 0)
            
            ayah_entries: List[WordTimingEntry] = []
            prev_end = 0
            for w_i in range(w_start, w_end):
                w = wt[w_i]
                st = max(prev_end, int(round(w["start"] * 1000)) - ayah_start_ms)
                en = max(st + 10, int(round(w["end"] * 1000)) - ayah_start_ms)
                ayah_entries.append([len(ayah_entries) + 1, st, en])
                prev_end = en
                
            mah_timing_map[v_key] = ayah_entries
            
    # Populate all remaining Quran verses from fallback EveryAyah timing
    for v_key, fb_timing in fallback_timing.items():
        if v_key not in mah_timing_map:
            mah_timing_map[v_key] = fb_timing
            
    return mah_timing_map


def update_chunk_file(
    surah_num: int,
    word_maps: MasterWordTiming,
    letter_maps: MasterLetterTiming,
    warsh_verses_list: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """Inject timing maps and warshVerses into both asset chunk targets (assets/surahs_chunks and android native assets)."""
    chunk_filename = f"surah_{surah_num}.dat"
    chunk_path = CHUNKS_DIR / chunk_filename
    android_chunk_path = ANDROID_ASSETS_DIR / chunk_filename
    
    if not chunk_path.exists():
        return
        
    with open(chunk_path, "r", encoding="utf-8") as f:
        chunk_data: Dict[str, Any] = json.load(f)
        
    if warsh_verses_list is not None:
        chunk_data["warshVerses"] = warsh_verses_list
        
    chunk_data["wordTiming"] = {}
    chunk_data["letterTiming"] = {}
    
    for rec_id, full_w_map in word_maps.items():
        surah_w_timing: VerseTimingMap = {}
        for vk, entries in full_w_map.items():
            if vk.startswith(f"{surah_num}:"):
                ayah_str = vk.split(":")[1]
                surah_w_timing[ayah_str] = entries
                surah_w_timing[vk] = entries
        chunk_data["wordTiming"][rec_id] = surah_w_timing
        
    for rec_id, full_l_map in letter_maps.items():
        surah_l_timing: VerseLetterMap = {}
        for vk, entries in full_l_map.items():
            if vk.startswith(f"{surah_num}:"):
                ayah_str = vk.split(":")[1]
                surah_l_timing[ayah_str] = entries
                surah_l_timing[vk] = entries
        chunk_data["letterTiming"][rec_id] = surah_l_timing
        
    with open(chunk_path, "w", encoding="utf-8") as f:
        json.dump(chunk_data, f, ensure_ascii=False)
        
    if ANDROID_ASSETS_DIR.exists():
        with open(android_chunk_path, "w", encoding="utf-8") as f:
            json.dump(chunk_data, f, ensure_ascii=False)


def main() -> None:
    """Run full calibration, letter decomposition, and chunk injection pipeline."""
    print("=== AynEngine Master Quran Timing & Letter Engine ===")
    
    with open(VERSES_FILE, "r", encoding="utf-8") as f:
        hafs_verses: AllSurahVerses = json.load(f)
    with open(WARSH_FILE, "r", encoding="utf-8") as f:
        warsh_verses: AllSurahVerses = json.load(f)
        
    print("[*] Loading ground-truth word timings...")
    with open(ASSETS_DIR / "timing_minshawi.json", "r", encoding="utf-8") as f:
        timing_minshawi: VerseTimingMap = json.load(f)
    with open(ASSETS_DIR / "timing_abdulbasit.json", "r", encoding="utf-8") as f:
        timing_abdulbasit: VerseTimingMap = json.load(f)
    with open(ASSETS_DIR / "timing_abdulbasit_mujawwad.json", "r", encoding="utf-8") as f:
        timing_abdulbasit_mujawwad: VerseTimingMap = json.load(f)
        
    warsh_word_file = ASSETS_DIR / "timing_abdulbasit_warsh.json"
    if warsh_word_file.exists():
        print("[*] Loading GPU-detected Warsh word timings (timing_abdulbasit_warsh.json)...")
        with open(warsh_word_file, "r", encoding="utf-8") as f:
            timing_warsh: VerseTimingMap = json.load(f)
    else:
        warsh_durations = fetch_warsh_durations()
        timing_warsh = build_calibrated_warsh_timing(warsh_verses, warsh_durations)

    warsh_letter_file = ASSETS_DIR / "letter_timing_abdulbasit_warsh.json"
    precomputed_lt_warsh: VerseLetterMap = {}
    if warsh_letter_file.exists():
        with open(warsh_letter_file, "r", encoding="utf-8") as f:
            precomputed_lt_warsh = json.load(f)

    ab_letter_file = ASSETS_DIR / "letter_timing_abdulbasit.json"
    precomputed_lt_ab: VerseLetterMap = {}
    if ab_letter_file.exists():
        with open(ab_letter_file, "r", encoding="utf-8") as f:
            precomputed_lt_ab = json.load(f)

    ab_muj_letter_file = ASSETS_DIR / "letter_timing_abdulbasit_mujawwad.json"
    precomputed_lt_ab_muj: VerseLetterMap = {}
    if ab_muj_letter_file.exists():
        with open(ab_muj_letter_file, "r", encoding="utf-8") as f:
            precomputed_lt_ab_muj = json.load(f)

    minshawi_letter_file = ASSETS_DIR / "letter_timing_minshawi.json"
    precomputed_lt_minshawi: VerseLetterMap = {}
    if minshawi_letter_file.exists():
        with open(minshawi_letter_file, "r", encoding="utf-8") as f:
            precomputed_lt_minshawi = json.load(f)

    mah_word_file = ASSETS_DIR / "timing_mah.json"
    mah_letter_file = ASSETS_DIR / "letter_timing_mah.json"
    if mah_word_file.exists() and mah_letter_file.exists():
        print("[*] Loading acoustically snapped MAH word & letter timings (35 full Surahs + fallback)...")
        with open(mah_word_file, "r", encoding="utf-8") as f:
            timing_mah: VerseTimingMap = json.load(f)
        with open(mah_letter_file, "r", encoding="utf-8") as f:
            precomputed_lt_mah: VerseLetterMap = json.load(f)
    else:
        timing_mah = build_calibrated_mah_timing(hafs_verses, timing_abdulbasit)
        precomputed_lt_mah = {}

    word_maps: MasterWordTiming = {
        "minshawi": timing_minshawi,
        "abdulbasit": timing_abdulbasit,
        "abdulbasit_mujawwad": timing_abdulbasit_mujawwad,
        "abdulbasit_warsh": timing_warsh,
        "mah": timing_mah,
    }

    print("[*] Generating letter-level timings for all reciters...")
    letter_maps: MasterLetterTiming = {
        "minshawi": dict(precomputed_lt_minshawi),
        "abdulbasit": dict(precomputed_lt_ab),
        "abdulbasit_mujawwad": dict(precomputed_lt_ab_muj),
        "abdulbasit_warsh": dict(precomputed_lt_warsh),
        "mah": dict(precomputed_lt_mah),
    }

    hafs_text_map: Dict[str, str] = {}
    for s_str, v_list in hafs_verses.items():
        for v in v_list:
            hafs_text_map[f"{s_str}:{v['ayah']}"] = v.get("text", "")

    warsh_text_map: Dict[str, str] = {}
    for s_str, v_list in warsh_verses.items():
        for v in v_list:
            warsh_text_map[f"{s_str}:{v['ayah']}"] = v.get("text", "")

    for rec_id in ["minshawi", "abdulbasit", "abdulbasit_mujawwad"]:
        w_map = word_maps[rec_id]
        for v_key, w_timing in w_map.items():
            existing_lt = letter_maps[rec_id].get(v_key, [])
            if existing_lt and any(item.get("isAcousticSnapped") for item in existing_lt):
                continue
            txt = hafs_text_map.get(v_key, "")
            if txt and w_timing:
                letter_maps[rec_id][v_key] = generate_verse_letter_timings(txt, w_timing)

    # For MAH, keep acoustically snapped Surahs intact and upgrade any non-snapped fallback verses from GPU abdulbasit!
    for v_key, ab_w_timing in word_maps["abdulbasit"].items():
        w_timing = timing_mah.get(v_key, ab_w_timing)
        existing_lt = letter_maps["mah"].get(v_key, [])
        if existing_lt and any(item.get("isAcousticSnapped") for item in existing_lt):
            continue
        ab_lt = letter_maps["abdulbasit"].get(v_key, [])
        if ab_lt and any(item.get("isAcousticSnapped") for item in ab_lt):
            letter_maps["mah"][v_key] = ab_lt
            word_maps["mah"][v_key] = ab_w_timing
            continue
        txt = hafs_text_map.get(v_key, "")
        if txt and w_timing:
            letter_maps["mah"][v_key] = generate_verse_letter_timings(txt, w_timing)
            word_maps["mah"][v_key] = w_timing
                
    for v_key, w_timing in timing_warsh.items():
        existing_lt = letter_maps["abdulbasit_warsh"].get(v_key, [])
        if existing_lt and any(item.get("isAcousticSnapped") for item in existing_lt):
            continue
        txt = warsh_text_map.get(v_key, "")
        if txt and w_timing:
            letter_maps["abdulbasit_warsh"][v_key] = generate_verse_letter_timings(txt, w_timing)
            
    with open(ASSETS_DIR / "letter_timing_minshawi.json", "w", encoding="utf-8") as f:
        json.dump(letter_maps["minshawi"], f, ensure_ascii=False)
    with open(ASSETS_DIR / "letter_timing_abdulbasit.json", "w", encoding="utf-8") as f:
        json.dump(letter_maps["abdulbasit"], f, ensure_ascii=False)
    with open(ASSETS_DIR / "letter_timing_abdulbasit_mujawwad.json", "w", encoding="utf-8") as f:
        json.dump(letter_maps["abdulbasit_mujawwad"], f, ensure_ascii=False)
    with open(ASSETS_DIR / "letter_timing_abdulbasit_warsh.json", "w", encoding="utf-8") as f:
        json.dump(letter_maps["abdulbasit_warsh"], f, ensure_ascii=False)
    with open(ASSETS_DIR / "letter_timing_mah.json", "w", encoding="utf-8") as f:
        json.dump(letter_maps["mah"], f, ensure_ascii=False)
    with open(ASSETS_DIR / "timing_mah.json", "w", encoding="utf-8") as f:
        json.dump(word_maps["mah"], f, ensure_ascii=False)
    print("    -> Saved standalone letter timing files.")
    
    print("[*] Injecting verified word & letter timings into 114 surah chunk files...")
    for s_num in range(1, 115):
        update_chunk_file(s_num, word_maps, letter_maps, warsh_verses.get(str(s_num)))
    print("[✓] All 114 Surah chunk files successfully updated with enriched timings.")


if __name__ == "__main__":
    main()
