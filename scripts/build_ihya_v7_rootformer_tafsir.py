#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_ihya_v7_rootformer_tafsir.py
==================================
AynEngine v7.0 + Rootformer Stage 15.5 Multi-Work Ghazali Quranic Tafsir Builder.

Integrates 26 translated works of Imam Abu Hamid al-Ghazali from `data/ghazali_v6/`
including:
  - Ihya Ulum al-Din (Revival of the Religious Sciences, 40 Books)
  - Jawahir al-Quran wa Duraruh (The Jewels of the Quran and Its Pearls)
  - Mishkat al-Anwar (The Niche of Lights)
  - Al-Maqsad al-Asna fi Sharh Asma' Allah al-Husna (The Ninety-Nine Beautiful Names)
  - Minhaj al-Abidin (The Path of the Worshippers)
  - Bidayat al-Hidayah (The Beginning of Guidance)
  - Mizan al-Amal (The Scale of Action)
  - Kimiya-yi Sa'adat (The Alchemy of Happiness)
  - Al-Qawa'id al-Aqa'id & Al-Iqtisad fi al-I'tiqad
  - Ma'arij al-Quds, Al-Mustasfa, Al-Wasit, Shifa' al-Ghalil, Fada'ih al-Batiniyyah, etc.

Key v7 Upgrades over v4:
  1. Multi-Book Quranic Citation Discovery across all 26 Ghazali works (expanding coverage
     to 2,190+ unique Quranic verses with up to 4 curated entries per verse).
  2. Multi-Signal Semantic English-Arabic Paragraph Alignment:
     Fixes the character-ratio misalignment bug by scoring candidate English paragraphs using:
       (a) Embedded Arabic verse braces `{«...»}` inside the English translation,
       (b) Markdown sub-heading (`###`) block boundaries,
       (c) Quranic English translation lexical overlap with the cited verse,
       (d) Explicit citation markers (`He Most High said`, `His statement`, quotation marks),
       (e) Relative structural position.
  3. Rootformer Stage 15.5 (`Bāb al-Iṣṭilāḥ wa-l-ʿAlam wa-l-Aṣl al-ʿArabī`) Enrichment:
     Applies `restore_and_enrich_asl_arabi_output` and `build_corpus_asl_arabi_index` so
     every English commentary passage converts Latinized parenthetical transliterations
     `(jism)`, `(qiyas)`, `(taqiyyah)`, `(jawhar)`, `(arad)`, `(taklif)`, `(ijma')` into
     authentic Original Arabic Script `(الأصل العربي)` anchors `((جسم), (قياس), (تقية),
     (الجوهر), (العرض), (تكليف), (إجماع))` and protects doctrinal sect names (*Firaq / A'lam*).
"""

import glob
import hashlib
import json
import os
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = BASE_DIR / "assets"
CHUNKS_DIR = ASSETS_DIR / "surahs_chunks"
ANDROID_CHUNKS_DIR = BASE_DIR / "android" / "app" / "src" / "main" / "assets" / "surahs"
GHAZALI_V6_DIR = BASE_DIR / "data" / "ghazali_v6"
VERSES_V4_PATH = ASSETS_DIR / "verses_v4.json"
WORDS_DB_PATH = ASSETS_DIR / "databases" / "words.db"

OUTPUT_V7_MASTER = ASSETS_DIR / "ihya_tafsir_v7_master.json"
OUTPUT_V4_MASTER = ASSETS_DIR / "ihya_tafsir_v4_master.json"
OUTPUT_V2_COMPAT = ASSETS_DIR / "ihya_tafsir_v2.json"

# Import Rootformer Stage 15.5 Original Arabic Script (`الأصل العربي`) & Istilah/Alam Engine
ROOTFORMER_STAGE15_2 = Path("/root/rootformer/stage15.2")
if ROOTFORMER_STAGE15_2.exists():
    for p in (
        str(ROOTFORMER_STAGE15_2),
        str(ROOTFORMER_STAGE15_2 / "standalone"),
        str(ROOTFORMER_STAGE15_2 / "rootformeranalyzer_v5"),
        str(ROOTFORMER_STAGE15_2.parent / "stage15.1"),
        str(ROOTFORMER_STAGE15_2.parent / "stage15.1" / "rootformeranalyzer_v5"),
    ):
        if p not in sys.path:
            sys.path.insert(0, p)

from scripts.build_stage15_5_gsca_istilah_and_asl_arabi import (  # noqa: E402
    build_corpus_asl_arabi_index,
    restore_and_enrich_asl_arabi_output,
)

# Canonical Metadata for all 26 Ghazali Works in `data/ghazali_v6/`
GHAZALI_WORKS_META: Dict[str, Tuple[str, str, int]] = {
    "jawahir_al_quran_v4_translated.json": (
        "جواهر القرآن ودرره (Jawahir al-Quran)",
        "Jawahir al-Quran (The Jewels of the Quran)",
        100,
    ),
    "ihya_ulum_al_din_v4_translated.json": (
        "إحياء علوم الدين (Ihya Ulum al-Din)",
        "Ihya Ulum al-Din (Revival of the Religious Sciences)",
        98,
    ),
    "mishkat_al_anwar_v4_translated.json": (
        "مشكاة الأنوار (Mishkat al-Anwar)",
        "Mishkat al-Anwar (The Niche of Lights)",
        95,
    ),
    "al_maqsad_al_asna_v4_translated.json": (
        "المقصد الأسنى في شرح أسماء الله الحسنى (Al-Maqsad al-Asna)",
        "Al-Maqsad al-Asna (The Ninety-Nine Beautiful Names of God)",
        94,
    ),
    "minhaj_al_abidin_v4_translated.json": (
        "منهاج العابدين إلى جنة رب العالمين (Minhaj al-Abidin)",
        "Minhaj al-Abidin (The Path of the Worshippers)",
        90,
    ),
    "bidayat_al_hidayah_v4_translated.json": (
        "بداية الهداية (Bidayat al-Hidayah)",
        "Bidayat al-Hidayah (The Beginning of Guidance)",
        89,
    ),
    "mizan_al_amal_v4_translated.json": (
        "ميزان العمل (Mizan al-Amal)",
        "Mizan al-Amal (The Scale of Action)",
        88,
    ),
    "kimiya_yi_saadat_v4_translated.json": (
        "كيمياء السعادة (Kimiya-yi Sa'adat)",
        "Kimiya-yi Sa'adat (The Alchemy of Happiness)",
        87,
    ),
    "qawaid_al_aqaid_v4_translated.json": (
        "قواعد العقائد (Qawa'id al-Aqa'id)",
        "Qawa'id al-Aqa'id (Foundations of the Articles of Faith)",
        86,
    ),
    "al_iqtisad_fi_al_itiqad_v4_translated.json": (
        "الاقتصاد في الاعتقاد (Al-Iqtisad fi al-I'tiqad)",
        "Al-Iqtisad fi al-I'tiqad (Moderation in Belief)",
        85,
    ),
    "maarij_al_quds_v4_translated.json": (
        "معارج القدس في مدارج معرفة النفس (Ma'arij al-Quds)",
        "Ma'arij al-Quds (Ascents of the Holy in Knowing the Soul)",
        84,
    ),
    "al_munqidh_min_al_dalal_v4_translated.json": (
        "المنقذ من الضلال (Al-Munqidh min al-Dalal)",
        "Al-Munqidh min al-Dalal (Deliverance from Error)",
        83,
    ),
    "asnaf_al_maghrurin_v4_translated.json": (
        "أصناف المغرورين (Asnaf al-Maghrurin)",
        "Asnaf al-Maghrurin (Classes of the Deluded)",
        82,
    ),
    "al_mustasfa_v4_translated.json": (
        "المستصفى من علم الأصول (Al-Mustasfa)",
        "Al-Mustasfa (The Quintessence of Legal Theory)",
        80,
    ),
    "shifa_al_ghalil_v4_translated.json": (
        "شفاء الغليل في بيان الشبه والمخيل (Shifa' al-Ghalil)",
        "Shifa' al-Ghalil (Healing the Yearning on Juridical Analogy)",
        78,
    ),
    "al_mankhul_v4_translated.json": (
        "المنخول من تعليقات الأصول (Al-Mankhul)",
        "Al-Mankhul (The Sifted Notes on Legal Principles)",
        76,
    ),
    "al_wasit_v4_translated.json": (
        "الوسيط في المذهب (Al-Wasit fi al-Madhhab)",
        "Al-Wasit fi al-Madhhab (The Medium Compendium of Jurisprudence)",
        75,
    ),
    "al_tibr_al_masbuk_v4_translated.json": (
        "التبر المسبوك في نصيحة الملوك (Al-Tibr al-Masbuk)",
        "Al-Tibr al-Masbuk (Smelted Gold in Counsel for Kings)",
        74,
    ),
    "fadaih_al_batiniyya_v4_translated.json": (
        "فضائح الباطنية (Fada'ih al-Batiniyyah)",
        "Fada'ih al-Batiniyyah (The Infamies of the Esotericists)",
        73,
    ),
    "al_radd_al_jamil_v4_translated.json": (
        "الرد الجميل لإلهية عيسى بصريح الإنجيل (Al-Radd al-Jamil)",
        "Al-Radd al-Jamil (A Fitting Refutation)",
        72,
    ),
    "majmuat_rasail_al_ghazali_v4_translated.json": (
        "مجموعة رسائل الإمام الغزالي (Majmu'at Rasa'il al-Ghazali)",
        "Majmu'at Rasa'il al-Ghazali (Collected Epistles of Al-Ghazali)",
        71,
    ),
    "sirr_al_alamin_v4_translated.json": (
        "سر العالمين وكشف ما في الدارين (Sirr al-Alamin)",
        "Sirr al-Alamin (The Mystery of the Two Worlds)",
        70,
    ),
    "miyar_al_ilm_v4_translated.json": (
        "معيار العلم في فن المنطق (Mi'yar al-Ilm)",
        "Mi'yar al-Ilm (The Standard of Knowledge)",
        69,
    ),
    "mihakk_al_nazar_v4_translated.json": (
        "محك النظر في المنطق (Mihakk al-Nazar)",
        "Mihakk al-Nazar (The Touchstone of Reasoning)",
        68,
    ),
    "tahafut_al_falasifa_v4_translated.json": (
        "تهافت الفلاسفة (Tahafut al-Falasifah)",
        "Tahafut al-Falasifah (The Incoherence of the Philosophers)",
        67,
    ),
    "maqasid_al_falasifah_v4_translated.json": (
        "مقاصد الفلاسفة (Maqasid al-Falasifah)",
        "Maqasid al-Falasifah (The Aims of the Philosophers)",
        66,
    ),
}

IHYA_BOOK_NAMES = [
    "Book of Knowledge (Kitab al-Ilm)",
    "Foundations of the Articles of Faith (Qawa'id al-Aqa'id)",
    "Mysteries of Purity (Kitab Asrar al-Taharah)",
    "Mysteries of Worship & Prayer (Kitab Asrar al-Salah)",
    "Mysteries of the Zakah (Kitab Asrar al-Zakah)",
    "Mysteries of Fasting (Kitab Asrar al-Sawm)",
    "Mysteries of Pilgrimage (Kitab Asrar al-Hajj)",
    "Etiquette of Quran Recitation (Adab Tilawat al-Quran)",
    "Invocations & Supplications (Kitab al-Adhkar wa'l-Da'awat)",
    "Arrangement of Litanies (Tartib al-Awrad)",
    "Etiquette of Eating (Adab al-Akl)",
    "Etiquette of Marriage (Adab al-Nikah)",
    "Etiquette of Acquisition & Earning (Adab al-Kasb)",
    "The Halal & The Haram (Kitab al-Halal wa'l-Haram)",
    "Etiquette of Companionship & Brotherhood (Kitab Adab al-Ulfah)",
    "Etiquette of Seclusion (Kitab Adab al-Uzlah)",
    "Etiquette of Travel (Kitab Adab al-Safar)",
    "Music and Spiritual Ecstasy (Kitab Adab al-Sama' wa'l-Wajd)",
    "Enjoining Good & Forbidding Wrong (Kitab al-Amr bi'l-Ma'ruf)",
    "Manners of Living & Prophetic Virtues (Kitab Adab al-Ma'ishah)",
    "Marvels of the Heart (Kitab Aja'ib al-Qalb)",
    "Disciplining the Soul & Curing the Heart (Riyadat al-Nafs)",
    "Breaking the Two Desires (Kasr al-Shahwatayn)",
    "Vices of the Tongue (Afat al-Lisan)",
    "Condemnation of Anger, Hatred & Envy (Dhamm al-Ghadab)",
    "Condemnation of the World (Dhamm al-Dunya)",
    "Condemnation of Miserliness & Greed (Dhamm al-Bukhl)",
    "Condemnation of Status & Ostentation (Dhamm al-Jah wa'l-Riya')",
    "Condemnation of Pride & Conceit (Dhamm al-Kibr wa'l-Ujb)",
    "Condemnation of Delusion (Dhamm al-Ghurur)",
    "Repentance (Kitab al-Tawbah)",
    "Patience & Gratitude (Kitab al-Sabr wa'l-Shukr)",
    "Fear & Hope (Kitab al-Khawf wa'l-Raja')",
    "Poverty & Renunciation (Kitab al-Faqr wa'l-Zuhd)",
    "Faith in Divine Unity & Trust in God (Kitab al-Tawhid wa'l-Tawakkul)",
    "Love, Longing, Intimacy & Contentment (Kitab al-Mahabbah)",
    "Intention, Sincerity & Truthfulness (Kitab al-Niyyah wa'l-Ikhlas)",
    "Vigilance & Self-Examination (Kitab al-Muraqabah wa'l-Muhasabah)",
    "Contemplation (Kitab al-Tafakkur)",
    "Remembrance of Death & The Afterlife (Kitab Dhikr al-Mawt)",
]

ENGLISH_STOPWORDS = {
    "the", "and", "of", "to", "in", "is", "that", "for", "it", "with", "as", "be",
    "on", "not", "he", "by", "are", "from", "or", "his", "they", "who", "have",
    "you", "we", "their", "them", "him", "will", "shall", "what", "which", "this",
    "but", "all", "one", "upon", "has", "was", "were", "had", "been", "when", "if",
    "there", "into", "out", "up", "so", "no", "nor", "do", "does", "did", "then",
}


def normalize_arabic(text: str) -> str:
    """Normalize Arabic text to bare consonant skeleton for citation matching."""
    if not text:
        return ""
    t = re.sub(r"[\u064B-\u065F\u0670\u06D6-\u06ED\u0640]", "", text)
    t = re.sub(r"[إأآاٱ]", "ا", t)
    t = re.sub(r"ة", "ه", t)
    t = re.sub(r"[ىئ]", "ي", t)
    t = re.sub(r"ؤ", "و", t)
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())


def extract_english_keywords(text: str) -> Set[str]:
    """Extract content-bearing lowercase English words for semantic paragraph alignment."""
    if not text:
        return set()
    clean = re.sub(r"\[\d+\]", "", text.lower())
    words = re.findall(r"[a-z]{4,}", clean)
    return {w for w in words if w not in ENGLISH_STOPWORDS}


def resolve_ihya_subbook_title(sec_idx: int, total_secs: int, title_en: str, title_ar: str) -> str:
    """Resolve specific Book of the Ihya from section title or proportional index across the 40 books."""
    t_low = title_en.lower()
    for b in IHYA_BOOK_NAMES:
        eng_part = b.split("(")[0].strip().lower()
        ar_part = b.split("(")[1].rstrip(")").strip().lower() if "(" in b else ""
        if eng_part in t_low or (ar_part and ar_part in t_low):
            return f"إحياء علوم الدين — {b}"
    approx_book = min(len(IHYA_BOOK_NAMES) - 1, int((sec_idx / max(1, total_secs)) * len(IHYA_BOOK_NAMES)))
    return f"إحياء علوم الدين — {IHYA_BOOK_NAMES[approx_book]}"


def extract_arabic_passage_window(raw_ar: str, word_char_pos: int, match_char_len: int) -> str:
    """Extract a clean, complete classical Arabic commentary passage surrounding the cited verse."""
    start_pos = max(0, word_char_pos - 260)
    end_pos = min(len(raw_ar), word_char_pos + match_char_len + 460)

    prefix = raw_ar[start_pos:word_char_pos]
    for sep in ["\n\n", "###", "\n", "قال ", "قوله ", ". ", "؛"]:
        idx = prefix.rfind(sep)
        if idx != -1 and (word_char_pos - (start_pos + idx)) < 200:
            start_pos = start_pos + idx + (len(sep) if sep in ("\n\n", "\n", ". ", "؛") else 0)
            break

    suffix = raw_ar[word_char_pos + match_char_len : end_pos]
    for sep in ["\n\n", "###", ". ", "؛", "\n"]:
        idx = suffix.find(sep)
        if idx != -1 and idx > 90:
            end_pos = word_char_pos + match_char_len + idx + (1 if sep == ". " else 0)
            break

    passage = raw_ar[start_pos:end_pos].strip()
    passage = re.sub(r"PageV\d+P\d+", "", passage)
    passage = re.sub(r"###\s*\|*", "", passage)
    passage = " ".join(passage.split())
    return passage


def find_best_aligned_english_passage(
    en_paras: List[str],
    en_para_norms: List[str],
    en_para_kw: List[Set[str]],
    pos_ratio: float,
    matched_gram: str,
    verse_norm_grams: List[str],
    verse_en_kw: Set[str],
) -> str:
    """
    Multi-Signal Semantic Paragraph Aligner:
      1. Exact matched Arabic n-gram inside `{«...»}` (+45 pts) or other n-gram of the same verse (+25 pts)
      2. Lexical overlap with the verse's English translation keywords (+2.8 pts per keyword)
      3. Quranic citation markers (`He Most High said`, `statement of God`, `{«`, quotation marks) (+3.5 pts)
      4. Distance penalty from proportional structural position (`-1.35 * abs(i - target_idx)`)
    """
    if not en_paras:
        return ""
    n_p = len(en_paras)
    target_idx = max(0, min(n_p - 1, int(round(pos_ratio * (n_p - 1)))))

    best_idx = target_idx
    best_score = -1e9

    for i, p in enumerate(en_paras):
        if len(p) < 35 and n_p > 1:
            continue
        score = 0.0
        # 1. Direct embedded Arabic n-gram match inside `{«...»}`
        p_norm_ar = en_para_norms[i]
        if p_norm_ar:
            if matched_gram and matched_gram in p_norm_ar:
                score += 45.0
            else:
                for g in verse_norm_grams:
                    if g in p_norm_ar:
                        score += 25.0
                        break

        # 2. English translation keyword overlap
        if verse_en_kw and en_para_kw[i]:
            overlap = len(verse_en_kw & en_para_kw[i])
            score += overlap * 2.8

        # 3. Citation cues
        p_low = p.lower()
        if any(
            cue in p_low
            for cue in (
                "most high said",
                "exalted said",
                "statement of god",
                "his saying",
                "word of god",
                "qur'an",
                "quran",
                "verse",
                "surah",
                "sūrat",
            )
        ):
            score += 3.5
        if "{" in p or "«" in p or '"' in p or "“" in p:
            score += 2.0

        # 4. Structural proximity to Arabic position ratio
        dist = abs(i - target_idx)
        score -= dist * 1.35

        if score > best_score:
            best_score = score
            best_idx = i

    selected = en_paras[best_idx]
    # If the selected paragraph is a short introductory sentence or heading (< 140 chars) and there is a following paragraph, combine them
    if len(selected) < 160 and best_idx + 1 < n_p and not en_paras[best_idx + 1].startswith("###"):
        selected = selected + "\n\n" + en_paras[best_idx + 1]
    elif len(selected) < 240 and best_idx + 1 < n_p and best_score >= 15.0 and len(en_paras[best_idx + 1]) < 450:
        # Include immediate commentary paragraph following the verse quote
        selected = selected + "\n\n" + en_paras[best_idx + 1]

    selected = re.sub(r"^###\s*\|*\s*", "", selected).strip()
    return selected


def classify_commentary(arabic: str, english: str, book_key: str) -> Tuple[str, str, str]:
    """Classify the commentary into thematic badge and description."""
    al = arabic.lower()
    el = english.lower()

    if "jawahir" in book_key:
        return (
            "jawahir",
            "Jawahir al-Quran",
            "Imam al-Ghazali on the jewels, pearls, and inner secrets of this Quranic verse",
        )
    if "mishkat" in book_key:
        return (
            "mishkat",
            "Mishkat al-Anwar",
            "Imam al-Ghazali's metaphysics of Divine Light and spiritual unveiling",
        )
    if "maqsad" in book_key:
        return (
            "asma",
            "Divine Names",
            "Imam al-Ghazali on the Ninety-Nine Beautiful Names of God and their counsel",
        )
    if any(k in al for k in ["دعاء", "ادعوني", "استجب", "يا رب", "اللهم"]) or "supplication" in el or "du'a" in el:
        return "dua", "Du'a", "Imam al-Ghazali on supplications, prayers, and their spiritual power"
    if any(k in al for k in ["صلى الله عليه", "قال رسول", "روي عن", "حديث"]) or "hadith" in el or "narrated" in el:
        return "hadith", "Hadith", "Prophetic traditions and scholastic commentary by Imam al-Ghazali"
    if any(k in al for k in ["قلب", "سر", "معرفة", "نور", "إخلاص", "يقين"]) or "heart" in el or "spiritual" in el:
        return "spiritual", "Insight", "Imam al-Ghazali's epistemic insights into the spiritual heart and inner faith"
    if any(k in al for k in ["خلق", "صبر", "شكر", "حسد", "رياء", "تواضع"]) or "ethics" in el or "patience" in el or "character" in el:
        return "ethics", "Ethics", "Imam al-Ghazali on purifying the character, moral diseases, and spiritual remedies"
    if any(k in al for k in ["ذكر", "تسبيح", "استغفار", "تهليل"]) or "dhikr" in el or "remembrance" in el:
        return "dhikr", "Dhikr", "Imam al-Ghazali on constant remembrance of God and contemplative invocations"
    if any(k in al for k in ["صلاة", "زكاة", "صوم", "حج", "طهارة"]) or "prayer" in el or "worship" in el:
        return "fiqh", "Worship", "Imam al-Ghazali on the inner and outer dimensions of worship"
    if any(k in al for k in ["موت", "قبر", "آخرة", "جنة", "نار", "حساب"]) or "death" in el or "afterlife" in el:
        return "afterlife", "Afterlife", "Imam al-Ghazali on the journey of the soul, death, and the Hereafter"
    return "general", "Commentary", "Classical scholastic commentary by Imam Abu Hamid al-Ghazali"


def main() -> None:
    print("=" * 85)
    print("🏛️  IHYA TAFSIR v7 + ROOTFORMER STAGE 15.5 MULTI-WORK GHAZALI TAFSIR BUILDER")
    print("=" * 85)

    print("[1/6] Loading Quran Master Verses (verses_v4.json) & Building Distinctive N-Gram Index...")
    with open(VERSES_V4_PATH, "r", encoding="utf-8") as f:
        verses_v4: Dict[str, List[Dict[str, Any]]] = json.load(f)

    gram4_to_verses: Dict[str, List[str]] = defaultdict(list)
    gram3_to_verses: Dict[str, List[str]] = defaultdict(list)
    verse_norm_grams: Dict[str, List[str]] = defaultdict(list)
    verse_en_keywords: Dict[str, Set[str]] = {}
    verse_ar_text: Dict[str, str] = {}

    for s_str, v_list in verses_v4.items():
        for v in v_list:
            vk = f"{s_str}:{v['ayah']}"
            verse_ar_text[vk] = v.get("text", "")
            verse_en_keywords[vk] = extract_english_keywords(v.get("translation", ""))
            nw = normalize_arabic(v.get("text", "")).split()
            if not nw:
                continue
            if len(nw) >= 4:
                for i in range(len(nw) - 3):
                    g4 = " ".join(nw[i : i + 4])
                    if len(g4) >= 14:
                        gram4_to_verses[g4].append(vk)
                        verse_norm_grams[vk].append(g4)
            elif len(nw) == 3:
                g3 = " ".join(nw)
                if len(g3) >= 10:
                    gram3_to_verses[g3].append(vk)
                    verse_norm_grams[vk].append(g3)
            elif len(nw) == 2:
                g2 = " ".join(nw)
                if len(g2) >= 10:
                    gram3_to_verses[g2].append(vk)
                    verse_norm_grams[vk].append(g2)

    unique_g4: Dict[str, str] = {g: vks[0] for g, vks in gram4_to_verses.items() if len(set(vks)) == 1}
    unique_g3: Dict[str, str] = {g: vks[0] for g, vks in gram3_to_verses.items() if len(set(vks)) == 1}
    print(f"  -> Indexed {len(unique_g4):,} unique 4-grams and {len(unique_g3):,} unique short-verse 3-grams.")

    print("[2/6] Scanning All 26 Ghazali Works & Aligning Arabic-English Passages...")
    tafsir_candidates: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    seen_entry_hashes: Set[str] = set()
    all_extracted_arabic_passages: List[str] = []

    json_files = sorted(glob.glob(str(GHAZALI_V6_DIR / "*_v4_translated.json")))
    for fpath in json_files:
        fname = os.path.basename(fpath)
        book_label_bilingual, book_label_en, book_priority = GHAZALI_WORKS_META.get(
            fname, (fname.replace("_v4_translated.json", ""), fname, 65)
        )
        with open(fpath, "r", encoding="utf-8") as f:
            sections = json.load(f)
        if not isinstance(sections, list):
            continue

        total_secs = len(sections)
        book_verse_hits = 0

        for sec_idx, sec in enumerate(sections):
            raw_ar = sec.get("arabic_text", "")
            raw_en = sec.get("translation", "")
            if not raw_ar or not raw_en:
                continue

            title_ar = sec.get("title_ar", f"Section {sec_idx + 1}")
            title_en = sec.get("title_en", f"Section {sec_idx + 1}")
            ch_idx = sec.get("chapter_index", sec_idx + 1)
            anchors = sec.get("anchors", "")

            if fname == "ihya_ulum_al_din_v4_translated.json":
                effective_book_title = resolve_ihya_subbook_title(sec_idx, total_secs, title_en, title_ar)
            else:
                effective_book_title = book_label_bilingual

            # Build word-level normalized Arabic tokens with character offsets in `raw_ar`
            # so we know the exact character position of any matched verse n-gram!
            raw_tokens = [(m.group(0), m.start(), m.end()) for m in re.finditer(r"\S+", raw_ar)]
            norm_words: List[str] = []
            norm_word_char_starts: List[int] = []
            norm_word_char_ends: List[int] = []

            for tok_str, c_st, c_en in raw_tokens:
                nw = normalize_arabic(tok_str)
                if nw:
                    for sub_w in nw.split():
                        norm_words.append(sub_w)
                        norm_word_char_starts.append(c_st)
                        norm_word_char_ends.append(c_en)

            n_w = len(norm_words)
            if n_w < 3:
                continue

            # Discover all Quran verses cited in this section (earliest occurrence per verse in section)
            sec_verse_matches: Dict[str, Tuple[int, int, str]] = {}
            for i in range(n_w - 3):
                g4 = f"{norm_words[i]} {norm_words[i + 1]} {norm_words[i + 2]} {norm_words[i + 3]}"
                vk = unique_g4.get(g4)
                if vk and vk not in sec_verse_matches:
                    c_st = norm_word_char_starts[i]
                    c_en = norm_word_char_ends[i + 3]
                    sec_verse_matches[vk] = (c_st, c_en - c_st, g4)

            for i in range(n_w - 2):
                g3 = f"{norm_words[i]} {norm_words[i + 1]} {norm_words[i + 2]}"
                vk = unique_g3.get(g3)
                if vk and vk not in sec_verse_matches:
                    c_st = norm_word_char_starts[i]
                    c_en = norm_word_char_ends[i + 2]
                    sec_verse_matches[vk] = (c_st, c_en - c_st, g3)

            for i in range(n_w - 1):
                g2 = f"{norm_words[i]} {norm_words[i + 1]}"
                vk = unique_g3.get(g2)
                if vk and vk not in sec_verse_matches:
                    c_st = norm_word_char_starts[i]
                    c_en = norm_word_char_ends[i + 1]
                    sec_verse_matches[vk] = (c_st, c_en - c_st, g2)

            if not sec_verse_matches:
                continue

            # Precompute English paragraph structures for this section once
            en_paras = [p.strip() for p in raw_en.split("\n\n") if p.strip()]
            en_para_norms = [normalize_arabic(p) for p in en_paras]
            en_para_kw = [extract_english_keywords(p) for p in en_paras]

            for vk, (char_pos, match_len, matched_gram) in sec_verse_matches.items():
                pos_ratio = char_pos / max(1, len(raw_ar))
                ar_passage = extract_arabic_passage_window(raw_ar, char_pos, match_len)
                if len(ar_passage) < 30:
                    continue

                dedup_sig = hashlib.md5(f"{vk}:{normalize_arabic(ar_passage[:120])}".encode("utf-8")).hexdigest()
                if dedup_sig in seen_entry_hashes:
                    continue

                en_passage = find_best_aligned_english_passage(
                    en_paras=en_paras,
                    en_para_norms=en_para_norms,
                    en_para_kw=en_para_kw,
                    pos_ratio=pos_ratio,
                    matched_gram=matched_gram,
                    verse_norm_grams=verse_norm_grams.get(vk, [matched_gram]),
                    verse_en_kw=verse_en_keywords.get(vk, set()),
                )
                if len(en_passage) < 40:
                    continue

                seen_entry_hashes.add(dedup_sig)
                book_verse_hits += 1
                all_extracted_arabic_passages.append(ar_passage)

                ctype, badge, topic_desc = classify_commentary(ar_passage, en_passage, fname)
                tafsir_candidates[vk].append(
                    {
                        "arabic": ar_passage,
                        "english": en_passage,
                        "book_title": effective_book_title,
                        "section_title_ar": title_ar,
                        "section_title_en": title_en,
                        "section_index": ch_idx,
                        "anchors": anchors if anchors and len(anchors) > 15 else None,
                        "content_type": ctype,
                        "topic": f"{topic_desc} — {book_label_en}",
                        "badge": badge,
                        "_priority": book_priority,
                    }
                )

        print(f"  -> {fname:44s}: {book_verse_hits:4d} aligned commentary passages")

    print(f"[3/6] Building Rootformer Stage 15.5 Corpus Asl-Arabi Index across {len(all_extracted_arabic_passages):,} passages...")
    corpus_indices = build_corpus_asl_arabi_index(all_extracted_arabic_passages)

    print("[4/6] Applying Rootformer Stage 15.5 Original Arabic Script `(الأصل العربي)` & Istilah/Alam Enrichment...")
    final_tafsir: Dict[str, List[Dict[str, Any]]] = {}
    total_enriched_entries = 0
    asl_arabi_anchor_count = 0

    for vk, entries in tafsir_candidates.items():
        # Sort by book priority (Jawahir & Ihya first), presence of lexical anchors, and commentary depth
        entries.sort(
            key=lambda e: (
                e.get("_priority", 70),
                1 if e.get("anchors") else 0,
                min(1200, len(e.get("english", ""))),
            ),
            reverse=True,
        )
        # Keep up to 4 richest passages per verse, preferring diversity of books when available
        selected: List[Dict[str, Any]] = []
        seen_books: Set[str] = set()
        for e in entries:
            b_title = e["book_title"]
            if len(selected) < 4 and (b_title not in seen_books or len(selected) < 2):
                selected.append(e)
                seen_books.add(b_title)
        if len(selected) < 3:
            for e in entries:
                if e not in selected and len(selected) < 3:
                    selected.append(e)

        cleaned_list: List[Dict[str, Any]] = []
        for e in selected:
            e_copy = dict(e)
            e_copy.pop("_priority", None)
            enriched_en = restore_and_enrich_asl_arabi_output(
                e_copy["english"],
                ar_source=e_copy["arabic"],
                corpus_indices=corpus_indices,
            )
            e_copy["english"] = enriched_en
            if re.search(r"\([\u0600-\u06FF\s]+\)", enriched_en):
                asl_arabi_anchor_count += 1
            cleaned_list.append(e_copy)
            total_enriched_entries += 1

        final_tafsir[vk] = cleaned_list

    print(
        f"  -> Enriched {total_enriched_entries:,} commentary passages across {len(final_tafsir):,} unique Quranic verses "
        f"({asl_arabi_anchor_count:,} passages with Stage 15.5 Original Arabic Script `(الأصل العربي)` anchors)."
    )

    print("[5/6] Saving Master Tafsir Datasets (ihya_tafsir_v7_master.json, v4_master.json, v2.json)...")
    with open(OUTPUT_V7_MASTER, "w", encoding="utf-8") as f:
        json.dump(final_tafsir, f, indent=2, ensure_ascii=False)
    with open(OUTPUT_V4_MASTER, "w", encoding="utf-8") as f:
        json.dump(final_tafsir, f, indent=2, ensure_ascii=False)
    with open(OUTPUT_V2_COMPAT, "w", encoding="utf-8") as f:
        json.dump(final_tafsir, f, ensure_ascii=False)

    print("[6/6] Injecting v7 Rootformer Stage 15.5 Tafsir into all 114 Surah Chunk Files...")
    db_words = defaultdict(lambda: defaultdict(dict))
    if WORDS_DB_PATH.exists():
        conn = sqlite3.connect(str(WORDS_DB_PATH))
        cur = conn.cursor()
        rows = cur.execute("SELECT sura, ayah, word, bn, en FROM allwords ORDER BY sura, ayah, word").fetchall()
        conn.close()
        for sura, ayah, word, bn, en in rows:
            clean_en = en.replace("ʿ", "").strip() if en else ""
            db_words[sura][ayah][word] = (bn.strip() if bn else "", clean_en)

    for s_num in range(1, 115):
        chunk_path = CHUNKS_DIR / f"surah_{s_num}.dat"
        if not chunk_path.exists():
            continue

        with open(chunk_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        verses = data.get("verses", [])
        surah_tafsir: Dict[str, Any] = {}

        for v in verses:
            ayah = v["ayah"]
            vk = f"{s_num}:{ayah}"
            if vk in final_tafsir:
                surah_tafsir[str(ayah)] = final_tafsir[vk]
                v["hasIhya"] = True
            else:
                v["hasIhya"] = False

            ayah_w = db_words[s_num][ayah]
            for w_idx, w in enumerate(v.get("words", [])):
                word_num = w_idx + 1
                if word_num in ayah_w:
                    bn, en = ayah_w[word_num]
                    if en:
                        w["translit"] = en
                    if not w.get("latinTranslit") and w.get("transliteration"):
                        w["latinTranslit"] = w.get("transliteration")
                    elif not w.get("latinTranslit") and bn:
                        w["latinTranslit"] = bn

        data["tafsir"] = surah_tafsir

        with open(chunk_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

        if ANDROID_CHUNKS_DIR.exists():
            android_dest = ANDROID_CHUNKS_DIR / f"surah_{s_num}.dat"
            with open(android_dest, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)

    print("=" * 85)
    print(f"✅ DONE: Injected {total_enriched_entries:,} v7 Ghazali Tafsir entries across {len(final_tafsir):,} verses into all 114 chunks!")
    print("=" * 85)


if __name__ == "__main__":
    main()
