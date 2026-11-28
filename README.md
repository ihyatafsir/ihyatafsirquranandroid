# Ihya Tafsir — Quranic Madani Mushaf & Imam al-Ghazālī Exegesis (Android App)

**Ihya Tafsir** (`com.ihyatafsir`, v9.3.0) is an open-source React Native (Expo + Native Kotlin/ExoPlayer) Android application uniting:

1. **Imam Abū Ḥāmid al-Ghazālī's Multi-Work Qurʾānic Exegesis (*Ihya Tafsir v10* — Pure Native-BF16 + AynEngine Classical Lexica RAG)**
   - **666** supervised, zero-defect Arabic–English Quranic commentary passages (**800** verse links covering **651** verses across **94 / 114** Surahs, including **89** continuous multi-ayah passages), drawn from **21 distinct works of Imam al-Ghazālī** (scanned across 26 classical treatises):
     - **518** passages across **38 of the 40 books** of ***Iḥyāʾ ʿUlūm al-Dīn*** (*Revival of the Religious Sciences*)
     - **148** passages across **20 companion works**: *Mīzān al-ʿAmal* (28), *al-Maqṣad al-Asnā* (17), *Minhāj al-ʿĀbidīn* (15), *Maʿārij al-Quds* (15), *Jawāhir al-Qurʾān* (12), *Qawāʿid al-ʿAqāʾid* (10), *al-Iqtiṣād fī al-Iʿtiqād* (9), *Mishkāt al-Anwār* (7), *al-Mustaṣfā* (6), *Bidāyat al-Hidāyah* (6), *al-Tibr al-Masbūk* (6), *al-Wasīṭ* (5), *Kīmiyā-yi Saʿādat* (3), *Sirr al-ʿĀlamīn* (2), *al-Munqidh min al-Ḍalāl* (2), *al-Mankhūl* (1), *al-Radd al-Jamīl* (1), *Aṣnāf al-Maghrūrīn* (1), *Maqāṣid al-Falāsifah* (1), and *Faḍāʾiḥ al-Bāṭiniyyah* (1).
   - Translated using **Rootformer-27B Stage 17.12** merged cleanly into **official unquantized `BF16` `Qwen/Qwen3.5-27B`** (zero 4-bit dequantization noise, zero FP8 quantization noise), grounded in **AynEngine Classical Lexica RAG** (*Lisān al-ʿArab*, al-Rāghib's *al-Mufradāt*, Ibn al-Athīr's *al-Nihāyah fī Gharīb al-Ḥadīth*, Ibn Fāris's *Maqāyīs al-Lughah*, and *Murakkabāt & Gharīb*), with exact 40-book *Iḥyāʾ* attribution, scrubbed Shamela/al-ʿIrāqī footnotes, verified honorifics, and 100% canonical 6,236-verse Qurʾān citations.
   - Standalone Bilingual Dataset on HuggingFace: **[`enver/ihya-tafsir-ghazali-quran-ar-en`](https://huggingface.co/datasets/enver/ihya-tafsir-ghazali-quran-ar-en)**

2. **V10 Native Quranic Arabic CTC + *Kitāb al-ʿAyn* Makhraj Millisecond Letter Timing**
   - 100% phoneme/grapheme-level timing coverage across **5 reciters**:
     - Abdul Basit Murattal (Hafs — 6,236 verses / 326,160 letters)
     - Muhammad Siddiq al-Minshawi (Hafs — 6,236 verses / 326,160 letters)
     - Abdul Basit Mujawwad (Hafs — 6,236 verses / 326,160 letters)
     - Abdul Basit Warsh ʿan Nāfiʿ (Madani Warsh — 6,214 verses / 326,249 letters)
     - Mohammad Ahmed Hussein (MAH — 35 recorded Surahs / 1,813 verses + V10 fallback)
   - Powered by [scripts/timing/gpu_align_v10_quran_ctc.py](scripts/timing/gpu_align_v10_quran_ctc.py): native Quranic Arabic CTC acoustic alignment + 5 ms Hann-windowed 40-band Log-Mel spectral flux + adaptive RMS VAD + 5-channel *Kitāb al-ʿAyn* Makhraj acoustic filter bank + 2D Viterbi boundary snapping.
   - Standalone Aligner & 5-Reciter Millisecond Timing Dataset on HuggingFace: **[`enver/quran-letter-timing-v10-ctc-makhraj`](https://huggingface.co/datasets/enver/quran-letter-timing-v10-ctc-makhraj)**

3. **Continuous Hold-to-Recite Pure `1.00×` Finger-Follow Mode & Madani Mushaf**
   - Native Android Kotlin / ExoPlayer audio engine (`FingerFollowAudioModule.kt`) maintaining pure original `1.00×` recitation speed while gliding along continuous under-line luminous **Noor Guide Rails**.
   - Full **Hafs ʿan ʿĀṣim** & **Warsh ʿan Nāfiʿ** Madani Mushaf rendering with 100% native Amiri Quran typography (`0` missing glyphs), fixed-screen RTL swipe navigation across Mushaf, Tafsir, and Word Study, Word-by-Word isolated audio, multi-translation support (Saheeh International, Abdel Haleem, Thomas Cleary, German Rida, Ibn Kathir, Al-Jalalayn), and offline Surah audio downloads.

---

## Verification & Test Suite

Run TypeScript static analysis and the complete 26-test integrity suite (timing integrity, grapheme alignment, 60 FPS playback simulation, Warsh integrity, Word Study & MAH, Ihya v10 quality/telemetry, and Finger-Follow engine):

```bash
./node_modules/.bin/tsc --noEmit
python3 -u tests/run_all_tests.py
```

---

## Scholarly Attribution & Credits

We gratefully acknowledge the scholars, open-source authors, and foundational projects that made this work possible:

- **Imam Abū Ḥāmid al-Ghazālī (450–505 AH / 1058–1111 CE)** — *Iḥyāʾ ʿUlūm al-Dīn*, *Jawāhir al-Qurʾān*, *Mishkāt al-Anwār*, *al-Maqṣad al-Asnā*, *Minhāj al-ʿĀbidīn*, *Mīzān al-ʿAmal*, and companion works (classical Arabic source editions via OpenITI / Shamela).
- **Classical Arabic Lexicographers**: al-Khalīl ibn Aḥmad al-Farāhīdī (*Kitāb al-ʿAyn*), Ibn Manẓūr (*Lisān al-ʿArab*), al-Rāghib al-Iṣfahānī (*al-Mufradāt fī Gharīb al-Qurʾān*), Ibn al-Athīr (*al-Nihāyah fī Gharīb al-Ḥadīth*), Ibn Fāris (*Maqāyīs al-Lughah*), and al-Zamakhsharī (*Asās al-Balāghah*).
- **Base Language Model & Fine-Tuning**: Alibaba Qwen Team ([`Qwen/Qwen3.5-27B`](https://huggingface.co/Qwen/Qwen3.5-27B)) + Rootformer-27B Stage 17.12 (`Al-Muḥaqqiq al-Muṣaddiq`).
- **Quranic CTC Acoustic Alignment Backbone**:
  - Meta AI (`facebook/wav2vec2-large-xlsr-53`)
  - Jonatas Grosman (`jonatasgrosman/wav2vec2-large-xlsr-53-arabic`)
  - `rabah2026` ([`rabah2026/wav2vec2-large-xlsr-53-arabic-quran-v_final`](https://huggingface.co/rabah2026/wav2vec2-large-xlsr-53-arabic-quran-v_final))
  - EveryAyah.com & QuranCDN for verse and word-by-word recitation audio, and Reciter Mohammad Ahmed Hussein (MAH).
- **Typography**: Amiri Quran font by Khaled Hosny.
