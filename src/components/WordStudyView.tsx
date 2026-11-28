import React, { useState, useRef, useCallback, useEffect } from 'react';
import {
  View,
  Text,
  StyleSheet,
  FlatList,
  TouchableOpacity,
} from 'react-native';
import { Verse, Word, TransliterationMode, TranslationId, LetterTimingEntry, HighlightingMode } from '../types/quran';
import { analyzeWordTajweed } from '../utils/tajweedStudentEngine';

function normalizeDisplayArabic(wordText: string): string {
  return wordText.replace(/\u065E/g, '\u064C').replace(/\u06D2/g, '\u0649');
}

function splitArabicGraphemeClusters(wordText: string): string[] {
  const isDiacritic = (ch: string) => /[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u08F0-\u08FF]/.test(ch);
  const clusters: string[] = [];
  let cur = '';
  for (const ch of wordText) {
    if (isDiacritic(ch)) {
      if (cur) {
        cur += ch;
      } else {
        clusters.push(ch);
      }
    } else {
      if (cur) {
        clusters.push(cur);
      }
      cur = ch;
    }
  }
  if (cur) {
    clusters.push(cur);
  }
  return clusters;
}

// Arabic right-joining-only letters (do not connect to the following letter on the left)
const NON_LEFT_JOINING_CHARS = new Set([
  'ا', 'أ', 'إ', 'آ', 'ٱ',
  'د', 'ذ', 'ر', 'ز', 'و', 'ؤ',
  'ة', 'ى', 'ء',
]);

function renderConnectedArabicWordWithLetterHighlight(
  wordText: string,
  activeCharIdx: number,
  activeStyle: any,
  passedStyle: any
): React.ReactNode {
  const clusters = splitArabicGraphemeClusters(wordText);
  if (clusters.length === 0) return wordText;

  const clampedIdx = Math.max(0, Math.min(activeCharIdx, clusters.length - 1));
  const ZWJ = '\u200D';

  const getBaseChar = (cluster: string): string => {
    for (const ch of cluster) {
      if (!/[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u08F0-\u08FF]/.test(ch)) {
        return ch;
      }
    }
    return cluster[0] || '';
  };

  const joinsToNext = (cIdx: number): boolean => {
    if (cIdx < 0 || cIdx >= clusters.length - 1) return false;
    const base = getBaseChar(clusters[cIdx]);
    return !NON_LEFT_JOINING_CHARS.has(base);
  };

  // Group into maximally 3 contiguous runs (passed, active, upcoming) and preserve cursive shaping across boundaries via ZWJ
  const passedRaw = clusters.slice(0, clampedIdx).join('');
  const activeRaw = clusters[clampedIdx] || '';
  const upcomingRaw = clusters.slice(clampedIdx + 1).join('');

  const joinBeforeActive = clampedIdx > 0 && joinsToNext(clampedIdx - 1);
  const joinAfterActive = clampedIdx < clusters.length - 1 && joinsToNext(clampedIdx);

  const passedText = passedRaw ? (joinBeforeActive ? `${passedRaw}${ZWJ}` : passedRaw) : '';
  const activeText = `${joinBeforeActive ? ZWJ : ''}${activeRaw}${joinAfterActive ? ZWJ : ''}`;
  const upcomingText = upcomingRaw ? (joinAfterActive ? `${ZWJ}${upcomingRaw}` : upcomingRaw) : '';

  return (
    <>
      {passedText ? <Text style={passedStyle}>{passedText}</Text> : null}
      <Text style={activeStyle}>{activeText}</Text>
      {upcomingText ? <Text>{upcomingText}</Text> : null}
    </>
  );
}

interface WordStudyViewProps {
  verses: Verse[];
  surahNumber: number;
  currentVerseKey: string | null;
  currentTimeMs?: number;
  isPlaying: boolean;
  activeWordIdx: number;
  activeCharIdx?: number;
  highlightMode?: HighlightingMode;
  letterTimingMap?: { [key: string]: LetterTimingEntry[] };
  fontSize?: number;
  translitFontSize?: number;
  autoScroll?: boolean;
  showTajweed?: boolean;
  showTransliteration?: boolean;
  transliterationMode?: TransliterationMode;
  showTranslation?: boolean;
  activeTranslation?: TranslationId;
  onSeekAyah: (ayahNumber: number) => void;
  onOpenTafsirForAyah?: (ayahNumber: number) => void;
  onSwipeSurah?: (delta: -1 | 1) => void;
  onWordSingleClick: (surah: number, ayah: number, wordIdx: number, wordText: string, wordObj?: Word) => void;
  onWordDoubleClick: (surah: number, ayah: number, wordIdx: number, wordText: string, wordObj?: Word) => void;
}

export const WordStudyView: React.FC<WordStudyViewProps> = ({
  verses,
  surahNumber,
  currentVerseKey,
  currentTimeMs = 0,
  isPlaying,
  activeWordIdx,
  activeCharIdx = -1,
  highlightMode = 'letter',
  letterTimingMap,
  fontSize = 26,
  translitFontSize = 11,
  autoScroll = true,
  showTajweed = true,
  showTransliteration = true,
  transliterationMode = 'specialRTL',
  showTranslation = true,
  activeTranslation = 'sahih',
  onSeekAyah,
  onOpenTafsirForAyah,
  onSwipeSurah,
  onWordSingleClick,
  onWordDoubleClick,
}) => {
  const flatListRef = useRef<FlatList>(null);
  const [pulsingWordKey, setPulsingWordKey] = useState<string | null>(null);
  const lastTapRef = useRef<{ key: string; time: number; timer: any }>({
    key: '',
    time: 0,
    timer: null,
  });

  // Auto-scroll to active Ayah card during playback
  useEffect(() => {
    if (autoScroll && currentVerseKey && isPlaying && verses && verses.length > 0) {
      const parts = currentVerseKey.split(':');
      const ayahNum = parseInt(parts[1] || parts[0], 10);
      const idx = verses.findIndex(v => v.ayah === ayahNum);
      if (idx >= 0 && flatListRef.current) {
        try {
          flatListRef.current.scrollToIndex({
            index: idx,
            animated: true,
            viewPosition: 0.15,
          });
        } catch {
          // Ignore layout race condition
        }
      }
    }
  }, [autoScroll, currentVerseKey, isPlaying, verses]);

  const handleWordTap = useCallback((ayah: number, wordIdx: number, wordObj: Word) => {
    const key = `${surahNumber}:${ayah}:${wordIdx}`;
    const now = Date.now();
    const DOUBLE_TAP_DELAY = 300;

    if (lastTapRef.current.key === key && (now - lastTapRef.current.time) < DOUBLE_TAP_DELAY) {
      if (lastTapRef.current.timer) {
        clearTimeout(lastTapRef.current.timer);
      }
      lastTapRef.current = { key: '', time: 0, timer: null };

      setPulsingWordKey(key);
      setTimeout(() => setPulsingWordKey(p => p === key ? null : p), 600);

      onWordDoubleClick(surahNumber, ayah, wordIdx, wordObj.arabic, wordObj);
    } else {
      if (lastTapRef.current.timer) {
        clearTimeout(lastTapRef.current.timer);
      }

      const timer = setTimeout(() => {
        lastTapRef.current = { key: '', time: 0, timer: null };

        setPulsingWordKey(key);
        setTimeout(() => setPulsingWordKey(p => p === key ? null : p), 600);

        onWordSingleClick(surahNumber, ayah, wordIdx, wordObj.arabic, wordObj);
      }, 280);

      lastTapRef.current = { key, time: now, timer };
    }
  }, [surahNumber, onWordSingleClick, onWordDoubleClick]);

  const getVerseTranslationText = (item: Verse): string => {
    switch (activeTranslation) {
      case 'haleem':
        return item.haleemTranslation || item.translation || '';
      case 'cleary':
        return item.clearyTranslation || item.translation || '';
      case 'rida':
        return item.ridaGermanTranslation || item.translation || '';
      case 'kathir':
        return item.ibnKathirTranslation || item.translation || '';
      case 'jalalayn':
        return item.jalalaynTranslation || item.translation || '';
      case 'sahih':
      default:
        return item.translation || '';
    }
  };

  const getWordTransliterationText = (word: Word): string => {
    if (transliterationMode === 'specialRTL') {
      return word.translit || word.transliteration || word.latinTranslit || '';
    }
    return word.latinTranslit || word.transliteration || word.translit || '';
  };

  const renderVerseCard = useCallback(({ item }: { item: Verse }) => {
    const isCurrentVerse = currentVerseKey === `${surahNumber}:${item.ayah}` || currentVerseKey === `${item.ayah}`;
    const words: Word[] = item.words && item.words.length > 0
      ? item.words
      : (item.text || '').trim().split(/\s+/).map((w, idx) => ({ id: idx + 1, arabic: w }));

    const verseTranslation = getVerseTranslationText(item);

    return (
      <View style={[styles.verseCard, isCurrentVerse && styles.verseCardActive]}>
        {/* Ayah Header Bar */}
        <View style={styles.verseHeader}>
          <View style={styles.headerBadgesGroup}>
            <TouchableOpacity
              style={styles.ayahBadgeBtn}
              onPress={() => onSeekAyah(item.ayah)}
            >
              <Text style={styles.ayahBadgeText}>آية {item.ayah}</Text>
              <Text style={styles.playIcon}>{isCurrentVerse && isPlaying ? '❚❚' : '▶'}</Text>
            </TouchableOpacity>

            {onOpenTafsirForAyah && (
              <TouchableOpacity
                style={[styles.tafsirBadgeBtn, item.hasIhya && styles.tafsirBadgeBtnHasIhya]}
                onPress={() => onOpenTafsirForAyah(item.ayah)}
              >
                <Text style={[styles.tafsirBadgeText, item.hasIhya && styles.tafsirBadgeTextHasIhya]}>
                  {item.hasIhya ? '✦ تفسير الإحياء' : 'تفسير'}
                </Text>
              </TouchableOpacity>
            )}
          </View>

          <View style={styles.hintContainer}>
            <Text style={styles.hintText}>نقرة: صوت الكلمة • نقرتين: تحليل الحروف</Text>
          </View>
        </View>

        {/* Word-by-Word Tokens (Right-to-Left Natural Reading) */}
        <View style={styles.wordsWrapContainer}>
          {words.map((word, wIdx) => {
            const wordKey = `${surahNumber}:${item.ayah}:${wIdx}`;
            const isPulsing = pulsingWordKey === wordKey;
            const isWordReciting = isCurrentVerse && isPlaying && activeWordIdx === wIdx;
            const wordTranslit = getWordTransliterationText(word);
            const isRtlTranslit = transliterationMode === 'specialRTL';
            const tajweedRules = showTajweed ? analyzeWordTajweed(word.arabic, false) : [];
            const topTajweedColor = tajweedRules.length > 0 ? tajweedRules[0].color : undefined;

            return (
              <TouchableOpacity
                key={wIdx}
                activeOpacity={0.7}
                onPress={() => handleWordTap(item.ayah, wIdx, word)}
                style={[
                  styles.wordChip,
                  topTajweedColor && !isPulsing && !isWordReciting ? { borderBottomColor: topTajweedColor, borderBottomWidth: 2 } : null,
                  isPulsing && styles.wordChipPulsing,
                  isWordReciting && styles.wordChipReciting,
                ]}
              >
                <Text
                  style={[
                    styles.arabicWordText,
                    { fontSize },
                    isWordReciting && highlightMode !== 'letter' && styles.arabicWordTextReciting,
                    isPulsing && styles.arabicWordTextPulsing,
                  ]}
                >
                  {isWordReciting && highlightMode === 'letter'
                    ? renderConnectedArabicWordWithLetterHighlight(
                        normalizeDisplayArabic(word.arabic),
                        activeCharIdx >= 0 ? activeCharIdx : 0,
                        styles.arabicCharActive,
                        styles.arabicCharPassed
                      )
                    : normalizeDisplayArabic(word.arabic)}
                </Text>

                {showTransliteration && wordTranslit ? (
                  <Text
                    style={[
                      styles.translitText,
                      { fontSize: translitFontSize },
                      isRtlTranslit && styles.translitTextRTL,
                      isWordReciting && styles.translitTextReciting,
                    ]}
                    numberOfLines={1}
                  >
                    {wordTranslit}
                  </Text>
                ) : null}

                {showTranslation && word.translation ? (
                  <Text
                    style={[
                      styles.translationText,
                      isWordReciting && styles.translationTextReciting,
                    ]}
                    numberOfLines={1}
                  >
                    {word.translation}
                  </Text>
                ) : null}
              </TouchableOpacity>
            );
          })}
        </View>

        {/* Verse Translation Footer */}
        {verseTranslation ? (
          <View style={styles.verseTranslationBox}>
            <Text style={styles.verseTranslationText}>{verseTranslation}</Text>
          </View>
        ) : null}
      </View>
    );
  }, [
    surahNumber,
    currentVerseKey,
    isPlaying,
    activeWordIdx,
    activeCharIdx,
    highlightMode,
    pulsingWordKey,
    fontSize,
    translitFontSize,
    showTajweed,
    showTransliteration,
    transliterationMode,
    showTranslation,
    activeTranslation,
    onSeekAyah,
    onOpenTafsirForAyah,
    handleWordTap,
  ]);

  const swipeSurahRef = useRef(onSwipeSurah);
  swipeSurahRef.current = onSwipeSurah;
  const [swipeDirHint, setSwipeDirHint] = useState<'next' | 'prev' | null>(null);
  const [scrollLocked, setScrollLocked] = useState(false);
  const touchRef = useRef({
    active: false,
    startX: 0,
    startY: 0,
    lastX: 0,
    lastY: 0,
    startTime: 0,
    lockedHorizontal: false,
    lockedVertical: false,
  });

  const resetSwipeState = () => {
    touchRef.current.active = false;
    touchRef.current.lockedHorizontal = false;
    touchRef.current.lockedVertical = false;
    setSwipeDirHint(null);
    setScrollLocked(false);
  };

  const handleListTouchStart = (e: any) => {
    const t = e.nativeEvent;
    if (!t || (t.touches && t.touches.length > 1)) return;
    touchRef.current = {
      active: true,
      startX: t.pageX,
      startY: t.pageY,
      lastX: t.pageX,
      lastY: t.pageY,
      startTime: Date.now(),
      lockedHorizontal: false,
      lockedVertical: false,
    };
  };

  const handleListTouchMove = (e: any) => {
    const st = touchRef.current;
    if (!st.active) return;
    const t = e.nativeEvent;
    if (!t) return;
    st.lastX = t.pageX;
    st.lastY = t.pageY;
    const dx = t.pageX - st.startX;
    const dy = t.pageY - st.startY;
    const absX = Math.abs(dx);
    const absY = Math.abs(dy);

    if (!st.lockedHorizontal && !st.lockedVertical) {
      if (absX > 14 && absX > absY * 1.2) {
        st.lockedHorizontal = true;
        setScrollLocked(true);
      } else if (absY > 22 && absY > absX * 1.4) {
        st.lockedVertical = true;
        return;
      }
    }

    if (st.lockedHorizontal) {
      if (dx > 24) setSwipeDirHint('next');
      else if (dx < -24) setSwipeDirHint('prev');
      else setSwipeDirHint(null);
    }
  };

  const handleListTouchEnd = (e: any) => {
    const st = touchRef.current;
    if (!st.active) return;
    const t = e.nativeEvent;
    const endX = t && typeof t.pageX === 'number' ? t.pageX : st.lastX;
    const endY = t && typeof t.pageY === 'number' ? t.pageY : st.lastY;
    const dx = endX - st.startX;
    const dy = endY - st.startY;
    const dt = Math.max(1, Date.now() - st.startTime);
    const absX = Math.abs(dx);
    const absY = Math.abs(dy);
    const wasLockedH = st.lockedHorizontal;

    resetSwipeState();

    const handler = swipeSurahRef.current;
    if (!handler) return;
    const isIntentionalSwipe =
      (wasLockedH && absX > 38) ||
      (absX > 50 && absX > absY * 1.2) ||
      (absX > 30 && dt < 280 && absX > absY * 1.15);

    if (isIntentionalSwipe) {
      // Unified Arabic RTL swipe: Right (dx > 0) -> Next Surah (+1), Left (dx < 0) -> Previous Surah (-1)
      handler(dx > 0 ? 1 : -1);
    }
  };

  return (
    <View style={styles.container}>
      {swipeDirHint ? (
        <View style={styles.swipeOverlayPill} pointerEvents="none">
          <Text style={styles.swipeOverlayPillText}>
            {swipeDirHint === 'next' ? 'السورة التالية ◀' : '▶ السورة السابقة'}
          </Text>
        </View>
      ) : null}
      <FlatList
        ref={flatListRef}
        data={verses}
        keyExtractor={item => `${surahNumber}:${item.ayah}`}
        renderItem={renderVerseCard}
        extraData={`${activeWordIdx}_${activeCharIdx}_${highlightMode}_${currentVerseKey}_${isPlaying}_${pulsingWordKey}_${transliterationMode}_${activeTranslation}_${fontSize}_${translitFontSize}_${showTajweed}`}
        contentContainerStyle={styles.listContent}
        scrollEnabled={!scrollLocked}
        showsVerticalScrollIndicator={true}
        initialNumToRender={10}
        maxToRenderPerBatch={15}
        windowSize={11}
        removeClippedSubviews={false}
        onTouchStart={handleListTouchStart}
        onTouchMove={handleListTouchMove}
        onTouchEnd={handleListTouchEnd}
        onTouchCancel={resetSwipeState}
        onScrollToIndexFailed={info => {
          setTimeout(() => {
            flatListRef.current?.scrollToIndex({ index: info.index, animated: true, viewPosition: 0.15 });
          }, 100);
        }}
      />
    </View>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#030712',
  },
  swipeOverlayPill: {
    position: 'absolute',
    top: 16,
    alignSelf: 'center',
    zIndex: 50,
    backgroundColor: 'rgba(7, 13, 26, 0.92)',
    borderWidth: 1,
    borderColor: '#00ffaa',
    borderRadius: 18,
    paddingHorizontal: 14,
    paddingVertical: 6,
  },
  swipeOverlayPillText: {
    color: '#00ffaa',
    fontSize: 12,
    fontWeight: 'bold',
  },
  listContent: {
    padding: 14,
    paddingBottom: 120,
  },
  verseCard: {
    backgroundColor: 'rgba(15, 23, 42, 0.75)',
    borderRadius: 18,
    padding: 14,
    marginBottom: 14,
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.08)',
  },
  verseCardActive: {
    borderColor: '#00ffaa',
    backgroundColor: 'rgba(0, 255, 170, 0.06)',
    shadowColor: '#00ffaa',
    shadowOpacity: 0.2,
    shadowRadius: 10,
    elevation: 4,
  },
  verseHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 12,
    borderBottomWidth: 1,
    borderBottomColor: 'rgba(255, 255, 255, 0.06)',
    paddingBottom: 8,
  },
  headerBadgesGroup: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  ayahBadgeBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    backgroundColor: 'rgba(0, 255, 170, 0.15)',
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: 'rgba(0, 255, 170, 0.3)',
  },
  ayahBadgeText: {
    color: '#00ffaa',
    fontSize: 12,
    fontWeight: 'bold',
  },
  playIcon: {
    color: '#00ffaa',
    fontSize: 10,
    marginLeft: 2,
  },
  tafsirBadgeBtn: {
    backgroundColor: 'rgba(255, 255, 255, 0.06)',
    paddingHorizontal: 9,
    paddingVertical: 4,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.15)',
  },
  tafsirBadgeBtnHasIhya: {
    backgroundColor: 'rgba(251, 191, 36, 0.15)',
    borderColor: 'rgba(251, 191, 36, 0.5)',
  },
  tafsirBadgeText: {
    color: '#94a3b8',
    fontSize: 11,
    fontWeight: '600',
  },
  tafsirBadgeTextHasIhya: {
    color: '#fbbf24',
    fontWeight: 'bold',
  },
  hintContainer: {
    paddingHorizontal: 6,
  },
  hintText: {
    color: '#64748b',
    fontSize: 11,
  },
  wordsWrapContainer: {
    flexDirection: 'row-reverse',
    flexWrap: 'wrap',
    gap: 8,
    alignItems: 'flex-start',
    justifyContent: 'flex-start',
    paddingVertical: 6,
  },
  wordChip: {
    backgroundColor: 'rgba(30, 41, 59, 0.7)',
    borderRadius: 12,
    paddingHorizontal: 10,
    paddingVertical: 6,
    alignItems: 'center',
    borderWidth: 1.5,
    borderColor: 'rgba(255, 255, 255, 0.08)',
    minWidth: 54,
  },
  wordChipPulsing: {
    borderColor: '#fbbf24',
    backgroundColor: 'rgba(251, 191, 36, 0.25)',
    transform: [{ scale: 1.05 }],
  },
  wordChipReciting: {
    borderColor: '#00ffaa',
    backgroundColor: 'rgba(0, 255, 170, 0.22)',
    shadowColor: '#00ffaa',
    shadowOpacity: 0.6,
    shadowRadius: 10,
    transform: [{ scale: 1.04 }],
  },
  arabicWordText: {
    color: '#f8fafc',
    fontFamily: 'Amiri',
    textAlign: 'center',
  },
  arabicWordTextPulsing: {
    color: '#fbbf24',
    fontWeight: 'bold',
  },
  arabicWordTextReciting: {
    color: '#00ffaa',
    textShadowColor: 'rgba(0, 255, 170, 0.8)',
    textShadowRadius: 10,
  },
  arabicCharActive: {
    color: '#00ffaa',
    textShadowColor: 'rgba(0, 255, 170, 0.95)',
    textShadowRadius: 12,
  },
  arabicCharPassed: {
    color: '#6ee7b7',
    textShadowColor: 'rgba(0, 255, 170, 0.35)',
    textShadowRadius: 6,
  },
  translitText: {
    color: '#38bdf8',
    fontSize: 11,
    marginTop: 2,
    textAlign: 'center',
  },
  translitTextRTL: {
    writingDirection: 'rtl',
  },
  translitTextReciting: {
    color: '#67e8f9',
    fontWeight: 'bold',
  },
  translationText: {
    color: '#cbd5e1',
    fontSize: 11,
    marginTop: 1,
    textAlign: 'center',
  },
  translationTextReciting: {
    color: '#f1f5f9',
    fontWeight: '600',
  },
  verseTranslationBox: {
    marginTop: 10,
    paddingTop: 8,
    borderTopWidth: 1,
    borderTopColor: 'rgba(255, 255, 255, 0.05)',
  },
  verseTranslationText: {
    color: '#94a3b8',
    fontSize: 13,
    lineHeight: 18,
  },
});
