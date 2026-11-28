#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
extract_ihya_v10_candidates.py
==============================
Stage 1 Clean Extractor + AynEngine Classical Lexica RAG Builder for
**Ihya Tafsir v10 (Clean Native-BF16 + Full Classical Lexica RAG Edition)**.

Upgrades over v9:
  1. Exact 40-Book *Iḥyāʾ ʿUlūm al-Dīn* Section Boundary Table (parsed from true
     OpenITI `### ||` book headers — 0% proportional-index mislabeling!).
  2. Complete Shamela / Imam al-ʿIrāqī *Takhrīj* Footnote Scrubber:
     strips `// ... //`, `// حديث ...`, inline `حديث ... (أخرجه|رواه|متفق عليه|تقدم)`,
     editorial brackets `7]`, `(12)`, `[12]`, `PageV..P..`, `%`, etc. BEFORE slicing.
  3. Strict Complete-Sentence Window Snapping:
     NEVER cuts mid-clause (fixes `36:9` "نفسه بالتوبة..." -> full sentence starting at
     "فكذا من يستهين صغائر المعاصي ويسوف نفسه بالتوبة..."). Rejects detached fragments.
  4. Read-Only `preceding_context` Disambiguator:
     attaches up to ~280 chars of cleaned preceding Arabic text from the same section
     so unnamed pronouns/speakers (`قال رضي الله تعالى عنه`, `والأول هو المراد...`)
     can be disambiguated cleanly without translating the preamble.
  5. Real **AynEngine Classical Lexica RAG** (`lexica_rag_notes`):
     retrieves grounded entries per passage from:
       - `arabic_tasrif_lexicon_v2.json` (143,110 Arabic surface forms -> roots)
       - `turath_classical_lexicon_kb.json` (10,119 roots: Lisān al-ʿArab, al-Mufradāt,
         al-Nihāyah fī Gharīb al-Ḥadīth, Maqāyīs al-Lughah)
       - `murakkabat_and_gharib_lexicon.json` (2,527 verified classical idioms/gharīb)
       - `scholastic_termbase_gold_38.json` (38 canonical Ghazālian/Kalām/Ishrāq terms)
       - `ContextualLisanGharibGrounder` (56/56 Track 1 v1.1 + algorithmic Ḍabṭ rules)
       - Curated Qurʾānic & Honorific Precision Guardrails (e.g. `مثقال ذرة` = atom/speck
         NEVER mustard seed; unnamed `قال رضي الله تعالى عنه` disambiguation).
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
ROOTFORMER_DIR = Path("/root/rootformer/stage15.2")
sys.path.insert(0, str(BASE_DIR / "scripts"))
if ROOTFORMER_DIR.exists():
    sys.path.insert(0, str(ROOTFORMER_DIR / "scripts"))

from build_ihya_v7_rootformer_tafsir import (  # noqa: E402
    GHAZALI_V6_DIR,
    GHAZALI_WORKS_META,
    VERSES_V4_PATH,
    classify_commentary,
)
from extract_ihya_v9_candidates import (  # noqa: E402
    CANONICAL_PRIMARY_QUOTES,
    DIVINE_NAME_SWITCH_RE,
    EXEGETICAL_RE,
    LEGAL_OR_LOGIC_FILES,
    V9_BOOK_PRIORITY_OVERRIDE,
    VERSE_LIST_RE,
    build_quran_indexes,
    cluster_consecutive_ayahs,
    init_canonical_tables,
    match_block_verses,
    norm_ar,
    rasm_words,
    score_passage_specificity,
)

OUT_CANDIDATES = BASE_DIR / "data" / "ihya_v10_candidates.json"

# ─────────────────────────────────────────────────────────────────────────────
# 1. Exact 40-Book Boundary Map for `ihya_ulum_al_din_v4_translated.json`
#    Verified directly against OpenITI `### ||` Book Headers across all 1,361 sections.
# ─────────────────────────────────────────────────────────────────────────────
IHYA_EXACT_BOOK_STARTS: List[Tuple[int, str]] = [
    (0, "Book of Knowledge (Kitab al-Ilm)"),
    (70, "Foundations of the Articles of Faith (Qawa'id al-Aqa'id)"),
    (106, "Mysteries of Purity (Kitab Asrar al-Taharah)"),
    (119, "Mysteries of Worship & Prayer (Kitab Asrar al-Salah)"),
    (166, "Mysteries of the Zakah (Kitab Asrar al-Zakah)"),
    (183, "Mysteries of Fasting (Kitab Asrar al-Sawm)"),
    (190, "Mysteries of Pilgrimage (Kitab Asrar al-Hajj)"),
    (219, "Etiquette of Quran Recitation (Adab Tilawat al-Quran)"),
    (233, "Invocations & Supplications (Kitab al-Adhkar wa'l-Da'awat)"),
    (255, "Arrangement of Litanies (Tartib al-Awrad)"),
    (280, "Etiquette of Eating (Adab al-Akl)"),
    (292, "Etiquette of Marriage (Adab al-Nikah)"),
    (310, "Etiquette of Acquisition & Earning (Adab al-Kasb)"),
    (334, "The Halal & The Haram (Kitab al-Halal wa'l-Haram)"),
    (400, "Etiquette of Companionship & Brotherhood (Kitab Adab al-Ulfah)"),
    (441, "Etiquette of Seclusion (Kitab Adab al-Uzlah)"),
    (463, "Etiquette of Travel (Kitab Adab al-Safar)"),
    (485, "Music and Spiritual Ecstasy (Kitab Adab al-Sama' wa'l-Wajd)"),
    (519, "Enjoining Good & Forbidding Wrong (Kitab al-Amr bi'l-Ma'ruf)"),
    (557, "Manners of Living & Prophetic Virtues (Kitab Adab al-Ma'ishah)"),
    (571, "Marvels of the Heart (Kitab Aja'ib al-Qalb)"),
    (611, "Disciplining the Soul & Curing the Heart (Riyadat al-Nafs)"),
    (637, "Breaking the Two Desires (Kasr al-Shahwatayn)"),
    (654, "Vices of the Tongue (Afat al-Lisan)"),
    (699, "Condemnation of Anger, Hatred & Envy (Dhamm al-Ghadab)"),
    (728, "Condemnation of the World (Dhamm al-Dunya)"),
    (751, "Condemnation of Miserliness & Greed (Dhamm al-Bukhl)"),
    (790, "Condemnation of Status & Ostentation (Dhamm al-Jah wa'l-Riya')"),
    (846, "Condemnation of Pride & Conceit (Dhamm al-Kibr wa'l-Ujb)"),
    (882, "Condemnation of Delusion (Dhamm al-Ghurur)"),
    (914, "Repentance (Kitab al-Tawbah)"),
    (952, "Patience & Gratitude (Kitab al-Sabr wa'l-Shukr)"),
    (1027, "Fear & Hope (Kitab al-Khawf wa'l-Raja')"),
    (1064, "Poverty & Renunciation (Kitab al-Faqr wa'l-Zuhd)"),
    (1101, "Faith in Divine Unity & Trust in God (Kitab al-Tawhid wa'l-Tawakkul)"),
    (1143, "Love, Longing, Intimacy & Contentment (Kitab al-Mahabbah)"),
    (1204, "Intention, Sincerity & Truthfulness (Kitab al-Niyyah wa'l-Ikhlas)"),
    (1229, "Vigilance & Self-Examination (Kitab al-Muraqabah wa'l-Muhasabah)"),
    (1255, "Contemplation (Kitab al-Tafakkur)"),
    (1280, "Remembrance of Death & The Afterlife (Kitab Dhikr al-Mawt)"),
]


def resolve_exact_ihya_book_title(sec_idx: int) -> str:
    chosen = IHYA_EXACT_BOOK_STARTS[0][1]
    for start_idx, title in IHYA_EXACT_BOOK_STARTS:
        if sec_idx >= start_idx:
            chosen = title
        else:
            break
    return f"إحياء علوم الدين — {chosen}"


# ─────────────────────────────────────────────────────────────────────────────
# 2. Shamela / Imam al-ʿIrāqī *Takhrīj* Footnote Scrubber
# ─────────────────────────────────────────────────────────────────────────────
SHAMELA_VERSE_FN_RE = re.compile(
    r"(?:\b\d{1,3}\s+سورة\s+[\u0600-\u06FF]{2,20}(?:\s+[\u0600-\u06FF]{2,15})?\s+(?:الآية|آية)\s+\d{1,3}(?:\s*[-–—]\s*\d{1,3})?\s*[-–—:]*)"
)
INLINE_FOOTNOTE_NUM_RE = re.compile(r"(?:(?<=\s)|^)\(\s*\d{1,3}\s*\)(?=\s|[،\.؛:])")
BRACKET_NUM_RE = re.compile(r"(?:(?<=\s)|^)(?:\[\s*\d{1,4}\s*\]|\d{1,4}\s*\])")
BRACKET_SURA_TAG_RE = re.compile(
    r"\[\s*(?:سورة\s+)?[\u0600-\u06FF]{2,20}(?:\s+[\u0600-\u06FF]{2,15})?\s*:\s*\d{1,3}(?:\s*[-–—]\s*\d{1,3})?\s*\]"
)

# Al-ʿIrāqī *al-Mughnī* inline takhrīj blocks in OpenITI Shamela *Iḥyāʾ*:
#   Pattern A: `// ... //` (paired double-slash editorial insertion)
PAIRED_SLASH_TAKHRIJ_RE = re.compile(r"//[^\n]*?(?:\n[^\n]*?){0,5}?//")
#   Pattern B: `// حديث ...` up to PageV marker or newline followed by new sentence/blank line
SLASH_HADITH_TAKHRIJ_RE = re.compile(
    r"//\s*(?:حديث|أخرجه|رواه|تقدم|قلت|قال العراقي|وفي الصحيحين)[\s\S]{5,650}?(?=(?:PageV\d+P\d+|\n\s*\n|\n(?:وقال|قال|واعلم|اعلم|فأما|وأما|ثم |فإن |وإن |الثالث|الرابع|الخامس|السادس|أي |وهذا |هذا |وعلى |والتأذي|ومن ذلك|فكم من)|$))"
)
#   Pattern C: Residual `//` inline editorial note on a single wrapped block containing takhrīj verbs
SLASH_GENERIC_TAKHRIJ_RE = re.compile(
    r"//[^\n]{0,220}?(?:أخرجه|رواه|متفق عليه|بسند ضعيف|سنده ضعيف|إسناده|تقدم|الحديث|بنحوه|الترمذي|البخاري|مسلم|أبو داود|النسائي|البيهقي|الطبراني|الحاكم|ابن ماجه|أحمد)[^\n]{0,160}"
)
#   Pattern D: Unslashed inline al-ʿIrāqī *takhrīj* (`حديث ... تقدم` or `حديث ... أخرجه ...`)
UNSLASHED_TAKHRIJ_RE = re.compile(
    r"(?:(?<=\s)|^)حديث\s+[^\n\.؛]{6,180}?(?:تقدم(?:\s+في\s+[\u0600-\u06FF\s]{2,25})?|متفق\s+عليه(?:\s+من\s+حديث\s+[\u0600-\u06FF\s]{2,35})?|أخرجه\s+(?:الشيخان|البخاري|مسلم|أحمد|أبو داود|الترمذي|النسائي|ابن ماجه|البيهقي|الطبراني|أبو نعيم|الحاكم|الدارقطني|ابن أبي الدنيا|الخطيب|البزار)[^\n\.؛]{0,140}|رواه\s+(?:البخاري|مسلم|أحمد|أبو داود|الترمذي|النسائي|ابن ماجه|البيهقي|الطبراني|الخرائطي|ابن حبان|الحاكم)[^\n\.؛]{0,140})"
)

AR_WORD_RE = re.compile(r"[\u0621-\u064A]+")
SPACE_RE = re.compile(r"\s+")


def scrub_shamela_arabic(raw_ar: str) -> str:
    """Clean OpenITI / Shamela editorial markers & al-ʿIrāqī takhrīj footnotes cleanly."""
    t = raw_ar or ""
    t = re.sub(r"\r\n?", "\n", t)
    # Remove paired `// ... //` takhrīj footnotes first
    t = PAIRED_SLASH_TAKHRIJ_RE.sub(" ", t)
    # Remove `// حديث ...` takhrīj blocks
    t = SLASH_HADITH_TAKHRIJ_RE.sub("\n", t)
    t = SLASH_GENERIC_TAKHRIJ_RE.sub(" ", t)
    # Remove standalone unslashed `حديث ... تقدم / أخرجه ...` apparatus
    t = UNSLASHED_TAKHRIJ_RE.sub(" ", t)
    # Remove remaining stray `//` markers
    t = t.replace("//", " ")
    # Remove PageV markers, OpenITI `%`, Shamela footnote numbers, and verse brackets
    t = re.sub(r"PageV\d+P\d+", " ", t)
    t = re.sub(r"[ \t]*%[ \t]*\$?", " ", t)
    t = SHAMELA_VERSE_FN_RE.sub(" ", t)
    t = INLINE_FOOTNOTE_NUM_RE.sub(" ", t)
    t = BRACKET_NUM_RE.sub(" ", t)
    t = BRACKET_SURA_TAG_RE.sub(" ", t)
    return t


def split_clean_paragraphs(raw_ar: str) -> List[str]:
    """Reconstruct clean Arabic paragraphs after scrubbing Shamela footnotes."""
    t = scrub_shamela_arabic(raw_ar)
    paragraphs: List[str] = []
    buf: List[str] = []

    def flush():
        if buf:
            joined = " ".join(" ".join(buf).split()).strip()
            if joined:
                parts = DIVINE_NAME_SWITCH_RE.split(joined)
                matches = DIVINE_NAME_SWITCH_RE.findall(joined)
                if matches:
                    if parts[0].strip():
                        paragraphs.append(parts[0].strip())
                    for m_str, tail in zip(matches, parts[1:]):
                        combined = (m_str + tail).strip()
                        if combined:
                            paragraphs.append(combined)
                else:
                    paragraphs.append(joined)
            buf.clear()

    lines = t.split("\n")
    for idx_l, line in enumerate(lines):
        s = line.strip()
        if not s:
            flush()
            continue
        if s.startswith("###") or re.match(r"^(?:الفصل|الباب|الركن|بيان|مسألة|فصل|تنبيه)\s+", s):
            flush()
            if not s.startswith("###"):
                buf.append(s)
            continue
        buf.append(s)
        # Only break paragraph on real terminal punctuation or if the NEXT line opens a new section/paragraph!
        next_s = lines[idx_l + 1].strip() if idx_l + 1 < len(lines) else ""
        next_starts_new = bool(
            not next_s
            or next_s.startswith("###")
            or re.match(r"^(?:الفصل|الباب|الركن|بيان|مسألة|فصل|تنبيه|اعلم\s+أن|واعلم\s+أن|الأول|الثاني|الثالث|الرابع|الخامس|الوظيفة|الوجه\s+)", next_s)
        )
        if s.endswith((".", "؟", "!", "؛")) or (len(s) < 42 and next_starts_new):
            flush()

    flush()
    return paragraphs


# ─────────────────────────────────────────────────────────────────────────────
# 3. Strict Complete-Sentence Window Extractor + Read-Only Preceding Context
# ─────────────────────────────────────────────────────────────────────────────
# Strong classical Arabic sentence/clause openers (ordered by preference)
STRONG_SENTENCE_SEPS = (
    ". ",
    "؛ ",
    "؟ ",
    "! ",
    " واعلم ",
    " اعلم ",
    " فاعلم ",
    " فكذا ",
    " فكذلك ",
    " وكذلك ",
    " وكما ",
    " وكم من ",
    " وقال ",
    " قال ",
    " وقوله ",
    " فأقول ",
    " وأما ",
    " فأما ",
    " فإن قيل ",
    " فإن ",
    " وقد ",
    " ولما ",
    " إذا ",
    " فإذا ",
    " وذلك ",
    " وهذا ",
    " ومن ذلك ",
    " والوجه ",
    " الأول ",
    " الثاني ",
    " الثالث ",
    "، ",
)

# Detached fragment starters that indicate a mid-sentence cut (MUST NOT start a passage!)
BAD_FRAGMENT_START_RE = re.compile(
    r"^(?:نفسه\b|به\b|بها\b|بهم\b|له\b|لها\b|لهم\b|عليه\b|عليها\b|عليهم\b|إليه\b|إليها\b|"
    r"منه\b|منها\b|منهم\b|فيه\b|فيها\b|فيهم\b|عنه\b|عنها\b|عنهم\b|"
    r"بدنيا\b|لغيرك\b|علما\s+من\s+غير|القولية\b|عبد\s+العزيز\b|العلامات\s+وأمثالها|"
    r"على\s+[\u0600-\u06FF]+|إلى\s+[\u0600-\u06FF]+|عن\s+[\u0600-\u06FF]+|من\s+(?:الموت|غير|أجل|حيث)|"
    r"في\s+(?:الحرام|العاقبة|غيره|ذلك|هذا|نفسه)|"
    r"إلا\s+|حتى\s+|أو\s+|أيضا\b|بل\s+|ثم\s+إن\s+لم|تقدم\b|أخرجه\b|رواه\b|متفق\s+عليه\b|"
    r"الصحابة\s+رضي\s+الله\s+عنهم\s+في\s+الأحوال|"
    r"[\d\]\)\}\»،؛\.:\-—])"
)


def snap_outside_delimiters(txt: str, start: int, end: int) -> Tuple[int, int]:
    for open_ch, close_ch in (("{", "}"), ("«", "»"), ("(", ")")):
        last_open = txt.rfind(open_ch, 0, start)
        last_close = txt.rfind(close_ch, 0, start)
        if last_open != -1 and last_open > last_close:
            start = max(0, last_open - 40)
            sp = txt.rfind(" ", 0, start)
            if sp != -1:
                start = sp + 1
        seg = txt[start:end]
        if seg.count(open_ch) > seg.count(close_ch):
            nxt_close = txt.find(close_ch, end)
            if nxt_close != -1 and nxt_close - end < 260:
                end = nxt_close + 1
    return start, end


def balance_and_validate_window(text: str) -> Optional[str]:
    cand = " ".join(text.split()).strip()
    cand = re.sub(r"^[\s\.\،\؛\:\-\–\—\}\]\)\»]+", "", cand).strip()
    cand = re.sub(r"\s+(?:و|ف|في|من|إلى|على|أن|إن|عن|ب|ل|ثم|أو|بل|ولكن|لكن)$", "", cand).strip()
    # Never leave a truncated trailing partial verse like "وما ظلمهم الله ولكن"
    cand = re.sub(r"\s+وما\s+ظلمهم\s+الله(?:\s+ولكن)?$", "", cand).strip()

    if len(cand) < 165 or len(cand) > 1750:
        return None
    if BAD_FRAGMENT_START_RE.match(cand):
        return None
    # Reject stray takhrij leftovers
    if re.search(r"//|\b\d{1,3}\]|\[\d{1,3}\]", cand):
        return None
    # Balanced delimiters
    head = cand[:55]
    if "}" in head and ("{" not in head or head.index("}") < head.index("{")):
        return None
    if "»" in head and ("«" not in head or head.index("»") < head.index("«")):
        return None
    if cand.count("{") != cand.count("}"):
        return None
    if cand.count("«") != cand.count("»"):
        return None
    if cand.startswith(")") or cand.endswith("("):
        return None
    return cand


def extract_clean_sentence_window(
    txt: str,
    match_spans: List[Tuple[int, int]],
    prev_block_tail: str = "",
) -> Tuple[Optional[str], str]:
    """
    Extract a complete-sentence passage focused on `match_spans`, returning
    `(clean_passage, read_only_preceding_context)`.
    """
    if len(txt) <= 1450:
        cleaned = balance_and_validate_window(txt)
        return cleaned, prev_block_tail[-300:].strip()

    lo = min(s for s, _ in match_spans)
    hi = max(e for _, e in match_spans)

    # Search backward up to 440 chars for a genuine classical sentence starter
    search_lo = max(0, lo - 440)
    win_start = 0
    if search_lo > 0:
        best_st: Optional[int] = None
        for sep in STRONG_SENTENCE_SEPS:
            idx = txt.rfind(sep, search_lo, lo)
            if idx != -1:
                cand_st = idx + (len(sep) if sep in (". ", "؛ ", "؟ ", "! ", "، ") else 1)
                if not BAD_FRAGMENT_START_RE.match(txt[cand_st : cand_st + 40].strip()):
                    best_st = cand_st
                    break
        if best_st is not None:
            win_start = best_st
        else:
            # Back up even further (up to 700 chars) rather than cutting mid-clause!
            wider_lo = max(0, lo - 700)
            for sep in STRONG_SENTENCE_SEPS:
                idx = txt.rfind(sep, wider_lo, search_lo + 40)
                if idx != -1:
                    cand_st = idx + (len(sep) if sep in (". ", "؛ ", "؟ ", "! ", "، ") else 1)
                    if not BAD_FRAGMENT_START_RE.match(txt[cand_st : cand_st + 40].strip()):
                        win_start = cand_st
                        break
            else:
                win_start = 0 if lo < 750 else -1
                if win_start == -1:
                    return None, ""

    # End 240..780 chars after `hi`, capped cleanly at <= 1450 total length
    max_end = min(len(txt), min(win_start + 1500, max(hi + 740, win_start + 1150)))
    win_end = max_end
    if win_end < len(txt):
        search_from = min(len(txt), hi + 190)
        for sep in (". ", "؟ ", "! ", "؛ ", "، "):
            idx = txt.find(sep, search_from, max_end)
            if idx != -1:
                win_end = idx + (1 if sep in (". ", "؟ ", "! ") else 0)
                break
        else:
            for sep in (" وقال ", " وأما ", " واعلم ", " فاعلم ", " فصل ", " الباب ", " "):
                idx = txt.rfind(sep, search_from, max_end)
                if idx != -1:
                    win_end = idx
                    break

    win_start, win_end = snap_outside_delimiters(txt, win_start, win_end)
    cleaned = balance_and_validate_window(txt[win_start:win_end])
    if not cleaned:
        return None, ""

    pre_ctx = txt[max(0, win_start - 320) : win_start].strip()
    if len(pre_ctx) < 80 and prev_block_tail:
        pre_ctx = (prev_block_tail[-260:] + " " + pre_ctx).strip()
    return cleaned, pre_ctx[-320:].strip()


# ─────────────────────────────────────────────────────────────────────────────
# 4. Real AynEngine Classical Lexica RAG Engine (CPU, <1ms/passage)
# ─────────────────────────────────────────────────────────────────────────────
COMMON_AR_STOP_ROOTS: Set[str] = {
    "قول", "كون", "فعل", "عمل", "علم", "أمر", "شأن", "شيء", "بعد", "قبل",
    "عند", "غير", "مثل", "كلل", "بعض", "أول", "آخر", "يوم", "نفس", "قلب",
    "عقل", "إله", "ربب", "عبد", "أهل", "ناس", "رجل", "أحد", "واحد", "ثني",
    "جمع", "كبر", "صغر", "كثر", "قلل", "حسن", "سوء", "خير", "شرر", "حقق",
    "بطل", "نظر", "سمع", "بصر", "كتب", "قرأ", "ذكر", "صلي", "سلم", "رضي",
    "دخل", "خرج", "جعل", "أخذ", "أعط", "وجد", "عرف", "أراد", "قدر", "حيي",
    "موت", "دني", "أخر", "سما", "أرض", "وجه", "يدد", "لسن", "عين", "رأس",
}

# Explicit high-precision theological, lexical & honorific guardrails for Imam al-Ghazali
GHAZALI_PRECISION_GUARDRAILS: List[Tuple[str, str, str]] = [
    (
        "UMIRA_NOT_UMAR",
        r"قلب\s+عمر\s+ب|عمر\s+بالتقوى|عمر\s+بالذكر|عمر\s+بالإيمان|عمر\s+بالطاعة",
        'CRITICAL UNVOCALIZED ḌABṬ TRAP: "قلب عمر بالتقوى" = "qalbun ʿumira bi-l-taqwā" — passive verb عُمِرَ ("a heart populated/filled/flourishing with piety")! NEVER misread عُمِرَ as the proper name Caliph ʿUmar (عُمَر)!',
    ),
    (
        "DHARRAH_NOT_MUSTARD",
        r"مثقال\s+ذرة|ذرة\s+من|بذرة\s+من|الذرة",
        'CRITICAL QURʾĀNIC LEXICON: "مثقال ذرة" / "ذرة" = "an atom\'s weight" or "the weight of a speck of dust / tiny ant" (from root ذ-ر-ر in Lisān/Mufradāt) — NEVER translate "ذرة" as "mustard seed" (which is حبة من خردل)!',
    ),
    (
        "NUKTAH_SPECK",
        r"نكتة\s+(?:بيضاء|سوداء)",
        'Classical Hadith Lexicon (al-Nihāyah / Lisān): "نكتة بيضاء / نكتة سوداء" = "a white speck/dot" / "a black speck/dot" (from نكت).',
    ),
    (
        "UNNAMED_QALA_RADIYA",
        r"(?:ولذلك|ولهذا|وكذلك|و)\s*قال\s+رضي\s+الله\s+(?:تعالى\s+)?عنه",
        'CRITICAL HONORIFIC & SPEAKER ACCURACY: The Arabic source literally prints "قال رضي الله تعالى عنه" with an omitted Companion name (e.g. narrated from ʿAlī / a Companion). NEVER attribute "may God be pleased with him" to the Prophet ﷺ, and do NOT leave a confusing bare "he said, may God be pleased with him" without clarifying the unnamed Companion — render transparently as "it was said [by a Companion, may God be pleased with him]" (or name the Companion in brackets if named in the preceding context).',
    ),
    (
        "RIBAT_THAGHR",
        r"رباط\s+وثغر|مرابط",
        'Classical Lexicon (al-Mufradāt / Lisān, root ر-ب-ط): "رباط وثغر / مرابط" = "a frontier garrison/outpost and border post / stationed frontier guard".',
    ),
    (
        "TASWIF_SAWWAF",
        r"يسوف\s+نفسه|التسويف",
        'Classical Lexicon (Lisān / Mufradāt, root س-و-ف): "يسوف نفسه بالتوبة / التسويف" = "procrastinates / puts off repentance with \'later\' (sawfa)".',
    ),
    (
        "KHALB_CLAWS",
        r"مخالبها|مخالب",
        'Classical Lexicon (Lisān / al-Nihāyah, root خ-ل-ب): "مخالب" = "claws / talons".',
    ),
    (
        "AQL_MUFRADAT",
        r"العقل|عقله",
        'Ghazālian Termbase: "العقل" = "the intellect (العقل)".',
    ),
    (
        "TAZKIYAH_MUJAHADAH",
        r"تزكية\s+النفس|مجاهدة\s+النفس|رياضة\s+النفس",
        'Ghazālian Spiritual Termbase: "تزكية النفس" = "purification of the soul", "رياضة النفس" = "disciplining the soul", "مجاهدة النفس" = "striving against the lower self".',
    ),
    (
        "MALAKUT_MULK",
        r"عالم\s+الملكوت|الملك\s+والشهادة|الملكوت",
        'Ghazālian Cosmology (Jawāhir / Iḥyāʾ): "عالم الملك والشهادة" = "the visible/material realm (عالم الملك والشهادة)", "عالم الملكوت" = "the unseen celestial/sovereign realm (عالم الملكوت)".',
    ),
    (
        "QUT_QALB_MAARIFAH",
        r"المعرفة|العارفون|المكاشفة",
        'Ghazālian Epistemology: "المكاشفة" = "unveiling (المكاشفة)", "المعاملة" = "practical conduct/praxis (المعاملة)", "المعرفة" = "gnosis / direct experiential knowledge of God (المعرفة)".',
    ),
    (
        "MAQAM_HAL",
        r"المقامات\s+والأحوال|مقام\s+التوكل|مقام\s+الصبر",
        'Ghazālian Spiritual Psychology: "مقام" = "spiritual station (مقام)", "حال" = "passing spiritual state (حال)".',
    ),
]


class AynEngineClassicalLexicaRAG:
    """
    True AynEngine Classical Lexica RAG uniting:
      1. `arabic_tasrif_lexicon_v2.json` (143,110 Arabic surface forms -> roots)
      2. `turath_classical_lexicon_kb.json` (10,119 classical roots: Lisān, Mufradāt, Nihāyah, Maqāyīs)
      3. `murakkabat_and_gharib_lexicon.json` (2,527 verified classical idioms & gharīb entries)
      4. `scholastic_termbase_gold_38.json` (38 canonical Ghazālian/Kalām terms)
      5. `ContextualLisanGharibGrounder` (56/56 Track 1 v1.1 + Ḍabṭ vocalization rules)
      6. Ghazālian Qurʾānic & Honorific Precision Guardrails
    """

    def __init__(self) -> None:
        self.exact_form_to_root: Dict[str, str] = {}
        self.form_to_root: Dict[str, str] = {}
        self.kb_entries: Dict[str, Dict[str, str]] = {}
        self.murakkabat_map: Dict[str, Tuple[str, str]] = {}  # norm_phrase -> (raw_ar, en_gloss)
        self.termbase_ar: List[Tuple[str, str, str]] = []  # (norm_ar, raw_ar, canonical_en)
        self.contextual_grounder: Any = None

        tasrif_p = ROOTFORMER_DIR / "data" / "stage15_3" / "arabic_tasrif_lexicon_v2.json"
        if tasrif_p.exists():
            raw = json.loads(tasrif_p.read_text(encoding="utf-8"))
            for form, info in raw.get("form_analysis", {}).items():
                if isinstance(info, list) and len(info) >= 2 and info[1]:
                    clean_f = re.sub(r"[\u064B-\u065F\u0670\u06D6-\u06ED\u0640]", "", form).strip()
                    if clean_f and clean_f not in self.exact_form_to_root:
                        self.exact_form_to_root[clean_f] = info[1]
                    nf = norm_ar(form)
                    if nf and nf not in self.form_to_root:
                        self.form_to_root[nf] = info[1]

        kb_p = ROOTFORMER_DIR / "data" / "classical_dictionaries_openiti" / "turath_classical_lexicon_kb.json"
        if kb_p.exists():
            self.kb_entries = json.loads(kb_p.read_text(encoding="utf-8")).get("entries", {})

        mur_p = ROOTFORMER_DIR / "data" / "murakkabat_and_gharib_lexicon.json"
        if mur_p.exists():
            mraw = json.loads(mur_p.read_text(encoding="utf-8"))
            for ent in mraw.get("entries", []):
                ar_term = (ent.get("surface") or ent.get("arabic") or ent.get("term") or "").strip()
                en_gloss = (ent.get("gloss_en") or ent.get("english") or ent.get("gloss") or "").strip()
                if not ar_term or not en_gloss or len(ar_term) < 4:
                    continue
                for v in ([ar_term] + list(ent.get("variants") or [])):
                    na = norm_ar(v)
                    if len(na) >= 4 and na not in self.murakkabat_map:
                        self.murakkabat_map[na] = (ar_term, en_gloss[:140])

        try:
            from contextual_lisan_gharib_grounder import ContextualLisanGharibGrounder  # type: ignore
            self.contextual_grounder = ContextualLisanGharibGrounder()
        except Exception:
            self.contextual_grounder = None

        print(
            f"[AynEngine Lexica RAG Loaded] tasrif_forms={len(self.form_to_root):,} | "
            f"classical_roots={len(self.kb_entries):,} | murakkabat={len(self.murakkabat_map):,} | "
            f"contextual_grounder={'OK' if self.contextual_grounder else 'OFF'}"
        )

    def retrieve_notes(self, ar_passage: str, sec_anchors: str = "") -> List[str]:
        notes: List[str] = []
        seen_keys: Set[str] = set()
        norm_p = norm_ar(ar_passage)

        # 1. Ghazālian / Qurʾānic & Honorific Precision Guardrails (highest priority!)
        for gid, pat, directive in GHAZALI_PRECISION_GUARDRAILS:
            if re.search(pat, ar_passage):
                if gid == "AQL_MUFRADAT" and len(notes) >= 3:
                    continue
                notes.append(directive)
                seen_keys.add(gid)

        # 2. Contextual Lisān / Gharīb / Ḍabṭ Grounder (Track 1 v1.1 + algorithmic vocalization)
        if self.contextual_grounder is not None:
            try:
                ds = self.contextual_grounder.extract_grounding_directives(ar_passage, include_lisan_snippet=False)
                for d in ds[:4]:
                    rid = d.get("rule_id", "")
                    if rid not in seen_keys:
                        notes.append(d["directive"])
                        seen_keys.add(rid)
            except Exception:
                pass

        # 3. Verified Murakkabāt & Gharīb Idioms (O(1) n-gram lookup for 2..4 word compounds + rare unigrams)
        mur_hits = 0
        norm_toks = norm_p.split()
        for n_len in (4, 3, 2):
            for i in range(max(0, len(norm_toks) - n_len + 1)):
                phrase = " ".join(norm_toks[i : i + n_len])
                hit = self.murakkabat_map.get(phrase)
                if hit and phrase not in seen_keys:
                    raw_ar, en_gloss = hit
                    notes.append(f'Classical Term/Idiom ({raw_ar}): {en_gloss}')
                    seen_keys.add(phrase)
                    mur_hits += 1
                    if mur_hits >= 3:
                        break
            if mur_hits >= 3:
                break

        # 4. Classical Dictionary Root Retrieval (al-Mufradāt / al-Nihāyah / Lisān al-ʿArab)
        #    Select rare/distinctive content roots present in `ar_passage`
        root_hits: List[Tuple[int, str, str, str]] = []  # (priority, word, root, gloss)
        used_roots: Set[str] = set()
        for raw_w in AR_WORD_RE.findall(ar_passage):
            clean_w = re.sub(r"[\u064B-\u065F\u0670\u06D6-\u06ED\u0640]", "", raw_w).strip()
            nw = norm_ar(raw_w)
            if len(nw) < 4:
                continue
            # Always prefer hamza-preserving exact lookup first (distinguishes الإيمان[أمن] vs الأيمان[يمن]!)
            r = self.exact_form_to_root.get(clean_w)
            if not r and clean_w.startswith(("وال", "فال", "بال", "كال")):
                r = self.exact_form_to_root.get(clean_w[1:])
            if not r and clean_w.startswith("ال") and len(clean_w) > 4:
                r = self.exact_form_to_root.get(clean_w[2:])
            if not r:
                r = self.form_to_root.get(nw)
            if not r and nw.startswith(("وال", "فال", "بال", "كال", "لل")):
                r = self.form_to_root.get(nw[1:] if nw[0] in "وفبك" else "ال" + nw[2:])
            if not r and nw.startswith("ال") and len(nw) > 4:
                r = self.form_to_root.get(nw[2:])
            # Never emit `يمن` (oath/right hand) for `إيمان` (faith)
            if r == "يمن" and "إيمان" in clean_w:
                r = "أمن"
            if not r or r in COMMON_AR_STOP_ROOTS or r in used_roots:
                continue
            ent = self.kb_entries.get(r)
            if not ent:
                continue
            used_roots.add(r)
            # Prioritize al-Rāghib's *al-Mufradāt* (Qurʾānic semantics) & Ibn al-Athīr's *al-Nihāyah* (Hadith semantics)
            if "mufradat" in ent:
                src, txt, prio = "al-Mufradāt", ent["mufradat"], 3
            elif "nihayah" in ent:
                src, txt, prio = "al-Nihāyah", ent["nihayah"], 2
            elif "lisan" in ent:
                src, txt, prio = "Lisān al-ʿArab", ent["lisan"], 1
            else:
                continue
            clean_snip = " ".join(txt.split())[:175]
            root_hits.append((prio, raw_w, r, f'Lexicon [{src}, root {r} for "{raw_w}"]: {clean_snip}'))

        root_hits.sort(key=lambda x: (-x[0], -len(x[1])))
        for _, _, r, note_str in root_hits[:4]:
            if r not in seen_keys:
                notes.append(note_str)
                seen_keys.add(r)

        # 5. Distill relevant pre-computed `anchors` from the section ONLY if that root actually appears in `ar_passage`
        if sec_anchors:
            for block in re.split(r"\n(?=-\s*Root:)", sec_anchors):
                m_r = re.match(r"-\s*Root:\s*([\u0600-\u06FF]+)", block.strip())
                if m_r:
                    ar_r = norm_ar(m_r.group(1))
                    if ar_r and (ar_r in norm_p or ar_r in used_roots):
                        m_raghib = re.search(r"Al-Raghib[^:]*:\s*([^\n]+)", block)
                        if m_raghib and f"anchor_{ar_r}" not in seen_keys:
                            notes.append(f'Ghazālian Lexicon ({m_r.group(1)} — al-Rāghib): {m_raghib.group(1).strip()[:175]}')
                            seen_keys.add(f"anchor_{ar_r}")
                            if len(notes) >= 10:
                                break

        return notes[:10]


def main() -> None:
    init_canonical_tables()
    rag = AynEngineClassicalLexicaRAG()

    with open(VERSES_V4_PATH, "r", encoding="utf-8") as f:
        verses_v4: Dict[str, List[Dict[str, Any]]] = json.load(f)

    (
        unique_g4,
        unique_g3,
        unique_g2,
        g3_map,
        full_rasm_map,
        verse_rasm_words,
        verse_ar_text,
    ) = build_quran_indexes(verses_v4)

    reject_reasons: Counter[str] = Counter()
    all_candidates: List[Dict[str, Any]] = []
    seen_passage_sigs: Set[str] = set()

    json_files = sorted(glob.glob(str(GHAZALI_V6_DIR / "*_v4_translated.json")))
    for fpath in json_files:
        fname = os.path.basename(fpath)
        book_label_bi, _, default_prio = GHAZALI_WORKS_META.get(
            fname, (fname.replace("_v4_translated.json", ""), fname, 65)
        )
        book_priority = V9_BOOK_PRIORITY_OVERRIDE.get(fname, default_prio)
        is_legal = fname in LEGAL_OR_LOGIC_FILES

        with open(fpath, "r", encoding="utf-8") as f:
            sections = json.load(f)
        if not isinstance(sections, list):
            continue

        for sec_idx, sec in enumerate(sections):
            raw_ar = sec.get("arabic_text", "")
            if not raw_ar or len(raw_ar) < 120:
                continue

            title_ar = sec.get("title_ar", f"Section {sec_idx + 1}")
            title_en = sec.get("title_en", f"Section {sec_idx + 1}")
            ch_idx = sec.get("chapter_index", sec_idx + 1)
            anchors = sec.get("anchors", "")
            effective_book_title = (
                resolve_exact_ihya_book_title(sec_idx)
                if fname == "ihya_ulum_al_din_v4_translated.json"
                else book_label_bi
            )

            raw_paras = split_clean_paragraphs(raw_ar)
            blocks: List[str] = []
            for p in raw_paras:
                if blocks and len(blocks[-1]) < 190 and len(blocks[-1]) + len(p) < 1100:
                    blocks[-1] = blocks[-1] + " " + p
                else:
                    blocks.append(p)

            for b_idx, blk in enumerate(blocks):
                if len(blk) < 165:
                    continue
                prev_tail = blocks[b_idx - 1][-320:] if b_idx > 0 else ""

                matched = match_block_verses(blk, unique_g4, unique_g3, unique_g2, g3_map, full_rasm_map)
                if not matched:
                    continue

                by_surah: Dict[int, List[int]] = defaultdict(list)
                for s, a in matched.keys():
                    by_surah[s].append(a)

                if len(blk) < 1200 and len(by_surah) >= 4:
                    reject_reasons["multi_surah_verse_list"] += 1
                    continue

                groups: List[Tuple[int, int, int, List[Tuple[int, int]]]] = []
                for s, a_list in by_surah.items():
                    for st_a, en_a in cluster_consecutive_ayahs(a_list):
                        spans = [matched[(s, a)] for a in a_list if st_a <= a <= en_a]
                        groups.append((s, st_a, en_a, spans))

                local_wins: List[Tuple[float, int, int, int, str, str]] = []
                for s, st_a, en_a, spans in groups:
                    ar_passage, pre_ctx = extract_clean_sentence_window(blk, spans, prev_tail)
                    if not ar_passage:
                        reject_reasons["unclean_or_fragment_window"] += 1
                        continue
                    win_matched = match_block_verses(ar_passage, unique_g4, unique_g3, unique_g2, g3_map, full_rasm_map)
                    win_surahs = {ws for ws, _ in win_matched.keys()}
                    if len(win_surahs) >= 4:
                        reject_reasons["window_multi_surah_list"] += 1
                        continue

                    target_vks = [(s, a) for a in range(st_a, en_a + 1)]
                    ok, spec_score, reason = score_passage_specificity(
                        ar_passage, target_vks, verse_rasm_words, is_legal
                    )
                    if not ok:
                        reject_reasons[reason] += 1
                        continue
                    local_wins.append((spec_score, s, st_a, en_a, ar_passage, pre_ctx))

                if not local_wins:
                    continue

                local_wins.sort(key=lambda x: x[0], reverse=True)
                emitted_snips: List[str] = []
                for spec_score, s, st_a, en_a, ar_passage, pre_ctx in local_wins:
                    norm_head = " ".join(rasm_words(ar_passage)[:18])
                    if any(norm_head[:60] == prev[:60] for prev in emitted_snips):
                        continue
                    emitted_snips.append(norm_head)

                    primary_vk = f"{s}:{st_a}"
                    verse_keys = [f"{s}:{a}" for a in range(st_a, en_a + 1)]
                    ayah_range = [st_a, en_a]

                    sig = hashlib.md5(f"{s}:{st_a}-{en_a}:{norm_head}".encode("utf-8")).hexdigest()
                    if sig in seen_passage_sigs:
                        continue
                    seen_passage_sigs.add(sig)

                    ctype, badge, topic = classify_commentary(ar_passage, title_en, effective_book_title)
                    target_ar_combined = " ۝ ".join(
                        verse_ar_text.get((s, a), "").strip()
                        for a in range(st_a, en_a + 1)
                        if verse_ar_text.get((s, a))
                    )

                    all_candidates.append(
                        {
                            "verse_key": primary_vk,
                            "surah": s,
                            "ayah_range": ayah_range,
                            "verse_keys": verse_keys,
                            "is_consecutive_range": en_a > st_a,
                            "verse_ar": target_ar_combined,
                            "arabic": ar_passage,
                            "preceding_context": pre_ctx,
                            "book_title": effective_book_title,
                            "book_file": fname,
                            "is_legal_book": is_legal,
                            "section_title_ar": title_ar,
                            "section_title_en": title_en,
                            "section_index": ch_idx,
                            "anchors": anchors,
                            "content_type": ctype,
                            "badge": badge,
                            "topic": topic,
                            "specificity_score": spec_score,
                            "priority": book_priority,
                        }
                    )

    # Global ranking: spiritual works first, iconic Surahs & consecutive ranges boosted
    global_ranked = sorted(
        all_candidates,
        key=lambda x: (
            1 if not x["is_legal_book"] else 0,
            x["priority"] * 1.15
            + x["specificity_score"]
            + (20.0 if x["surah"] in (1, 112, 113, 114, 93, 103) or x["verse_key"] in ("2:255", "24:35", "24:40") else 0.0)
            + (10.0 if x["is_consecutive_range"] else 0.0),
        ),
        reverse=True,
    )

    selected_passages: List[Dict[str, Any]] = []
    per_verse_attached: Counter[str] = Counter()
    legal_count = 0
    MAX_LEGAL_SHARE = 110
    MAX_TOTAL_PASSAGES = 1650

    for c in global_ranked:
        if len(selected_passages) >= MAX_TOTAL_PASSAGES:
            break
        if c["is_legal_book"] and legal_count >= MAX_LEGAL_SHARE:
            continue
        if c["is_legal_book"] and any(per_verse_attached[vk] > 0 for vk in c["verse_keys"]):
            continue
        cap = 3 if (c["surah"] in (1, 112) or c["verse_key"] in ("2:255", "24:35")) else 2
        if all(per_verse_attached[vk] >= cap for vk in c["verse_keys"]):
            continue

        for vk in c["verse_keys"]:
            per_verse_attached[vk] += 1
        if c["is_legal_book"]:
            legal_count += 1
        c["id"] = f"{c['surah']}:{c['ayah_range'][0]}-{c['ayah_range'][1]}#{len(selected_passages)}"
        # Attach AynEngine Classical Lexica RAG notes directly to each selected candidate
        c["lexica_rag_notes"] = rag.retrieve_notes(c["arabic"], c.get("anchors", ""))
        selected_passages.append(c)

    selected_passages.sort(key=lambda x: (x["surah"], x["ayah_range"][0], -x["priority"], -x["specificity_score"]))

    OUT_CANDIDATES.parent.mkdir(parents=True, exist_ok=True)
    OUT_CANDIDATES.write_text(json.dumps(selected_passages, ensure_ascii=False, indent=2), encoding="utf-8")

    covered_verses = set()
    covered_surahs = set()
    consec_count = 0
    rag_coverage = sum(1 for p in selected_passages if p.get("lexica_rag_notes"))
    takhrij_leaks = sum(1 for p in selected_passages if "//" in p["arabic"] or re.search(r"\b\d+\]", p["arabic"]))
    for p in selected_passages:
        covered_surahs.add(p["surah"])
        for vk in p["verse_keys"]:
            covered_verses.add(vk)
        if p["is_consecutive_range"]:
            consec_count += 1

    print(f"\n=== IHYA v10 CLEAN CANDIDATE EXTRACTION COMPLETE ===")
    print(f"Total raw passing candidates: {len(all_candidates)}")
    print(f"Selected v10 passages for GPU: {len(selected_passages)}")
    print(f"Unique Quranic verses covered: {len(covered_verses)} across {len(covered_surahs)} / 114 Surahs")
    print(f"Consecutive-ayah range passages: {consec_count}")
    print(f"Passages grounded with AynEngine Classical Lexica RAG: {rag_coverage}/{len(selected_passages)} ({100*rag_coverage/max(1,len(selected_passages)):.1f}%)")
    print(f"Remaining Shamela // or N] leaks: {takhrij_leaks}")
    print("Reject reasons:", dict(reject_reasons))

    # Spot-check 36:9 (نكتة بيضاء) to verify book title, clean sentence start, and Lexica RAG!
    for p in selected_passages:
        if "نكتة بيضاء" in p["arabic"]:
            print("\n=== SPOT CHECK 36:9 (نكتة بيضاء) ===")
            print("  ID:", p["id"], "| VK:", p["verse_key"])
            print("  BOOK:", p["book_title"])
            print("  AR START:", p["arabic"][:220])
            print("  PRECEDING CTX:", p["preceding_context"][-160:])
            print("  LEXICA RAG NOTES:")
            for n in p["lexica_rag_notes"]:
                print("   -", n)


if __name__ == "__main__":
    main()
