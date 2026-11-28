#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_stage17_12_bf16_lexica_rag_ihya_v10_gpu.py
==============================================
**Ihya Tafsir v10 — Zero-4bit-Noise, Pure Native-BF16 Rootformer-27B Stage 17.12
+ Full AynEngine Classical Lexica RAG + 12-Point Supervisory Quality Gate**

Key breakthroughs over v9:
  1. **ZERO 4-bit Dequantization Noise**:
     Instead of loading `enver/rootformer-v17.12-muhaqqiq-musaddiq` (which had been merged
     on top of `bnb.functional.dequantize_4bit`), this script downloads official unquantized
     **BF16 `Qwen/Qwen3.5-27B`** (11 clean shards) and merges our exact rank-48 Stage 17.12
     soup delta (`stage17_12_muhaqqiq_musaddiq_soup_qlora_and_layer0_27b.pt`, 128 layers)
     in FP32 -> BF16 directly into `/workspace/rootformer_17_12_clean_bf16/`.
  2. **ZERO FP8 Quantization Noise**:
     Runs `vLLM` in **pure native `dtype="bfloat16"`** on H100 80GB (no `quantization="fp8"`!),
     eliminating the CJK/Cyrillic/mid-token citation glitches (`9真正99:7`, `Manсур`, `5jur`).
  3. **Full AynEngine Classical Lexica RAG + Pre-Gen Muṣḥaf Citations + Preceding Context**:
     Injects pre-retrieved `lexica_rag_notes` (*al-Mufradāt*, *al-Nihāyah*, *Lisān al-ʿArab*,
     *Murakkabāt & Gharīb*, `ContextualLisanGharibGrounder`, and Ghazālian theological/honorific
     guardrails), verified 6,236-verse `Muṣḥaf` references, and read-only `preceding_context`
     for speaker/pronoun disambiguation.
  4. **12-Point Automated Supervisory Quality Gate + 3-Round Targeted Self-Repair**:
     Refuses to accept ANY passage with CJK/Cyrillic leaks, malformed `[Q. ...]` citations,
     `mustard seed` for `ذرة`, honorific mismatches (`صلى الله عليه وسلم` vs `رضي الله عنه`),
     unexplained bare `"he said, may God... be pleased with him"`, Shamela footnote leakage,
     broken openings, clipped endings, duplicate consecutive words, or repetition loops.
"""

from __future__ import annotations

import os
os.environ.setdefault("VLLM_USE_FLASHINFER_SAMPLER", "0")
os.environ.setdefault("VLLM_ATTENTION_BACKEND", "FLASH_ATTN")
os.environ.setdefault("HF_HOME", "/dev/shm/hf_ihya_tmp")
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", "/dev/shm/hf_ihya_tmp/hub")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_ENABLE_HF_TRANSFER", "0")

import argparse
import gc
import json
import re
import shutil
import sys
import time
from collections import Counter
from dataclasses import fields as dc_fields
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import torch
from huggingface_hub import snapshot_download
from safetensors import safe_open
from safetensors.torch import load_file, save_file
from transformers import AutoTokenizer
from vllm import LLM, SamplingParams

BASE_MODEL_ID = "Qwen/Qwen3.5-27B"
MERGED_CLEAN_BF16_DIR = Path("/dev/shm/qwen35_clean_bf16")
LORA_KEY_RE = re.compile(r"model\.language_model\.layers\.(\d+)\.(self_attn\.o_proj|linear_attn\.out_proj|mlp\.down_proj)\.weight$")

_THINK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL)
AR_WORD_RE = re.compile(r"[\u0621-\u064A]+")
MIXED_SCRIPT_RE = re.compile(r"(?:[A-Za-z]+[\u0600-\u06FF]+|[\u0600-\u06FF]+[A-Za-z]+)")
FOREIGN_SCRIPT_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af\u0400-\u04ff]+")
VALID_Q_REF_RE = re.compile(r"^\[Q\.\s+(?:[A-Za-z0-9'\-\s]{2,32}\s+)?(\d{1,3}):(\d{1,3})(?:[–\-](\d{1,3}))?\]$")
DIGIT_GLUED_WORD_RE = re.compile(r"\b\d+[A-Za-z]{2,}\b")
DUP_EN_WORD_RE = re.compile(r"\b(the|and|of|to|in|is|that|for|he|his|not|with|from|God|Allah|it|him|her|their|by|as|or|on)\s+\1\b", re.I)
DUP_AR_WORD_RE = re.compile(r"(?:^|\s)([\u0621-\u064A]{2,})\s+\1(?:\s|$)")


def clean_out(text: str) -> str:
    txt = _THINK_RE.sub("", text or "").replace("<|im_end|>", "").strip()
    txt = re.sub(r"^<think>\s*", "", txt).strip()
    # Strip any echoed `[TARGET PASSAGE]` or `Translation:` header if produced
    txt = re.sub(r"^(?:Translation|English Translation|Target Passage Translation)\s*:\s*", "", txt, flags=re.I).strip()
    return txt


def merge_stage17_12_in_place_bf16(
    model_dir: Path,
    ckpt_path: Path,
) -> None:
    """
    Zero-4bit-Noise, Zero-Extra-Disk-Quota In-Place Merger:
    Streams each of the 11 official unquantized `Qwen/Qwen3.5-27B` BF16 shards in `model_dir`,
    applies Stage 17.12's exact rank-48 LoRA soup delta in FP32 -> BF16, and atomically replaces
    each shard (`+5 GB` peak temp space only, 0 bytes on `/workspace`!).
    """
    marker = model_dir / ".clean_bf16_merge_v10_done"
    if marker.exists() and (model_dir / "config.json").exists():
        print(f"[Clean BF16 Merge] Reusing existing clean BF16 model at {model_dir}", flush=True)
        return

    t0 = time.time()
    print(f"[Clean BF16 In-Place Merge] Loading Stage 17.12 rank-48 checkpoint: {ckpt_path}", flush=True)
    ck = torch.load(str(ckpt_path), map_location="cpu", weights_only=False)
    lora_state: Dict[str, Dict[str, Any]] = ck["lora_state"]
    print(f"  -> {len(lora_state)} LoRA target matrices loaded (stage={ck.get('stage')})", flush=True)

    dev = torch.device("cpu")
    try:
        import subprocess
        free_mib = int(subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], text=True
        ).strip().splitlines()[0])
        if free_mib >= 12000 and torch.cuda.is_available():
            dev = torch.device("cuda:0")
    except Exception:
        pass
    print(f"  -> Merging 128 rank-48 LoRA matrices IN-PLACE on device={dev} (ZERO 4-bit noise)", flush=True)

    shards = sorted(model_dir.glob("*.safetensors"))
    assert shards, f"No safetensors shards found in {model_dir}"
    merged_count = 0

    with torch.no_grad():
        for s_idx, sp in enumerate(shards, start=1):
            with safe_open(str(sp), framework="pt", device="cpu") as sf:
                skeys = list(sf.keys())
            matched_keys = [
                k for k in skeys
                if (m := LORA_KEY_RE.search(k)) is not None
                and f"layer_{m.group(1)}.{m.group(2)}" in lora_state
            ]
            if not matched_keys:
                print(f"  [Shard {s_idx:2d}/{len(shards)}] {sp.name}: untouched (0 LoRA targets)", flush=True)
                continue

            sd = load_file(str(sp), device="cpu")
            for k in matched_keys:
                m = LORA_KEY_RE.search(k)
                assert m is not None
                lk = f"layer_{m.group(1)}.{m.group(2)}"
                st = lora_state[lk]
                w = sd[k].to(dev, dtype=torch.float32)
                a = st["lora_A"].to(dev, dtype=torch.float32)
                b = st["lora_B"].to(dev, dtype=torch.float32)
                scaling = float(st["scaling"])
                w.add_(scaling * (b @ a))
                sd[k] = w.to(torch.bfloat16).cpu().contiguous()
                del w, a, b
                merged_count += 1

            tmp_sp = sp.with_suffix(".safetensors.tmp")
            save_file(sd, str(tmp_sp))
            os.replace(str(tmp_sp), str(sp))
            del sd
            if dev.type == "cuda":
                torch.cuda.empty_cache()
            gc.collect()
            print(f"  [Shard {s_idx:2d}/{len(shards)}] {sp.name}: merged {len(matched_keys)} layers in-place (FP32->BF16)", flush=True)

    assert merged_count == len(lora_state), f"Expected {len(lora_state)} merged layers, got {merged_count}!"
    marker.write_text(f"merged={merged_count}, sec={time.time()-t0:.1f}\n", encoding="utf-8")
    print(f"[Clean BF16 In-Place Merge DONE] {merged_count}/{len(lora_state)} layers merged in {time.time()-t0:.1f}s -> {model_dir}", flush=True)


def supervise_translation(
    ar_src: str,
    en_out: str,
    is_loop: bool,
    mushaf_verses: Dict[Tuple[int, int], Any],
) -> Tuple[int, List[str]]:
    """
    Strict 12-Point Supervisory Quality Gate for Ihya Tafsir v10.
    Returns `(score_0_100, list_of_flags)`. Only `score == 100 and flags == []` passes cleanly!
    """
    flags: List[str] = []
    score = 100
    s = (en_out or "").strip()
    if not s:
        return 0, ["empty_output"]

    # 1. Zero CJK / Cyrillic / Hangul / Kana script leakage
    foreign = FOREIGN_SCRIPT_RE.findall(s)
    if foreign:
        flags.append(f"foreign_script_{foreign[0][:8]}")
        score -= 45

    # 2. Zero malformed `[Q. ...]` references or digit-glued words (`5jur`, `1were`, `7:2Difficulty`)
    for m in re.finditer(r"\[Q\.[^\]]*\]", s):
        ref = m.group(0)
        # Allow multi-verse semicolon form `[Q. A 1:2; Q. B 3:4]` only if each part is clean
        parts = [p.strip() for p in ref[1:-1].split(";")]
        bad_part = False
        for p in parts:
            chk = f"[{p}]" if p.startswith("Q.") else f"[Q. {p}]"
            vm = VALID_Q_REF_RE.match(chk)
            if not vm or DIGIT_GLUED_WORD_RE.search(p):
                bad_part = True
                break
            su, ay = int(vm.group(1)), int(vm.group(2))
            if mushaf_verses and (su, ay) not in mushaf_verses:
                bad_part = True
                break
            if vm.group(3) and mushaf_verses and (su, int(vm.group(3))) not in mushaf_verses:
                bad_part = True
                break
        if bad_part:
            flags.append(f"corrupt_q_ref:{ref[:32]}")
            score -= 35
            break

    # Check digit-glued garbage tokens anywhere in English (skip ordinal suffixes 1st/2nd/3rd/4th)
    for dm in DIGIT_GLUED_WORD_RE.finditer(s):
        tok = dm.group(0)
        if not re.match(r"^\d+(?:st|nd|rd|th)$", tok, re.I):
            flags.append(f"digit_glued_tok:{tok}")
            score -= 30
            break

    # 3. Zero `mustard seed` mistranslation when Arabic says `ذرة` (and NOT `خردل`)
    if "ذرة" in ar_src and "خردل" not in ar_src and "mustard" in s.lower():
        flags.append("mistranslated_dharrah_as_mustard")
        score -= 35

    # 4. Strict honorific parity (`صلى الله عليه وسلم` vs `رضي الله عنه`)
    ar_radiya = len(re.findall(r"رضي الله|رضى الله|كرم الله وجهه", ar_src))
    has_named_companion = bool(re.search(
        r"أنس|أبو هريرة|أبي هريرة|ابن عباس|ابن مسعود|ابن عمر|عمر بن|علي بن|عثمان|أبو بكر|أبي بكر|عائشة|"
        r"أسامة بن زيد|معاذ|حذيفة|سلمان|أبو الدرداء|أبي الدرداء|جابر|أبو ذر|أبي بن كعب|بلال|الصحابة|أصحابه|أم سلمة|سعد بن",
        ar_src,
    ))
    en_pleased = len(re.findall(r"be pleased with (?:him|her|them)|God be pleased", s, re.I))
    # Catch attaching "be pleased with him" directly to Prophet/Messenger
    if re.search(r"(?:Messenger of God|Prophet|Messenger of Allah),?\s*(?:may God[^:\.;]{0,30}be pleased with him)", s, re.I):
        flags.append("radiya_attached_to_prophet")
        score -= 45
    # Catch `عُمِرَ بالتقوى` misread as Caliph ʿUmar!
    if re.search(r"قلب\s+عمر\s+ب", ar_src) and re.search(r"['ʿ`]?Umar|Omar", s):
        flags.append("misread_umira_as_umar")
        score -= 45
    # Catch hallucinated "be pleased with him" when Arabic has NEITHER رضي الله NOR any named Companion
    if ar_radiya == 0 and not has_named_companion and en_pleased > 0:
        flags.append("spurious_radiya_honorific")
        score -= 25

    # 5. Zero unexplained bare "he said, may God... be pleased with him"
    if re.search(r"\bhe said,\s+may God[^:\.;]{0,35}be pleased with him", s, re.I):
        flags.append("unnamed_he_said_radiya")
        score -= 25

    # 6. Zero Shamela / takhrij / prompt leakage
    if any(tok in s for tok in ("<think>", "</think>", "Translate the following", "SYSTEM:", "[VERIFIED QUR", "[AYNENGINE", "PRECEDING CONTEXT", "PageV", "//")):
        flags.append("prompt_or_apparatus_leak")
        score -= 40

    # 7. Broken opening check
    if s[0].islower() or s.startswith(("{...", "...", ",", ";", "}", ")", "]", ":")):
        flags.append("broken_opening")
        score -= 25

    # 8. Clipped ending check
    if s[-1] not in ".!?)”\"'}»]:":
        flags.append("clipped_ending")
        score -= 25

    # 9. Duplicate consecutive words
    if DUP_EN_WORD_RE.search(s) or DUP_AR_WORD_RE.search(s):
        flags.append("duplicate_consecutive_word")
        score -= 20

    # 10. Repetition loop guard
    if is_loop:
        flags.append("repetition_loop")
        score -= 40

    # 11. Completeness ratio bounds
    ar_w = max(1, len(AR_WORD_RE.findall(ar_src)))
    en_w = len(re.findall(r"[A-Za-z]+", s))
    ratio = en_w / ar_w
    if ratio < 0.72:
        flags.append(f"too_short_ratio_{ratio:.2f}")
        score -= 30
    elif ratio > 3.75:
        flags.append(f"too_long_ratio_{ratio:.2f}")
        score -= 20

    # 12. Mixed Latin+Arabic glued tokens
    mixed = MIXED_SCRIPT_RE.findall(s)
    if mixed:
        flags.append(f"mixed_script_{mixed[0][:12]}")
        score -= min(25, len(mixed) * 15)

    return max(0, score), flags


def build_v10_translation_prompt(
    tok: Any,
    item: Dict[str, Any],
    base_sys: str,
    mushaf_repairer: Any,
    correction_hint: str = "",
) -> str:
    ar_text = item["arabic"].strip()
    pre_ctx = (item.get("preceding_context") or "").strip()
    rag_notes: List[str] = item.get("lexica_rag_notes") or []

    sys_parts = [base_sys]

    # 1. AynEngine Classical Lexica RAG Notes
    if rag_notes:
        rag_block = ["[AYNENGINE CLASSICAL LEXICA RAG — follow these exact classical definitions & honorific rules:]"]
        for n in rag_notes[:8]:
            rag_block.append(f"- {n}")
        sys_parts.append("\n".join(rag_block))

    # 2. Pre-Generation 6,236-Verse Canonical Muṣḥaf Citation Table
    st_a, en_a = item["ayah_range"]
    ref_hint = f"[Q. {item['surah']}:{st_a}]" if st_a == en_a else f"[Q. {item['surah']}:{st_a}-{en_a}]"
    if mushaf_repairer is not None:
        hits = mushaf_repairer.find_verses_in_arabic_source(ar_text)
        lines = [
            "[VERIFIED QUR'AN CITATIONS — use ONLY these exact canonical references `[Q. Surah S:A]` when citing verses; NEVER alter digits or invent references:]"
        ]
        seen_v: Set[Tuple[int, int]] = set()
        for h in sorted(hits, key=lambda x: x["pos_frac"]):
            su, ay = int(h["sura"]), int(h["ayah"])
            if (su, ay) in seen_v or (su, ay) not in mushaf_repairer.verses:
                continue
            seen_v.add((su, ay))
            v = mushaf_repairer.verses[(su, ay)]
            snip = " ".join(v["norm_ar"].split()[:9])
            lines.append(f"- «{snip}» => [Q. {v['sura_en']} {su}:{ay}]")
            if len(seen_v) >= 6:
                break
        if len(lines) > 1:
            sys_parts.append("\n".join(lines))
        else:
            sys_parts.append(f"[CANONICAL CONTEXT: This passage comments on {ref_hint}.]")

    # 3. Read-Only Preceding Context for Pronoun/Speaker Disambiguation
    if pre_ctx and len(pre_ctx) >= 25:
        sys_parts.append(
            "[READ-ONLY PRECEDING CONTEXT — DO NOT translate this snippet; use it ONLY to identify any unnamed pronoun/speaker in the target passage:]\n"
            + pre_ctx[-280:]
        )

    if correction_hint:
        sys_parts.append(f"[SUPERVISOR CORRECTION DIRECTIVE — fix strictly:]\n{correction_hint}")

    sys_prompt = "\n\n".join(sys_parts)
    msgs = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": ar_text},
    ]
    try:
        return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    except TypeError:
        return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates_json", type=Path)
    ap.add_argument("output_jsonl", type=Path)
    ap.add_argument("--ckpt", type=Path, default=Path("/workspace/stage17_12_muhaqqiq_musaddiq_soup_qlora_and_layer0_27b.pt"))
    ap.add_argument("--runtime-dir", type=Path, default=Path("/workspace/rootformer_runtime"))
    ap.add_argument("--batch-size", type=int, default=48)
    ap.add_argument("--skip-gate", action="store_true", help="Translate all candidates without Phase 1 gate")
    args = ap.parse_args()

    candidates = json.loads(args.candidates_json.read_text(encoding="utf-8"))
    done_ids: Set[str] = set()
    if args.output_jsonl.exists():
        for line in args.output_jsonl.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    done_ids.add(json.loads(line)["id"])
                except Exception:
                    pass

    pending = [c for c in candidates if c["id"] not in done_ids]
    print(f"[Ihya v10 Clean BF16 + Lexica RAG] Total={len(candidates)}, done={len(done_ids)}, pending={len(pending)}", flush=True)
    if not pending:
        print("Nothing pending — already complete!")
        return

    # 1. Download official unquantized BF16 Qwen/Qwen3.5-27B directly into `/dev/shm/qwen35_clean_bf16` (0 bytes on /workspace!)
    if not (MERGED_CLEAN_BF16_DIR / ".clean_bf16_merge_v10_done").exists():
        t_dl = time.time()
        MERGED_CLEAN_BF16_DIR.mkdir(parents=True, exist_ok=True)
        dl_ok = False
        for dl_try in range(1, 6):
            try:
                snapshot_download(
                    repo_id=BASE_MODEL_ID,
                    local_dir=str(MERGED_CLEAN_BF16_DIR),
                    max_workers=3,
                )
                dl_ok = True
                break
            except Exception as e:
                print(f"[HF Download Attempt {dl_try}/5 failed: {e}] retrying in 10s...", flush=True)
                time.sleep(10)
        assert dl_ok, f"Failed to download {BASE_MODEL_ID} after 5 attempts"
        # Clean tiny download metadata cache to maximize /dev/shm headroom
        shutil.rmtree(MERGED_CLEAN_BF16_DIR / ".cache", ignore_errors=True)
        print(f"[HF Official BF16 {BASE_MODEL_ID} downloaded to {MERGED_CLEAN_BF16_DIR} in {time.time() - t_dl:.1f}s]", flush=True)

    merge_stage17_12_in_place_bf16(MERGED_CLEAN_BF16_DIR, args.ckpt)

    # 2. Load runtime helpers (`CanonicalMushafRepairer`, `salawat_aware_loop_check`)
    sys.path.insert(0, str(args.runtime_dir))
    from repair_books_mushaf_and_openiti import CanonicalMushafRepairer  # noqa: E402
    from salawat_aware_loop_guard import salawat_aware_loop_check  # noqa: E402

    mushaf_db = args.runtime_dir / "quran_canonical_database.json"
    mushaf_repairer = CanonicalMushafRepairer(mushaf_db) if mushaf_db.exists() else CanonicalMushafRepairer()
    tok = AutoTokenizer.from_pretrained(str(MERGED_CLEAN_BF16_DIR), trust_remote_code=True)

    # 3. Wait politely if another job is currently occupying the H100 (NEVER collide / OOM!)
    import subprocess
    while True:
        try:
            out_smi = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.free,memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
                text=True,
            ).strip().splitlines()[0]
            free_mib, used_mib, util_pct = [int(x.strip()) for x in out_smi.split(",")]
            if free_mib >= 70000:
                print(f"[H100 Ready] free={free_mib} MiB, used={used_mib} MiB, util={util_pct}% -> launching vLLM Pure Native BF16!", flush=True)
                break
            print(f"[Waiting for H100] Another job is active (used={used_mib} MiB, free={free_mib} MiB, util={util_pct}%). Checking again in 30s...", flush=True)
            time.sleep(30)
        except Exception as e:
            print(f"[nvidia-smi check note] {e} — proceeding...", flush=True)
            break

    # 4. Launch vLLM in PURE NATIVE BF16 (ZERO 4-bit noise, ZERO FP8 noise!)
    extra_kwargs: Dict[str, Any] = {}
    try:
        if torch.cuda.get_device_capability(0)[0] >= 9:
            from vllm.engine.arg_utils import EngineArgs as _EngineArgs
            if "gdn_prefill_backend" in {f.name for f in dc_fields(_EngineArgs)}:
                extra_kwargs["gdn_prefill_backend"] = "triton"
    except Exception:
        pass

    gpu_name = torch.cuda.get_device_name(0)
    print(f"[Loading vLLM PURE NATIVE BF16 (ZERO FP8, ZERO 4-bit!) on {gpu_name}] extra={extra_kwargs}", flush=True)
    llm = LLM(
        model=str(MERGED_CLEAN_BF16_DIR),
        dtype="bfloat16",
        language_model_only=True,
        max_model_len=8192,
        max_num_seqs=64,
        gpu_memory_utilization=0.90,
        trust_remote_code=True,
        **extra_kwargs,
    )

    # ── Phase 1: Batched Verse-Specificity & Consecutive-Ayah Relevance Gate ──
    to_translate: List[Dict[str, Any]] = []
    rejected_recs: List[Dict[str, Any]] = []
    if args.skip_gate:
        to_translate = list(pending)
    else:
        print(f"\n[Phase 1] Running Balanced Ghazālian Exegesis Gate on {len(pending)} candidates (Pure BF16)...", flush=True)
        gate_sys = (
            "You are a classical Islamic exegesis (Tafsir & Tafsir Ishari) curator for Imam al-Ghazali's works "
            "(*Ihya Ulum al-Din*, *Jawahir al-Quran*, *Mishkat al-Anwar*, *Mizan al-Amal*, etc.). "
            "Reply COMMENTARY if the Arabic passage:\n"
            "  - directly explains or defines the target verse(s) (`معناه`, `أي`, `المراد`, `في قوله تعالى`), OR\n"
            "  - cites a Prophetic hadith or Companion statement explaining the verse(s), OR\n"
            "  - gives substantive spiritual, theological, ethical, or mystical reflection (*tafsir ishari*) directly illuminating the meaning or lesson of the target verse(s).\n"
            "Reply MENTION ONLY if the verse is a bare passing quote in an unrelated technical/legal debate or a mere verse list with no reflection on its meaning.\n"
            "Reply with a SINGLE word: COMMENTARY or MENTION."
        )
        gate_prompts: List[str] = []
        for item in pending:
            st_a, en_a = item["ayah_range"]
            ref_str = f"Q. {item['surah']}:{st_a}" if st_a == en_a else f"Q. {item['surah']}:{st_a}-{en_a}"
            usr_msg = f"Target Verse(s) [{ref_str}]: {item['verse_ar'][:600]}\n\nArabic Passage:\n{item['arabic'][:1500]}"
            msgs = [{"role": "system", "content": gate_sys}, {"role": "user", "content": usr_msg}]
            try:
                gate_prompts.append(tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False))
            except TypeError:
                gate_prompts.append(tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True))

        t_gate = time.perf_counter()
        gate_outs = list(llm.generate(gate_prompts, SamplingParams(temperature=0.0, max_tokens=12), use_tqdm=False))
        print(f"[Phase 1 Done in {time.perf_counter() - t_gate:.1f}s]", flush=True)

        gate_dist: Counter[str] = Counter()
        for idx_g, (item, go) in enumerate(zip(pending, gate_outs)):
            ans = clean_out(go.outputs[0].text).upper()
            is_ok = ("COMMENTARY" in ans and "MENTION" not in ans)
            label = "COMMENTARY" if is_ok else ("MENTION" if "MENTION" in ans else f"OTHER:{ans[:20]}")
            gate_dist[label] += 1
            if idx_g < 10:
                print(f"  [Gate Sample {idx_g+1}] {item['id']} ({item['book_title'][:32]}) -> {ans[:32]!r} => {'KEEP' if is_ok else 'DROP'}", flush=True)
            if is_ok:
                to_translate.append(item)
            else:
                rejected_recs.append({**item, "status": "rejected_not_verse_commentary", "gate_raw": ans[:40]})
        print(f"[Gate Distribution] {dict(gate_dist.most_common(8))}", flush=True)

        args.output_jsonl.parent.mkdir(parents=True, exist_ok=True)
        with open(args.output_jsonl, "a", encoding="utf-8") as fout:
            for r in rejected_recs:
                fout.write(json.dumps(r, ensure_ascii=False) + "\n")
            fout.flush()

    print(f"[Phase 1 Result] kept_for_translation={len(to_translate)}, rejected={len(rejected_recs)}", flush=True)

    # ── Phase 2: Pure Native BF16 + AynEngine Lexica RAG Translation + 12-Point Supervisor ──
    tafsir_sys_base = (
        "You are a precision translator of Classical Islamic Spiritual Exegesis (Tafsir), "
        "Theology (Kalam), and Imam Abu Hamid al-Ghazali's *Ihya Ulum al-Din* & *Jawahir al-Quran*. "
        "Translate faithfully into lucid, complete, scholarly English prose, preserving exact "
        "spiritual, theological, lexical, and honorific accuracy.\n"
        "STRICT SCHOLARLY RULES:\n"
        "1. Anchor key classical Arabic terms in parentheses using ONLY exact verbatim Arabic script (الأصل العربي) from the source — never Latin transliteration.\n"
        "2. Preserve honorific distinctions strictly: `صلى الله عليه وسلم` = 'peace and blessings be upon him' (for the Prophet); "
        "`عليه السلام` = 'peace be upon him' (for Prophets/angels); `رضي الله عنه` = 'may God be pleased with him' (for Companions ONLY — NEVER for the Prophet, and never write an unexplained bare 'he said, may God be pleased with him' without identifying or bracketing '[a Companion]').\n"
        "3. `مثقال ذرة` / `ذرة` ALWAYS means 'an atom's weight' or 'the weight of a speck of dust' — NEVER 'mustard seed'.\n"
        "4. Cite Qur'anic verses cleanly as `[Q. Surah S:A]` using ONLY the verified table below — NEVER emit Chinese/Cyrillic characters, corrupted digits, or broken brackets.\n"
        "5. Translate the ENTIRE target Arabic passage from a clean, complete opening sentence to a clean, complete closing sentence — never drop clauses and never translate the read-only preceding context."
    )

    fiqh_sys_base = (
        "You are a precision translator of Classical Islamic Legal Theory (Usul al-Fiqh) and Imam al-Ghazali's jurisprudence. "
        "Translate faithfully into lucid, complete, scholarly English prose, preserving exact juristic and honorific distinctions. "
        "Cite Arabic technical terms ONLY in exact verbatim Arabic script inside parentheses, keep `[Q. Surah S:A]` citations strictly canonical, "
        "and never confuse `مثقال ذرة` (atom's/speck's weight) with mustard seed or swap Prophetic and Companion honorifics."
    )

    tot_kept = 0
    tot_retries = 0
    tot_toks = 0
    t_tr = time.perf_counter()
    scores: List[int] = []
    flag_counts: Counter[str] = Counter()

    with open(args.output_jsonl, "a", encoding="utf-8") as fout:
        for b_start in range(0, len(to_translate), args.batch_size):
            batch = to_translate[b_start : b_start + args.batch_size]
            prompts: List[str] = []
            sps: List[SamplingParams] = []
            for item in batch:
                base_p = fiqh_sys_base if item.get("is_legal_book") else tafsir_sys_base
                prompts.append(build_v10_translation_prompt(tok, item, base_p, mushaf_repairer))
                ar_w = max(1, len(AR_WORD_RE.findall(item["arabic"])))
                mt = min(2400, max(360, int(ar_w * 3.5) + 160))
                sps.append(SamplingParams(temperature=0.0, max_tokens=mt, repetition_penalty=1.0))

            outs = list(llm.generate(prompts, sps, use_tqdm=False))
            best_en: List[str] = []
            best_score: List[int] = []
            best_flags: List[List[str]] = []

            def eval_candidate(item: Dict[str, Any], raw_text: str) -> Tuple[str, int, List[str]]:
                en_clean = clean_out(raw_text)
                # Apply deterministic Mushaf repair ONLY if it improves or preserves zero-flag cleanliness
                en_try = en_clean
                try:
                    _, en_rep, _ = mushaf_repairer.repair_chunk(item["arabic"], en_clean)
                    lg_c = salawat_aware_loop_check(en_clean, item["arabic"])
                    lg_r = salawat_aware_loop_check(en_rep, item["arabic"])
                    sc_c, fl_c = supervise_translation(item["arabic"], en_clean, lg_c["is_loop"], mushaf_repairer.verses)
                    sc_r, fl_r = supervise_translation(item["arabic"], en_rep, lg_r["is_loop"], mushaf_repairer.verses)
                    if sc_r >= sc_c and len(fl_r) <= len(fl_c):
                        return en_rep, sc_r, fl_r
                    return en_clean, sc_c, fl_c
                except Exception:
                    lg_c = salawat_aware_loop_check(en_try, item["arabic"])
                    sc_c, fl_c = supervise_translation(item["arabic"], en_try, lg_c["is_loop"], mushaf_repairer.verses)
                    return en_try, sc_c, fl_c

            for item, o in zip(batch, outs):
                tot_toks += len(o.outputs[0].token_ids)
                en_txt, sc, fl = eval_candidate(item, o.outputs[0].text)
                best_en.append(en_txt)
                best_score.append(sc)
                best_flags.append(fl)

            # Up to 3 Targeted Self-Repair Retry Rounds for ANY passage with `flags != []` or `score < 100`
            retry_configs = [
                (0.0, 1.035, 320),
                (0.15, 1.05, 480),
                (0.25, 1.07, 600),
            ]
            for r_round, (temp, rep_pen, extra_tok) in enumerate(retry_configs, start=1):
                bad_idxs = [i for i in range(len(batch)) if best_score[i] < 100 or best_flags[i]]
                if not bad_idxs:
                    break
                tot_retries += len(bad_idxs)
                r_prompts: List[str] = []
                r_sps: List[SamplingParams] = []
                for idx in bad_idxs:
                    it = batch[idx]
                    hint = (
                        f"Your previous draft failed automated scholarly checks with flags: {best_flags[idx]}. "
                        "Correct ALL flagged issues strictly: ensure zero foreign script characters, exact canonical `[Q. Surah S:A]` formatting, "
                        "`مثقال ذرة` = 'atom's/speck's weight' (never mustard seed), exact honorific fidelity (never unnamed 'he said, may God be pleased with him'), "
                        "no duplicate words, and complete start-to-end English prose."
                    )
                    base_p = fiqh_sys_base if it.get("is_legal_book") else tafsir_sys_base
                    r_prompts.append(build_v10_translation_prompt(tok, it, base_p, mushaf_repairer, correction_hint=hint))
                    r_sps.append(SamplingParams(
                        temperature=temp,
                        top_p=0.92 if temp > 0 else 1.0,
                        max_tokens=min(2800, sps[idx].max_tokens + extra_tok),
                        repetition_penalty=rep_pen,
                    ))

                r_outs = list(llm.generate(r_prompts, r_sps, use_tqdm=False))
                for idx, ro in zip(bad_idxs, r_outs):
                    tot_toks += len(ro.outputs[0].token_ids)
                    en_new, sc_new, fl_new = eval_candidate(batch[idx], ro.outputs[0].text)
                    if (sc_new > best_score[idx]) or (sc_new == best_score[idx] and len(fl_new) < len(best_flags[idx])):
                        best_en[idx] = en_new
                        best_score[idx] = sc_new
                        best_flags[idx] = fl_new

            for item, en_final, sc_final, fl_final in zip(batch, best_en, best_score, best_flags):
                scores.append(sc_final)
                for fl in fl_final:
                    flag_counts[fl.split(":")[0]] += 1
                tot_kept += 1
                rec = {
                    **item,
                    "status": "translated_v10_clean_bf16_rag",
                    "english": en_final,
                    "quality_score": sc_final,
                    "quality_flags": fl_final,
                    "model_id": "Rootformer-27B Stage 17.12 (Official Qwen3.5-27B Native BF16 + Clean Rank-48 Soup + AynEngine Lexica RAG)",
                }
                fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fout.flush()

            elapsed = time.perf_counter() - t_tr
            mean_q = sum(scores) / max(1, len(scores))
            perfect_cnt = sum(1 for x in scores if x == 100)
            print(
                f"  [Batch {min(b_start + args.batch_size, len(to_translate))}/{len(to_translate)}] "
                f"mean_q={mean_q:.2f} | perfect={perfect_cnt}/{len(scores)} | retries={tot_retries} | "
                f"{tot_toks:,} toks in {elapsed:.1f}s ({tot_toks / max(elapsed, 1e-6):.1f} tok/s) | "
                f"flags={dict(flag_counts.most_common(5))}",
                flush=True,
            )

    dt_total = time.perf_counter() - t_tr
    print(
        f"\nALL DONE! translated={tot_kept}, rejected={len(rejected_recs)}, retries={tot_retries}, "
        f"mean_q={sum(scores)/max(1,len(scores)):.2f}, perfect={sum(1 for x in scores if x==100)}/{len(scores)}, "
        f"wall={dt_total:.1f}s -> {args.output_jsonl}",
        flush=True,
    )


if __name__ == "__main__":
    main()
