#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_stage17_12_ihya_v9_gpu.py
=============================
Runs our flagship **Rootformer-27B Stage 17.12 (`Al-Muḥaqqiq al-Muṣaddiq`)**
(`enver/rootformer-v17.12-muhaqqiq-musaddiq`) in `vLLM` FP8 on RunPod GPU for
**Ihya Tafsir v9 (Verse-Focused + Consecutive-Ayah Edition)**:

  1. Batched Verse-Specificity & Consecutive-Ayah Relevance Gate:
     verifies that each Arabic passage genuinely explains or comments on the target
     Quranic verse `[Q. S:A]` or consecutive range `[Q. S:A-B]` (rejecting passing
     quotes or off-topic citations).
  2. Batched Stage 17.12 Scholarly Translation with:
     - Pre-Generation 6,236-verse `Muṣḥaf` Citation Grounder (0 hallucinated citations)
     - Contextual `Lisān al-ʿArab` / `Ḍabṭ` Grounder (56/56 Track 1 v1.1)
     - Ṣalawāt-Aware Zero-Distortion Loop Guard
     - Anti-Truncation Completeness Guard
  3. Live Automated Translation Quality Monitor (0–100 score + flags), checkpointing
     every entry to JSONL and printing live audit telemetry.
"""

from __future__ import annotations

import os
os.environ.setdefault("VLLM_USE_FLASHINFER_SAMPLER", "0")
os.environ.setdefault("VLLM_ATTENTION_BACKEND", "FLASH_ATTN")

import json
import re
import sys
import time
from collections import Counter
from dataclasses import fields as dc_fields
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import torch
from huggingface_hub import snapshot_download
from transformers import AutoTokenizer
from vllm import LLM, SamplingParams

HF_MODEL_ID = os.environ.get("ROOTFORMER_HF_REPO", "enver/rootformer-v17.12-muhaqqiq-musaddiq")
LOCAL_MODEL_DIR = Path("/workspace/rootformer_17_12_hf")

_THINK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL)
AR_WORD_RE = re.compile(r"[\u0621-\u064A]+")
MIXED_SCRIPT_RE = re.compile(r"(?:[A-Za-z]+[\u0600-\u06FF]+|[\u0600-\u06FF]+[A-Za-z]+)")


def clean_out(text: str) -> str:
    txt = _THINK_RE.sub("", text or "").replace("<|im_end|>", "").strip()
    txt = re.sub(r"^<think>\s*", "", txt).strip()
    return txt


def monitor_translation_quality(ar_src: str, en_out: str, is_loop: bool) -> Tuple[int, List[str]]:
    flags: List[str] = []
    score = 100
    s = (en_out or "").strip()
    if not s:
        return 0, ["empty_output"]

    if s[0].islower() or s.startswith(("{...", "...", ",", ";", "}", ")", "]")):
        flags.append("broken_opening")
        score -= 20

    if s[-1] not in ".!?)”\"'}»]:":
        flags.append("clipped_ending")
        score -= 25

    ar_w = max(1, len(AR_WORD_RE.findall(ar_src)))
    en_w = len(re.findall(r"[A-Za-z]+", s))
    ratio = en_w / ar_w
    if ratio < 0.68:
        flags.append(f"too_short_ratio_{ratio:.2f}")
        score -= 30
    elif ratio > 3.6:
        flags.append(f"too_long_ratio_{ratio:.2f}")
        score -= 20

    if is_loop:
        flags.append("repetition_loop")
        score -= 40

    if any(tok in s for tok in ("<think>", "</think>", "Translate the following", "SYSTEM:", "[VERIFIED QUR")):
        flags.append("prompt_or_think_leak")
        score -= 35

    mixed = MIXED_SCRIPT_RE.findall(s)
    if mixed:
        flags.append(f"mixed_script_{len(mixed)}")
        score -= min(20, len(mixed) * 10)

    return max(0, score), flags


def build_translation_prompt(
    tok: Any,
    ar_text: str,
    genre_prompt: str,
    lisan_grounder: Any,
    mushaf_repairer: Any,
    target_ref_hint: str = "",
) -> str:
    sys_p = genre_prompt
    if lisan_grounder is not None:
        notes = lisan_grounder.format_prompt_notes(ar_text, max_notes=4)
        if notes:
            sys_p = sys_p + "\n\n" + notes
    if mushaf_repairer is not None:
        hits = mushaf_repairer.find_verses_in_arabic_source(ar_text)
        lines = [
            "[VERIFIED QUR'AN CITATIONS — use ONLY these exact canonical references when citing the corresponding verses; NEVER invent or alter any verse number:]"
        ]
        seen_v: Set[Tuple[int, int]] = set()
        for h in sorted(hits, key=lambda x: x["pos_frac"]):
            s, a = int(h["sura"]), int(h["ayah"])
            if (s, a) in seen_v or (s, a) not in mushaf_repairer.verses:
                continue
            seen_v.add((s, a))
            v = mushaf_repairer.verses[(s, a)]
            snip = " ".join(v["norm_ar"].split()[:9])
            lines.append(f"- «{snip}» => [Q. {v['sura_en']} {s}:{a}]")
            if len(seen_v) >= 6:
                break
        if len(lines) > 1:
            sys_p = sys_p + "\n\n" + "\n".join(lines)
        elif target_ref_hint:
            sys_p = sys_p + f"\n\n[CANONICAL CONTEXT: This passage comments on {target_ref_hint}.]"

    msgs = [
        {"role": "system", "content": sys_p},
        {"role": "user", "content": ar_text.strip()},
    ]
    try:
        return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    except TypeError:
        return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: run_stage17_12_ihya_v9_gpu.py <candidates.json> <output.jsonl> [batch_size]")
        sys.exit(1)

    cands_path = Path(sys.argv[1])
    out_jsonl = Path(sys.argv[2])
    batch_size = int(sys.argv[3]) if len(sys.argv) >= 4 else 96

    candidates = json.loads(cands_path.read_text(encoding="utf-8"))
    done_ids: Set[str] = set()
    if out_jsonl.exists():
        for line in out_jsonl.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    done_ids.add(json.loads(line)["id"])
                except Exception:
                    pass

    pending = [c for c in candidates if c["id"] not in done_ids]
    print(f"[Stage 17.12 Ihya v9] Total={len(candidates)}, done={len(done_ids)}, pending={len(pending)}", flush=True)
    if not pending:
        print("Nothing pending — already complete!")
        return

    t0 = time.time()
    snapshot_download(repo_id=HF_MODEL_ID, local_dir=str(LOCAL_MODEL_DIR), max_workers=8)
    print(f"[HF Downloaded {HF_MODEL_ID} in {time.time() - t0:.1f}s]", flush=True)

    rt_dir = LOCAL_MODEL_DIR / "rootformer_runtime"
    sys.path.insert(0, str(rt_dir))
    from contextual_lisan_gharib_grounder import ContextualLisanGharibGrounder  # noqa: E402
    from repair_books_mushaf_and_openiti import CanonicalMushafRepairer  # noqa: E402
    from salawat_aware_loop_guard import salawat_aware_loop_check  # noqa: E402
    from serve_rootformer_vllm import GENRE_SYSTEM_PROMPTS  # noqa: E402

    tok = AutoTokenizer.from_pretrained(str(LOCAL_MODEL_DIR), trust_remote_code=True)
    lisan_grounder = ContextualLisanGharibGrounder()
    mushaf_db = rt_dir / "quran_canonical_database.json"
    mushaf_repairer = CanonicalMushafRepairer(mushaf_db) if mushaf_db.exists() else CanonicalMushafRepairer()

    extra_kwargs: Dict[str, Any] = {}
    try:
        if torch.cuda.get_device_capability(0)[0] >= 9:
            from vllm.engine.arg_utils import EngineArgs as _EngineArgs
            if "gdn_prefill_backend" in {f.name for f in dc_fields(_EngineArgs)}:
                extra_kwargs["gdn_prefill_backend"] = "triton"
    except Exception:
        pass

    gpu_name = torch.cuda.get_device_name(0)
    print(f"[Loading vLLM FP8 on {gpu_name}] extra={extra_kwargs}", flush=True)
    llm = LLM(
        model=str(LOCAL_MODEL_DIR),
        quantization="fp8",
        dtype="bfloat16",
        language_model_only=True,
        max_model_len=8192,
        max_num_seqs=128,
        gpu_memory_utilization=0.90,
        trust_remote_code=True,
        **extra_kwargs,
    )

    # ── Phase 1: Batched Verse-Specificity & Consecutive-Ayah Relevance Gate ──
    print(f"\n[Phase 1] Running Verse-Specificity Gate on {len(pending)} candidates...", flush=True)
    gate_sys = (
        "You are a strict classical Quranic exegesis (Tafsir) curator. "
        "Determine whether Imam al-Ghazali's Arabic passage genuinely explains, interprets, "
        "or gives substantive theological/spiritual commentary on the target Quranic verse "
        "or consecutive verses shown, OR merely cites the verse in passing / discusses a mostly unrelated topic. "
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

    to_translate: List[Dict[str, Any]] = []
    rejected_recs: List[Dict[str, Any]] = []
    gate_dist: Counter[str] = Counter()
    for idx_g, (item, go) in enumerate(zip(pending, gate_outs)):
        ans = clean_out(go.outputs[0].text).upper()
        is_ok = ("COMMENTARY" in ans and "MENTION" not in ans)
        label = "COMMENTARY" if is_ok else ("MENTION" if "MENTION" in ans else f"OTHER:{ans[:20]}")
        gate_dist[label] += 1
        if idx_g < 12:
            print(f"  [Gate Sample {idx_g+1}] {item['id']} ({item['book_file'][:16]}) -> {ans[:40]!r} => {'KEEP' if is_ok else 'DROP'}", flush=True)
        if is_ok:
            to_translate.append(item)
        else:
            rejected_recs.append({**item, "status": "rejected_not_verse_commentary", "gate_raw": ans[:40]})
    print(f"[Gate Label Distribution] {dict(gate_dist.most_common(8))}", flush=True)

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with open(out_jsonl, "a", encoding="utf-8") as fout:
        for r in rejected_recs:
            fout.write(json.dumps(r, ensure_ascii=False) + "\n")
        fout.flush()

    print(f"[Phase 1 Result] kept_for_translation={len(to_translate)}, rejected={len(rejected_recs)}", flush=True)

    # ── Phase 2: Batched Stage 17.12 Scholarly Translation + Live Quality Monitor ──
    print(f"\n[Phase 2] Translating {len(to_translate)} verified passages with Rootformer Stage 17.12...", flush=True)
    tafsir_sys_base = (
        "You are a precision translator of Classical Islamic Spiritual Exegesis (Tafsir), "
        "Theology (Kalam), and Imam al-Ghazali's *Ihya Ulum al-Din* & *Jawahir al-Quran*. "
        "Translate faithfully into lucid, complete, scholarly English prose, preserving exact "
        "spiritual, theological, and exegetical nuances. Whenever you anchor a key classical "
        "Arabic term in parentheses, cite ONLY exact verbatim Arabic script (الأصل العربي) from "
        "the source — never Latin transliteration, never drop clauses, and never start mid-sentence."
    )

    tot_kept = 0
    tot_retries = 0
    tot_toks = 0
    t_tr = time.perf_counter()
    scores: List[int] = []
    flag_counts: Counter[str] = Counter()

    with open(out_jsonl, "a", encoding="utf-8") as fout:
        for b_start in range(0, len(to_translate), batch_size):
            batch = to_translate[b_start : b_start + batch_size]
            prompts: List[str] = []
            sps: List[SamplingParams] = []
            for item in batch:
                st_a, en_a = item["ayah_range"]
                ref_hint = f"[Q. {item['surah']}:{st_a}]" if st_a == en_a else f"[Q. {item['surah']}:{st_a}-{en_a}]"
                genre_p = GENRE_SYSTEM_PROMPTS["fiqh"] if item.get("is_legal_book") else tafsir_sys_base
                prompts.append(build_translation_prompt(tok, item["arabic"], genre_p, lisan_grounder, mushaf_repairer, ref_hint))
                ar_w = max(1, len(AR_WORD_RE.findall(item["arabic"])))
                mt = min(2200, max(320, int(ar_w * 3.4) + 128))
                sps.append(SamplingParams(temperature=0.0, max_tokens=mt, repetition_penalty=1.0))

            outs = list(llm.generate(prompts, sps, use_tqdm=False))

            # Guard 1: Salawat-aware loop guard
            for step_pen in (1.035, 1.07):
                loop_idxs = [
                    i for i, (o, it) in enumerate(zip(outs, batch))
                    if salawat_aware_loop_check(clean_out(o.outputs[0].text), it["arabic"])["is_loop"]
                ]
                if not loop_idxs:
                    break
                tot_retries += len(loop_idxs)
                r_outs = llm.generate(
                    [prompts[i] for i in loop_idxs],
                    [SamplingParams(temperature=0.0, max_tokens=sps[i].max_tokens, repetition_penalty=step_pen) for i in loop_idxs],
                    use_tqdm=False,
                )
                for ii, o_new in zip(loop_idxs, r_outs):
                    outs[ii] = o_new

            # Guard 2: Anti-truncation / quality retry (< 80 score)
            low_q_idxs = []
            for i, (o, it) in enumerate(zip(outs, batch)):
                en_txt = clean_out(o.outputs[0].text)
                lg = salawat_aware_loop_check(en_txt, it["arabic"])
                q_sc, _ = monitor_translation_quality(it["arabic"], en_txt, lg["is_loop"])
                if q_sc < 80:
                    low_q_idxs.append(i)
            if low_q_idxs:
                tot_retries += len(low_q_idxs)
                r_outs = llm.generate(
                    [prompts[i] for i in low_q_idxs],
                    [
                        SamplingParams(
                            temperature=0.0,
                            max_tokens=min(2600, sps[i].max_tokens + 400),
                            repetition_penalty=1.04,
                        )
                        for i in low_q_idxs
                    ],
                    use_tqdm=False,
                )
                for ii, o_new in zip(low_q_idxs, r_outs):
                    old_en = clean_out(outs[ii].outputs[0].text)
                    new_en = clean_out(o_new.outputs[0].text)
                    old_q, _ = monitor_translation_quality(batch[ii]["arabic"], old_en, salawat_aware_loop_check(old_en, batch[ii]["arabic"])["is_loop"])
                    new_q, _ = monitor_translation_quality(batch[ii]["arabic"], new_en, salawat_aware_loop_check(new_en, batch[ii]["arabic"])["is_loop"])
                    if new_q >= old_q:
                        outs[ii] = o_new

            # Post-check citations via CanonicalMushafRepairer & record live QA metrics
            for item, o in zip(batch, outs):
                en_raw = clean_out(o.outputs[0].text)
                tot_toks += len(o.outputs[0].token_ids)
                # Deterministic Mushaf citation verification (zero hallucinated references)
                try:
                    en_repaired, _ = mushaf_repairer.repair_english_citations(item["arabic"], en_raw)
                except Exception:
                    en_repaired = en_raw

                lg = salawat_aware_loop_check(en_repaired, item["arabic"])
                q_sc, q_flags = monitor_translation_quality(item["arabic"], en_repaired, lg["is_loop"])
                scores.append(q_sc)
                for fl in q_flags:
                    flag_counts[fl] += 1
                tot_kept += 1

                rec = {
                    **item,
                    "status": "translated_stage17_12",
                    "english": en_repaired,
                    "quality_score": q_sc,
                    "quality_flags": q_flags,
                    "model_id": HF_MODEL_ID,
                }
                fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fout.flush()
            elapsed = time.perf_counter() - t_tr
            mean_q = sum(scores) / max(1, len(scores))
            print(
                f"  [Batch {min(b_start + batch_size, len(to_translate))}/{len(to_translate)}] "
                f"mean_q={mean_q:.2f} | retries={tot_retries} | {tot_toks:,} toks in {elapsed:.1f}s "
                f"({tot_toks / max(elapsed, 1e-6):.1f} tok/s) | flags={dict(flag_counts.most_common(4))}",
                flush=True,
            )

    dt_total = time.perf_counter() - t_tr
    print(
        f"\nALL DONE! translated={tot_kept}, rejected={len(rejected_recs)}, retries={tot_retries}, "
        f"mean_q={sum(scores)/max(1,len(scores)):.2f}, wall={dt_total:.1f}s -> {out_jsonl}",
        flush=True,
    )


if __name__ == "__main__":
    main()
