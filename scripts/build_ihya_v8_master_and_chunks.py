#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_ihya_v8_master_and_chunks.py
==================================
Packages the Rootformer Stage 17.1 GPU-verified, verse-specific commentaries
(`data/ihya_v8_translated.jsonl`) into `assets/ihya_tafsir_v8_master.json`
and injects them into all 114 `surah_*.dat` chunks (assets + Android assets).
"""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent
IN_JSONL = BASE_DIR / "data" / "ihya_v8_translated.jsonl"
OUT_V8_MASTER = BASE_DIR / "assets" / "ihya_tafsir_v8_master.json"
OUT_V2_COMPAT = BASE_DIR / "assets" / "ihya_tafsir_v2.json"
OUT_TELEMETRY = BASE_DIR / "assets" / "ihya_tafsir_v8_stage17_1_telemetry.json"
ASSETS_CHUNKS = BASE_DIR / "assets" / "surahs_chunks"
ANDROID_CHUNKS = BASE_DIR / "android" / "app" / "src" / "main" / "assets" / "surahs"

VERSE_LIST_RE = re.compile(r"(?:من سورة .{2,30}(?:آية|آيات)\s*:|ست وأربعون آية|سبع آيات\s*:)")


def main() -> None:
    rows = [json.loads(line) for line in IN_JSONL.read_text(encoding="utf-8").splitlines() if line.strip()]
    kept = [
        r for r in rows
        if r.get("status") == "translated_stage17_1" and int(r.get("quality_score", 0)) >= 65
    ]

    v8_master: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    scores: List[int] = []
    asl_arabi_count = 0

    for r in kept:
        vk = r["verse_key"]
        en = (r.get("english") or "").strip()
        if en and en[-1] not in ".!?)”\"'}»]:":
            en = en + "."
        if re.search(r"\([\u0600-\u06FF]", en):
            asl_arabi_count += 1
        scores.append(int(r.get("quality_score", 100)))
        v8_master[vk].append(
            {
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
                "edition": "v8_rootformer_17_1",
                "quality_score": int(r.get("quality_score", 100)),
            }
        )

    # Sort verse keys naturally
    ordered_v8 = dict(
        sorted(v8_master.items(), key=lambda kv: tuple(int(x) for x in kv[0].split(":")))
    )

    OUT_V8_MASTER.write_text(json.dumps(ordered_v8, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_V2_COMPAT.write_text(json.dumps(ordered_v8, ensure_ascii=False), encoding="utf-8")

    telemetry = {
        "edition": "v8",
        "model": "Rootformer Stage 17.1 (Al-Muḥaqqiq al-Mudaqqiq)",
        "unique_verses": len(ordered_v8),
        "total_passages": sum(len(v) for v in ordered_v8.values()),
        "rejected_non_commentary": len(rows) - len(kept),
        "mean_quality_score": round(sum(scores) / max(1, len(scores)), 2),
        "asl_arabi_anchored_passages": asl_arabi_count,
        "verse_list_entries": sum(
            1 for entries in ordered_v8.values() for e in entries if VERSE_LIST_RE.search(e["arabic"])
        ),
    }
    OUT_TELEMETRY.write_text(json.dumps(telemetry, ensure_ascii=False, indent=2), encoding="utf-8")

    # Inject v8 tafsir into all 114 surah_*.dat chunks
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
            if vk in ordered_v8:
                v["hasIhya"] = True
                surah_tafsir[str(ayah)] = ordered_v8[vk]
                total_injected += len(ordered_v8[vk])
            else:
                v["hasIhya"] = False
        data["tafsir"] = surah_tafsir

        payload = json.dumps(data, ensure_ascii=False)
        chunk_path.write_text(payload, encoding="utf-8")
        (ANDROID_CHUNKS / f"surah_{s}.dat").write_text(payload, encoding="utf-8")

    print("v8 Telemetry:", json.dumps(telemetry, ensure_ascii=False, indent=2))
    print(f"Injected {total_injected} v8 entries into 114 surah_*.dat chunks.")


if __name__ == "__main__":
    main()
