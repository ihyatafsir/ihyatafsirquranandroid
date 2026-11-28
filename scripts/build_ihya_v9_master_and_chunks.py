#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_ihya_v9_master_and_chunks.py
==================================
Packages the Rootformer-27B Stage 17.12 (`Al-Muḥaqqiq al-Muṣaddiq`) verified,
verse-focused & consecutive-ayah commentaries (`data/ihya_v9_translated.jsonl`)
into:
  - `assets/ihya_tafsir_v9_master.json`
  - `assets/ihya_tafsir_v2.json` (compatibility mirror)
  - `assets/ihya_tafsir_v9_stage17_12_telemetry.json`
  - All 114 `assets/surahs_chunks/surah_*.dat` + `android/app/src/main/assets/surahs/surah_*.dat`
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent
IN_JSONL = BASE_DIR / "data" / "ihya_v9_translated.jsonl"
OUT_V9_MASTER = BASE_DIR / "assets" / "ihya_tafsir_v9_master.json"
OUT_V2_COMPAT = BASE_DIR / "assets" / "ihya_tafsir_v2.json"
OUT_TELEMETRY = BASE_DIR / "assets" / "ihya_tafsir_v9_stage17_12_telemetry.json"
ASSETS_CHUNKS = BASE_DIR / "assets" / "surahs_chunks"
ANDROID_CHUNKS = BASE_DIR / "android" / "app" / "src" / "main" / "assets" / "surahs"

VERSE_LIST_RE = re.compile(
    r"(?:من سورة .{2,30}(?:آية|آيات)\s*:|ست وأربعون آية|سبع آيات\s*:|عشر آيات\s*:)"
)


def main() -> None:
    rows = [json.loads(line) for line in IN_JSONL.read_text(encoding="utf-8").splitlines() if line.strip()]

    kept: List[Dict[str, Any]] = []
    dropped_qa: Counter[str] = Counter()
    for r in rows:
        if r.get("status") != "translated_stage17_12":
            dropped_qa[r.get("status", "unknown")] += 1
            continue
        q = int(r.get("quality_score", 0))
        flags = set(r.get("quality_flags") or [])
        if q < 90 or flags:
            dropped_qa[f"qa_flagged_{sorted(flags)[0]}" if flags else "low_quality_lt90"] += 1
            continue
        en = (r.get("english") or "").strip()
        if not en or en[0].islower() or en.startswith(("{...", "...", "}", ")", "]")):
            dropped_qa["broken_en_opening"] += 1
            continue
        kept.append(r)

    v9_master: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    scores: List[int] = []
    asl_arabi_count = 0
    consec_passages = 0
    seen_per_verse: Dict[str, set] = defaultdict(set)

    for r in kept:
        en = (r.get("english") or "").strip()
        if en and en[-1] not in ".!?)”\"'}»]:":
            en = en + "."
        if re.search(r"\([\u0600-\u06FF]", en):
            asl_arabi_count += 1
        scores.append(int(r.get("quality_score", 100)))

        surah = int(r["surah"])
        st_a, en_a = [int(x) for x in r["ayah_range"]]
        is_consec = en_a > st_a
        if is_consec:
            consec_passages += 1

        entry_obj: Dict[str, Any] = {
            "arabic": r["arabic"],
            "english": en,
            "book_title": r.get("book_title", "إحياء علوم الدين (Ihya Ulum al-Din)"),
            "section_title_ar": r.get("section_title_ar"),
            "section_title_en": r.get("section_title_en"),
            "section_index": r.get("section_index"),
            "anchors": r.get("anchors"),
            "content_type": r.get("content_type", "spiritual"),
            "badge": r.get("badge", "Insight"),
            "topic": r.get("topic", ""),
            "ayah_range": [st_a, en_a],
            "is_consecutive_range": is_consec,
            "range_label_ar": f"تفسير متصل للآيات {st_a}–{en_a}" if is_consec else None,
            "range_label_en": f"Continuous Passage {surah}:{st_a}–{en_a}" if is_consec else None,
            "edition": "v9_rootformer_17_12",
            "quality_score": int(r.get("quality_score", 100)),
            "_priority": int(r.get("priority", 80)),
            "_spec": float(r.get("specificity_score", 0.0)),
        }

        for vk in r.get("verse_keys", [r["verse_key"]]):
            sig = r["arabic"][:80]
            if sig in seen_per_verse[vk]:
                continue
            seen_per_verse[vk].add(sig)
            v9_master[vk].append(dict(entry_obj))

    # Sort entries per verse (highest priority spiritual works & specificity first) and strip internal sort keys
    ordered_v9: Dict[str, List[Dict[str, Any]]] = {}
    for vk in sorted(v9_master.keys(), key=lambda k: tuple(int(x) for x in k.split(":"))):
        items = sorted(
            v9_master[vk],
            key=lambda e: (e["_priority"], e["quality_score"], e["_spec"]),
            reverse=True,
        )
        cleaned_items = []
        for e in items[:3]:
            e.pop("_priority", None)
            e.pop("_spec", None)
            cleaned_items.append(e)
        ordered_v9[vk] = cleaned_items

    OUT_V9_MASTER.write_text(json.dumps(ordered_v9, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_V2_COMPAT.write_text(json.dumps(ordered_v9, ensure_ascii=False), encoding="utf-8")

    surahs_covered = sorted({int(k.split(":")[0]) for k in ordered_v9.keys()})
    telemetry = {
        "edition": "v9",
        "model": "Rootformer-27B Stage 17.12 (Al-Muḥaqqiq al-Muṣaddiq)",
        "model_repo": "enver/rootformer-v17.12-muhaqqiq-musaddiq",
        "unique_verses": len(ordered_v9),
        "surahs_covered": len(surahs_covered),
        "unique_translated_passages": len(kept),
        "consecutive_range_passages": consec_passages,
        "total_verse_links": sum(len(v) for v in ordered_v9.values()),
        "dropped_or_rejected": dict(dropped_qa),
        "mean_quality_score": round(sum(scores) / max(1, len(scores)), 2),
        "asl_arabi_anchored_passages": asl_arabi_count,
        "broken_opening_entries": sum(
            1
            for entries in ordered_v9.values()
            for e in entries
            if (e["english"][0].islower() if e["english"] else True) or ("}" in e["arabic"][:40] and "{" not in e["arabic"][:40])
        ),
        "verse_list_entries": sum(
            1 for entries in ordered_v9.values() for e in entries if VERSE_LIST_RE.search(e["arabic"])
        ),
    }
    OUT_TELEMETRY.write_text(json.dumps(telemetry, ensure_ascii=False, indent=2), encoding="utf-8")

    # Inject v9 tafsir into all 114 surah_*.dat chunks
    total_injected = 0
    for s in range(1, 115):
        chunk_path = ASSETS_CHUNKS / f"surah_{s}.dat"
        if not chunk_path.exists():
            continue
        data = json.loads(chunk_path.read_text(encoding="utf-8"))
        surah_tafsir: Dict[str, List[Dict[str, Any]]] = {}
        for v in data.get("verses", []):
            ayah = v.get("ayah")
            vk = f"{s}:{ayah}"
            if vk in ordered_v9:
                v["hasIhya"] = True
                surah_tafsir[str(ayah)] = ordered_v9[vk]
                total_injected += len(ordered_v9[vk])
            else:
                v["hasIhya"] = False
        data["tafsir"] = surah_tafsir

        payload = json.dumps(data, ensure_ascii=False)
        chunk_path.write_text(payload, encoding="utf-8")
        (ANDROID_CHUNKS / f"surah_{s}.dat").write_text(payload, encoding="utf-8")

    print("v9 Telemetry:", json.dumps(telemetry, ensure_ascii=False, indent=2))
    print(f"Injected {total_injected} v9 verse-linked entries into 114 surah_*.dat chunks.")


if __name__ == "__main__":
    main()
