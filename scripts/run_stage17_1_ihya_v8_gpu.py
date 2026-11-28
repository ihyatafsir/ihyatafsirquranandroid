#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_stage17_1_ihya_v8_gpu.py
============================
Runs Rootformer Stage 17.1 (`Al-Muḥaqqiq al-Mudaqqiq`) on RunPod A40 GPU for
the Ihya Tafsir v8 (Verse-Specific Commentary Edition):
  1. Verse-Specificity Gate: verifies the Arabic passage specifically explains /
     comments on Quran [S:A] (rejecting passing quotes or false matches).
  2. Stage 17.1 Scholarly Translation + GSCA Layer-0 + Tri-School Drafter +
     Mushaf 6,236-verse citation & (الأصل العربي) grounding.
  3. Live Translation Quality Monitor: checks completeness, length ratio,
     repetition loops, leaked tags, and grounding; retries once if flagged.
  4. Checkpoints every entry to JSONL for resumability and live auditing.
"""

from __future__ import annotations

import gc
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import torch
import torch.nn as nn

ROOT = Path("/workspace/rootstar") if Path("/workspace/rootstar").exists() else Path("/root/rootformer/stage15.2")
for p in (
    str(ROOT),
    str(ROOT / "standalone"),
    str(ROOT / "rootformeranalyzer_v5"),
    str(ROOT.parent / "stage15.1"),
    str(ROOT.parent / "stage15.1" / "rootformeranalyzer_v5"),
):
    if p not in sys.path:
        sys.path.insert(0, p)

from engine.v5_arabic_surface import V5ArabicSurface  # noqa: E402
from scripts.build_stage14_2_sibawayh_sadd_masadd_8gb import (  # noqa: E402
    SibawayhSlicedEmbedding,
    SibawayhSlicedLMHead,
)
from scripts.build_stage15_4_factored_arabic_input_injector import AR_WORD_RE  # noqa: E402
from scripts.build_stage17_1_gsca_muhaqqiq_grounding import (  # noqa: E402
    Stage17_1GSCALayer0Injector,
    Stage17_1MushafGrounder,
    build_stage17_1_scholarly_prompts,
    select_domain_gsca_z12,
    verify_and_ground_asl_arabi_spans,
)
from scripts.eval_stage15_2_nazm_bridge_and_speculative import BUNDLE_14_5_PATH  # noqa: E402
from scripts.run_stage15_4_gpu_eval_and_razi_book import CKPT_15_3_27B, LEX_15_3_PATH  # noqa: E402
from scripts.train_and_eval_stage17_0_tri_school_fast_realizer_gpu import (  # noqa: E402
    Stage17TriSchoolTarafuDrafter,
    attach_ibn_mada_inplace_fp16_qlora,
    build_dynamic_kufan_naht_draft,
    install_stage17_tri_school_engine,
)
from scripts.train_stage13_0_qwen3_8_27b_bridge import (  # noqa: E402
    D_MODEL_27B,
    LAYER_27B_EPISTEMIC,
    LAYER_27B_LEXICAL,
    LAYER_27B_SYNTACTIC,
    QWEN27B_CANDIDATES,
    find_27b_layers,
    load_qwen27b_and_tokenizer,
)
from scripts.train_stage14_5_neural_bpe_free_to_bpe_drafter import OUT_CKPT_14_5  # noqa: E402
from stage13_1.train_stage13_1_gsca_rootformer_27b import RootformerAnalyzerSuite  # noqa: E402
from tokenizers import Tokenizer as FastTokenizer  # noqa: E402


def monitor_translation_quality(ar_src: str, en_out: str, ungrounded_count: int) -> Tuple[int, List[str]]:
    """Automated quality monitor returning (score_0_100, flags)."""
    flags: List[str] = []
    score = 100
    s = (en_out or "").strip()
    if not s:
        return 0, ["empty_output"]

    if s[-1] not in ".!?)”\"'}»]:":
        flags.append("clipped_ending")
        score -= 25

    ar_w = max(1, len(AR_WORD_RE.findall(ar_src)))
    en_w = len(re.findall(r"[A-Za-z]+", s))
    ratio = en_w / ar_w
    if ratio < 0.55:
        flags.append(f"too_short_ratio_{ratio:.2f}")
        score -= 30
    elif ratio > 3.8:
        flags.append(f"too_long_ratio_{ratio:.2f}")
        score -= 20

    words = s.lower().split()
    if len(words) >= 20:
        grams = [" ".join(words[i : i + 5]) for i in range(len(words) - 4)]
        _, top_cnt = Counter(grams).most_common(1)[0]
        if top_cnt >= 3:
            flags.append(f"repetition_loop_x{top_cnt}")
            score -= 35

    if any(tok in s for tok in ("<think>", "</think>", "Translate the following", "SYSTEM:")):
        flags.append("prompt_or_think_leak")
        score -= 30

    if "(أجل)" in s:
        flags.append("ajal_collision")
        score -= 15

    if ungrounded_count > 0:
        flags.append(f"ungrounded_asl_{ungrounded_count}")
        score -= min(20, ungrounded_count * 5)

    return max(0, score), flags


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: run_stage17_1_ihya_v8_gpu.py <candidates.json> <output.jsonl> [limit]")
        sys.exit(1)

    cands_path = Path(sys.argv[1])
    out_jsonl = Path(sys.argv[2])
    limit = int(sys.argv[3]) if len(sys.argv) >= 4 else 0

    candidates = json.loads(cands_path.read_text(encoding="utf-8"))
    if limit > 0:
        candidates = candidates[:limit]

    done_ids: Set[str] = set()
    if out_jsonl.exists():
        for line in out_jsonl.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    done_ids.add(json.loads(line)["id"])
                except Exception:
                    pass
    print(f"[Stage 17.1 Ihya v8] Total candidates={len(candidates)}, already done={len(done_ids)}", flush=True)

    dev = torch.device("cuda:0")
    analyzer = RootformerAnalyzerSuite()
    mushaf = Stage17_1MushafGrounder(ROOT / "data" / "quran_canonical_database.json")

    gold10_path = ROOT / "data" / "stage15_2" / "gold10_z8_z12_cache.pt"
    gold10_cache = torch.load(gold10_path, map_location="cpu", weights_only=False)
    domain_z12_bank: Dict[str, torch.Tensor] = {}
    for row in gold10_cache.get("gold_10", []):
        ek = row["exp_key"]
        if ek not in domain_z12_bank:
            domain_z12_bank[ek] = row["z_12"].to(dev, dtype=torch.float32)

    ckpt_15_5 = ROOT / "checkpoints" / "stage15_3" / "stage15_5_gsca_istilah_layer0_27b.pt"
    ckpt_16_0 = ROOT / "checkpoints" / "stage16_0" / "stage16_0_muhaqqiq_16k_qlora_and_layer0_27b.pt"
    ckpt_17_0 = ROOT / "checkpoints" / "stage17_0" / "stage17_0_tri_school_tarafu_drafter_27b.pt"

    s14_5 = torch.load(OUT_CKPT_14_5, map_location="cpu", weights_only=False)
    bundle = torch.load(BUNDLE_14_5_PATH, map_location="cpu", weights_only=False)
    ck16 = torch.load(ckpt_16_0, map_location="cpu", weights_only=False)
    ck17 = torch.load(ckpt_17_0, map_location="cpu", weights_only=False)
    vocab_keep_mask = s14_5["vocab_keep_mask_14_4"].clone()

    qwen_dir = next((p for p in QWEN27B_CANDIDATES if p.exists()), None)
    if qwen_dir is None:
        sys.exit(f"Qwen3.8-27B 4bit not found in {QWEN27B_CANDIDATES}")
    tok, model = load_qwen27b_and_tokenizer(qwen_dir, dev)
    layers = find_27b_layers(model)

    orig_emb = model.model.language_model.embed_tokens.cpu()
    model.model.language_model.embed_tokens = nn.Identity()
    torch.cuda.empty_cache()
    sliced_emb = SibawayhSlicedEmbedding(orig_emb, vocab_keep_mask, dev)
    model.model.language_model.embed_tokens = sliced_emb
    del orig_emb

    orig_lmh = model.lm_head.cpu()
    model.lm_head = nn.Identity()
    torch.cuda.empty_cache()
    sliced_lmh = SibawayhSlicedLMHead(orig_lmh, vocab_keep_mask, dev)
    model.lm_head = sliced_lmh
    del orig_lmh
    gc.collect()
    torch.cuda.empty_cache()

    lora_scale_ref = [1.0]
    n_lora = attach_ibn_mada_inplace_fp16_qlora(layers, ck16["lora_state"], lora_scale_ref, dev)
    print(f"[Loaded Stage 16.0 QLoRA] {n_lora} rank-48 projections attached.", flush=True)

    surface_engine = V5ArabicSurface()
    lex_15_3 = json.loads(LEX_15_3_PATH.read_text(encoding="utf-8"))
    injector = Stage17_1GSCALayer0Injector(
        base_embed=sliced_emb,
        ckpt_path=CKPT_15_3_27B,
        surface_engine=surface_engine,
        lex_form_analysis=lex_15_3["form_analysis"],
        alpha_single_bpe=0.10,
        alpha_multi_bpe=0.22,
        alpha_unseen_qiyas=0.26,
        device=dev,
    )
    injector.channel_gate = nn.Parameter(ck16["channel_gate"].to(dev, dtype=torch.float32), requires_grad=False)
    if ckpt_15_5.exists():
        ck15_5 = torch.load(ckpt_15_5, map_location="cpu", weights_only=False)
        injector.gsca_to_layer0.load_state_dict(ck15_5["gsca_to_layer0"])
    else:
        injector.gsca_to_layer0.load_state_dict(ck16["gsca_to_layer0"])
    injector.gsca_to_layer0.requires_grad_(False)
    model.model.language_model.embed_tokens = injector

    moe_layer_banks = bundle["moe_layer_banks"]
    for l_idx in range(20, len(layers)):
        m_vec = moe_layer_banks[l_idx]["exp2_usul"].to(device=dev, dtype=torch.float16).view(1, 1, -1)
        mlp = layers[l_idx].mlp

        def _make_usul_mlp_fwd(m_module, m_mask):
            def _fwd(x: torch.Tensor) -> torch.Tensor:
                return m_module.down_proj((m_module.act_fn(m_module.gate_proj(x)) * m_module.up_proj(x)) * m_mask)
            return _fwd

        mlp.forward = _make_usul_mlp_fwd(mlp, m_vec)

    nafy_wahm_projectors = bundle["nafy_wahm_projectors"]
    for l_idx in (LAYER_27B_SYNTACTIC, LAYER_27B_EPISTEMIC, LAYER_27B_LEXICAL):
        if l_idx in nafy_wahm_projectors:
            u_f32 = nafy_wahm_projectors[l_idx].to(device=dev, dtype=torch.float32)
            u_fp16 = u_f32.to(torch.float16)
            ut_fp16 = (0.22 * u_f32.transpose(0, 1)).to(torch.float16)

            def _make_wahm(u_m, ut_m):
                def _hk(mod, inp, out):
                    h = out[0] if isinstance(out, tuple) else out
                    if not torch.is_tensor(h) or h.dim() != 3:
                        return out
                    h_c = h - torch.matmul(torch.matmul(h.to(torch.float16), u_m), ut_m).to(h.dtype)
                    return (h_c,) + tuple(out[1:]) if isinstance(out, tuple) else h_c
                return _hk

            layers[l_idx].register_forward_hook(_make_wahm(u_fp16, ut_fp16))

    chosen_full_t = ck17["fast_to_full_ids"].to(dev, dtype=torch.long)
    full_to_sliced = torch.full((sliced_lmh.n_total,), -1, dtype=torch.long, device=dev)
    full_to_sliced[sliced_lmh.keep_ids] = torch.arange(sliced_lmh.keep_ids.numel(), dtype=torch.long, device=dev)
    sliced_rows = full_to_sliced[chosen_full_t]
    fast_vocab = {
        "fast_to_full_ids": chosen_full_t,
        "fast_lm_weight": sliced_lmh.weight.data[sliced_rows].detach().clone().to(dev, dtype=torch.float16),
        "fast_emb_weight": sliced_emb(chosen_full_t).detach().clone().to(dev, dtype=torch.float16),
    }

    tri_drafter = Stage17TriSchoolTarafuDrafter(
        d_model=D_MODEL_27B,
        d_draft=int(ck17.get("d_draft", 1536)),
        n_heads=int(ck17.get("n_heads", 12)),
        k_horizon=int(ck17.get("k_horizon", 6)),
    ).to(device=dev, dtype=torch.float16)
    tri_drafter.load_state_dict(ck17["drafter_state_dict"], strict=True)
    tri_drafter.eval()

    tri_state = install_stage17_tri_school_engine(
        model=model,
        tok=tok,
        tri_drafter=tri_drafter,
        sliced_emb=sliced_emb,
        sliced_lmh=sliced_lmh,
        fast_vocab=fast_vocab,
    )
    tri_state["shatibi_conf_threshold"] = 0.22
    tri_state["max_neural_draft"] = 6

    del s14_5, bundle, ck16, ck17, vocab_keep_mask, lex_15_3
    gc.collect()
    torch.cuda.empty_cache()

    raw_tok = FastTokenizer.from_file(str(qwen_dir / "tokenizer.json"))
    kufan_path = ROOT / "data" / "stage17_0" / "stage17_0_kufan_naht_collocations.json"
    kufan_data = json.loads(kufan_path.read_text(encoding="utf-8")) if kufan_path.exists() else {}

    # Warmup
    w_inp = tok("Translate: الحمد لله رب العالمين", return_tensors="pt").to(dev)
    _ = model.generate(**w_inp, max_new_tokens=16, do_sample=False, prompt_lookup_num_tokens=4)
    del w_inp
    torch.cuda.empty_cache()
    print(f"[Stage 17.1 Ready] VRAM={torch.cuda.memory_allocated(dev)/(1024**3):.2f} GB", flush=True)

    @torch.inference_mode()
    def check_verse_specificity(vk: str, verse_ar: str, ar_passage: str) -> bool:
        sys_msg = (
            "You are a classical Quranic exegesis (Tafsir) curator. "
            "Determine whether Imam al-Ghazali's Arabic passage specifically explains, interprets, "
            "or comments on the meaning, wisdom, or theology of the given Quranic verse, "
            "OR merely cites it in passing / mentions an unrelated hadith or verse list. "
            "Reply with a SINGLE word: COMMENTARY or MENTION."
        )
        usr_msg = f"Target Verse [Q. {vk}]: {verse_ar}\n\nArabic Passage:\n{ar_passage[:1200]}"
        p_str = tok.apply_chat_template(
            [{"role": "system", "content": sys_msg}, {"role": "user", "content": usr_msg}],
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )
        inp = tok(p_str, return_tensors="pt", add_special_tokens=False).to(dev)
        p_len = int(inp["input_ids"].size(1))
        tri_state["enabled"] = False
        injector.clear_plan()
        out_ids = model.generate(
            **inp,
            max_new_tokens=16,
            do_sample=False,
            pad_token_id=tok.pad_token_id,
            eos_token_id=tok.eos_token_id,
        )
        ans = tok.decode(out_ids[0, p_len:], skip_special_tokens=True).strip().upper()
        del inp, out_ids
        return "COMMENTARY" in ans and "MENTION" not in ans

    @torch.inference_mode()
    def translate_stage17_1(
        ar_chunk: str, max_tokens_mult: float = 4.4, rep_penalty: float = 1.0
    ) -> Tuple[str, List[Dict[str, Any]], float]:
        _, z12_active = select_domain_gsca_z12(ar_chunk, domain_z12_bank)
        sys_p, user_msg, verified_verses, _ = build_stage17_1_scholarly_prompts(ar_chunk, analyzer, mushaf)
        msgs = [{"role": "system", "content": sys_p}, {"role": "user", "content": user_msg}]
        sys_only = tok.apply_chat_template([msgs[0]], tokenize=False, add_generation_prompt=False, enable_thinking=False)
        user_start = len(tok(sys_only, add_special_tokens=False)["input_ids"])
        p_str = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        inp = tok(p_str, return_tensors="pt", add_special_tokens=False).to(dev)
        p_len = int(inp["input_ids"].size(1))

        injector.clear_plan()
        injector.set_active_gsca_z12(z12_active)
        injector.align_prompt_tokens(inp["input_ids"][0].tolist(), raw_tok, min_tok_idx=user_start)

        naht_str = build_dynamic_kufan_naht_draft(ar_chunk, kufan_data)
        tri_state["dynamic_naht_ids"] = (
            torch.tensor([tok.encode(naht_str, add_special_tokens=False)], dtype=torch.long) if naht_str else None
        )
        tri_state["_dyn_dev"] = None
        tri_state["ar_kv_live"] = None
        tri_state["capture_ar_prefill"] = True
        tri_state["prev_input_len"] = 0
        tri_state["last_lmh_hidden"] = None
        tri_state["last_valid_h"] = None
        tri_state["pending_step_inputs_ref"].clear()
        tri_state["enabled"] = True

        n_ar_w = max(1, len(AR_WORD_RE.findall(ar_chunk)))
        max_new = min(2200, max(500, int(n_ar_w * max_tokens_mult)))

        t0 = time.perf_counter()
        out_ids = model.generate(
            **inp,
            max_new_tokens=max_new,
            do_sample=False,
            repetition_penalty=rep_penalty,
            pad_token_id=tok.pad_token_id,
            eos_token_id=tok.eos_token_id,
            prompt_lookup_num_tokens=8,
            max_matching_ngram_size=4,
        )
        dt = time.perf_counter() - t0

        tri_state["pending_step_inputs_ref"].clear()
        tri_state["dynamic_naht_ids"] = None
        tri_state["_dyn_dev"] = None
        tri_state["ar_kv_live"] = None
        injector.clear_plan()
        injector.set_active_gsca_z12(None)

        raw_en = re.sub(
            r"^<think>\s*</think>\s*",
            "",
            tok.decode(out_ids[0, p_len:], skip_special_tokens=True).strip(),
        ).strip()
        del inp, out_ids
        return raw_en, verified_verses, dt

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    kept = 0
    rejected = 0
    retried = 0

    with open(out_jsonl, "a", encoding="utf-8") as fout:
        for idx, item in enumerate(candidates, 1):
            if item["id"] in done_ids:
                continue

            is_commentary = check_verse_specificity(item["verse_key"], item["verse_ar"], item["arabic"])
            if not is_commentary:
                rejected += 1
                rec = {**item, "status": "rejected_not_verse_commentary"}
                fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fout.flush()
                if idx % 20 == 0:
                    print(f"[{idx}/{len(candidates)}] kept={kept} rejected={rejected} retried={retried}", flush=True)
                continue

            raw_en, verified_verses, dt = translate_stage17_1(item["arabic"], max_tokens_mult=4.4)
            grounded_en, g_stats = verify_and_ground_asl_arabi_spans(
                raw_en, item["arabic"], verified_verses
            )
            ungrounded_n = int(g_stats.get("ungrounded_stripped", 0))
            q_score, q_flags = monitor_translation_quality(item["arabic"], grounded_en, ungrounded_n)

            if q_score < 80:
                retried += 1
                raw_en2, verified_verses2, dt2 = translate_stage17_1(
                    item["arabic"], max_tokens_mult=5.4, rep_penalty=1.12
                )
                grounded_en2, g_stats2 = verify_and_ground_asl_arabi_spans(
                    raw_en2, item["arabic"], verified_verses2
                )
                q_score2, q_flags2 = monitor_translation_quality(
                    item["arabic"], grounded_en2, int(g_stats2.get("ungrounded_stripped", 0))
                )
                if q_score2 >= q_score:
                    grounded_en, q_score, q_flags, dt = grounded_en2, q_score2, q_flags2, dt + dt2

            kept += 1
            rec = {
                **item,
                "status": "translated_stage17_1",
                "english": grounded_en,
                "quality_score": q_score,
                "quality_flags": q_flags,
                "wall_sec": round(dt, 2),
            }
            fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fout.flush()

            if idx % 5 == 0 or q_score < 85:
                print(
                    f"[{idx}/{len(candidates)}] {item['id']} | q={q_score} flags={q_flags} | {dt:.1f}s | kept={kept} rej={rejected}",
                    flush=True,
                )

            if idx % 25 == 0:
                gc.collect()
                torch.cuda.empty_cache()

    print(f"DONE! kept={kept}, rejected={rejected}, retried={retried} -> {out_jsonl}", flush=True)


if __name__ == "__main__":
    main()
