import React, { useState, useRef, useEffect } from 'react';
import {
  Modal,
  View,
  Text,
  ScrollView,
  TouchableOpacity,
  StyleSheet,
  SafeAreaView,
  Platform,
  StatusBar,
} from 'react-native';
import { Verse, TafsirEntry, TranslationId } from '../types/quran';

const TRANSLATION_LABELS: Record<TranslationId, string> = {
  sahih: 'Sahih International',
  haleem: 'Abdel Haleem',
  cleary: 'Thomas Cleary',
  rida: 'Muhammad Rida (DE)',
  kathir: 'Ibn Kathir',
  jalalayn: 'Al-Jalalayn',
};

function resolveVerseTranslation(verse: Verse, activeTranslation: TranslationId): string {
  switch (activeTranslation) {
    case 'haleem':
      return verse.haleemTranslation || verse.translation || '';
    case 'cleary':
      return verse.clearyTranslation || verse.translation || '';
    case 'rida':
      return verse.ridaGermanTranslation || verse.translation || '';
    case 'kathir':
      return verse.ibnKathirTranslation || verse.translation || '';
    case 'jalalayn':
      return verse.jalalaynTranslation || verse.translation || '';
    case 'sahih':
    default:
      return verse.translation || '';
  }
}

interface CoveringRangeRef {
  startAyah: number;
  endAyah: number;
  bookTitle?: string;
}

interface TafsirModalProps {
  visible: boolean;
  verse: Verse | null;
  totalAyahs?: number;
  tafsirEntries: TafsirEntry[];
  coveredByRanges?: CoveringRangeRef[];
  commentedAyahs?: number[];
  activeTranslation?: TranslationId;
  tafsirFontScale?: number;
  onChangeTafsirFontScale?: (scale: number) => void;
  isBookmarked?: boolean;
  onToggleBookmark?: () => void;
  onNavigateAyah?: (ayahNumber: number) => void;
  onNavigateSurahStep?: (delta: -1 | 1) => void;
  onOpenTranslationModal?: () => void;
  onClose: () => void;
}

export const TafsirModal: React.FC<TafsirModalProps> = ({
  visible,
  verse,
  totalAyahs = 7,
  tafsirEntries,
  coveredByRanges = [],
  commentedAyahs = [],
  activeTranslation = 'sahih',
  tafsirFontScale = 1.0,
  onChangeTafsirFontScale,
  isBookmarked = false,
  onToggleBookmark,
  onNavigateAyah,
  onNavigateSurahStep,
  onOpenTranslationModal,
  onClose,
}) => {
  const [expandedAnchors, setExpandedAnchors] = useState<{ [key: number]: boolean }>({});
  const [swipeDirHint, setSwipeDirHint] = useState<'next' | 'prev' | null>(null);
  const [scrollLocked, setScrollLocked] = useState(false);
  const [localFontScale, setLocalFontScale] = useState<number>(tafsirFontScale);
  const scrollViewRef = useRef<ScrollView>(null);

  useEffect(() => {
    if (typeof tafsirFontScale === 'number' && !Number.isNaN(tafsirFontScale)) {
      setLocalFontScale(tafsirFontScale);
    }
  }, [tafsirFontScale]);

  const MIN_TAFSIR_SCALE = 0.8;
  const MAX_TAFSIR_SCALE = 1.8;
  const fontScale = Math.min(MAX_TAFSIR_SCALE, Math.max(MIN_TAFSIR_SCALE, localFontScale || 1.0));

  const updateFontScale = (next: number) => {
    const clamped = Math.min(MAX_TAFSIR_SCALE, Math.max(MIN_TAFSIR_SCALE, Math.round(next * 10) / 10));
    setLocalFontScale(clamped);
    if (onChangeTafsirFontScale) {
      onChangeTafsirFontScale(clamped);
    }
  };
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

  useEffect(() => {
    setExpandedAnchors({});
    scrollViewRef.current?.scrollTo({ y: 0, animated: false });
  }, [verse?.surah, verse?.ayah]);

  const navStateRef = useRef({ verse, totalAyahs, onNavigateAyah, onNavigateSurahStep });
  navStateRef.current = { verse, totalAyahs, onNavigateAyah, onNavigateSurahStep };

  const resetTouchDrag = () => {
    touchRef.current.active = false;
    touchRef.current.lockedHorizontal = false;
    touchRef.current.lockedVertical = false;
    setSwipeDirHint(null);
    setScrollLocked(false);
  };

  const handleDirectTouchStart = (e: any) => {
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

  const handleDirectTouchMove = (e: any) => {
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
      if (absX > 12 && absX > absY * 1.15) {
        st.lockedHorizontal = true;
        setScrollLocked(true);
      } else if (absY > 22 && absY > absX * 1.4) {
        st.lockedVertical = true;
        return;
      }
    }

    if (st.lockedHorizontal) {
      if (dx > 22) {
        setSwipeDirHint('next');
      } else if (dx < -22) {
        setSwipeDirHint('prev');
      } else {
        setSwipeDirHint(null);
      }
    }
  };

  const handleDirectTouchEnd = (e: any) => {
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

    resetTouchDrag();

    const isIntentionalSwipe =
      (wasLockedH && absX > 36) ||
      (absX > 48 && absX > absY * 1.15) ||
      (absX > 28 && dt < 280 && absX > absY * 1.1);

    if (!isIntentionalSwipe) return;

    const { verse: curVerse, totalAyahs: maxAyahs, onNavigateAyah: navigate, onNavigateSurahStep: stepSurah } =
      navStateRef.current;
    if (!curVerse) return;

    // Unified Arabic RTL swipe: Right (dx > 0) -> Next Ayah/Page, Left (dx < 0) -> Previous Ayah/Page
    if (dx > 0) {
      if (navigate && curVerse.ayah < maxAyahs) {
        navigate(curVerse.ayah + 1);
      } else if (stepSurah) {
        stepSurah(1);
      }
    } else if (dx < 0) {
      if (navigate && curVerse.ayah > 1) {
        navigate(curVerse.ayah - 1);
      } else if (stepSurah) {
        stepSurah(-1);
      }
    }
  };

  if (!verse) return null;

  const activeTranslationText = resolveVerseTranslation(verse, activeTranslation);
  const activeTranslationLabel = TRANSLATION_LABELS[activeTranslation] || TRANSLATION_LABELS.sahih;
  const sortedCommented = commentedAyahs.length > 0 ? [...commentedAyahs].sort((a, b) => a - b) : [];
  const prevCommentedAyah = sortedCommented.filter(a => a < verse.ayah).pop();
  const nextCommentedAyah = sortedCommented.find(a => a > verse.ayah);

  const toggleAnchor = (idx: number) => {
    setExpandedAnchors(prev => ({ ...prev, [idx]: !prev[idx] }));
  };

  return (
    <Modal visible={visible} animationType="slide" transparent={false} onRequestClose={onClose}>
      <SafeAreaView style={styles.safeArea}>
        {/* Header Bar */}
        <View style={styles.header}>
          <TouchableOpacity onPress={onClose} style={styles.closeButton}>
            <Text style={styles.closeButtonText}>إغلاق ✕</Text>
          </TouchableOpacity>
          <View style={styles.headerTitleContainer}>
            <Text style={styles.headerTitle} numberOfLines={1} ellipsizeMode="tail">تفسير إحياء علوم الدين وجواهر القرآن</Text>
            <Text style={styles.headerSubtitle} numberOfLines={1} ellipsizeMode="tail">طبعة روت فورمر 17.12 — معجم العين ولسان العرب</Text>
          </View>
          <View style={{ width: 2 }} />
        </View>

        {/* Compact Pinned Tafsir Text Size Bar */}
        <View style={styles.fontToolbar}>
          <Text style={styles.fontToolbarLabel}>حجم النص • Text Size</Text>
          <View style={styles.fontToolbarControls}>
            <TouchableOpacity
              onPress={() => updateFontScale(fontScale - 0.1)}
              disabled={fontScale <= MIN_TAFSIR_SCALE}
              style={[styles.fontStepBtn, fontScale <= MIN_TAFSIR_SCALE && styles.fontStepBtnDisabled]}
              activeOpacity={0.75}
            >
              <Text style={styles.fontStepBtnText}>A−</Text>
            </TouchableOpacity>
            <TouchableOpacity
              onPress={() => updateFontScale(1.0)}
              style={styles.fontResetPill}
              activeOpacity={0.75}
            >
              <Text style={styles.fontResetPillText}>{Math.round(fontScale * 100)}%</Text>
            </TouchableOpacity>
            <TouchableOpacity
              onPress={() => updateFontScale(fontScale + 0.1)}
              disabled={fontScale >= MAX_TAFSIR_SCALE}
              style={[styles.fontStepBtn, fontScale >= MAX_TAFSIR_SCALE && styles.fontStepBtnDisabled]}
              activeOpacity={0.75}
            >
              <Text style={styles.fontStepBtnText}>A+</Text>
            </TouchableOpacity>
          </View>
        </View>

        <View style={{ flex: 1 }}>
          {swipeDirHint ? (
            <View style={styles.swipeOverlayPill} pointerEvents="none">
              <Text style={styles.swipeOverlayPillText}>
                {swipeDirHint === 'next' ? 'الآية التالية ◀' : '▶ الآية السابقة'}
              </Text>
            </View>
          ) : null}
          <ScrollView
            ref={scrollViewRef}
            style={styles.contentScroll}
            contentContainerStyle={{ flexGrow: 1 }}
            scrollEnabled={!scrollLocked}
            showsVerticalScrollIndicator={false}
            onTouchStart={handleDirectTouchStart}
            onTouchMove={handleDirectTouchMove}
            onTouchEnd={handleDirectTouchEnd}
            onTouchCancel={resetTouchDrag}
          >
          {/* Verse Card */}
          <View style={styles.verseCard}>
            <View style={styles.verseNavRow}>
              <TouchableOpacity
                disabled={!onNavigateAyah || verse.ayah <= 1}
                onPress={() => onNavigateAyah && verse.ayah > 1 && onNavigateAyah(verse.ayah - 1)}
                style={[styles.navAyahBtn, (!onNavigateAyah || verse.ayah <= 1) && styles.navAyahBtnDisabled]}
              >
                <Text style={styles.navAyahBtnText}>◀ الآية السابقة</Text>
              </TouchableOpacity>

              <View style={styles.refBadge}>
                <Text style={styles.refBadgeText}>
                  سورة {verse.surah} : آية {verse.ayah}
                </Text>
              </View>

              {onToggleBookmark ? (
                <TouchableOpacity
                  onPress={onToggleBookmark}
                  style={[styles.bookmarkBtn, isBookmarked && styles.bookmarkBtnActive]}
                  activeOpacity={0.75}
                >
                  <Text style={[styles.bookmarkBtnText, isBookmarked && styles.bookmarkBtnTextActive]}>
                    {isBookmarked ? '★' : '☆'}
                  </Text>
                </TouchableOpacity>
              ) : null}

              <TouchableOpacity
                disabled={!onNavigateAyah || verse.ayah >= totalAyahs}
                onPress={() => onNavigateAyah && verse.ayah < totalAyahs && onNavigateAyah(verse.ayah + 1)}
                style={[styles.navAyahBtn, (!onNavigateAyah || verse.ayah >= totalAyahs) && styles.navAyahBtnDisabled]}
              >
                <Text style={styles.navAyahBtnText}>الآية التالية ▶</Text>
              </TouchableOpacity>
            </View>
            {onNavigateAyah ? (
              <Text style={styles.swipeHintText}>اسحب يميناً للآية التالية • يساراً للآية السابقة</Text>
            ) : null}
            <Text
              style={[
                styles.arabicVerseText,
                { fontSize: Math.round(22 * fontScale), lineHeight: Math.round(38 * fontScale) },
              ]}
            >
              {verse.text.replace(/\u065E/g, '\u064C').replace(/\u06D2/g, '\u0649')}
            </Text>
            {activeTranslationText ? (
              <View style={styles.translationBlock}>
                <TouchableOpacity
                  style={styles.translationBadge}
                  onPress={() => onOpenTranslationModal && onOpenTranslationModal()}
                  disabled={!onOpenTranslationModal}
                  activeOpacity={0.75}
                >
                  <Text style={styles.translationBadgeText}>
                    {activeTranslationLabel}{onOpenTranslationModal ? ' ▾' : ''}
                  </Text>
                </TouchableOpacity>
                <Text
                  style={[
                    styles.englishVerseText,
                    { fontSize: Math.round(14 * fontScale), lineHeight: Math.round(22 * fontScale) },
                  ]}
                >
                  {activeTranslationText}
                </Text>
              </View>
            ) : null}
          </View>

          {/* Commentary Heading */}
          <View style={styles.commentaryHeadingRow}>
            <Text style={styles.sectionTitle} numberOfLines={1} ellipsizeMode="tail">✦ درر وحِكَم الإمام أبي حامد الغزالي</Text>
            <Text style={styles.editionTag}>v10 • Lexica RAG</Text>
          </View>

          {/* Commentary Items */}
          {tafsirEntries && tafsirEntries.length > 0 ? (
            <>
              {tafsirEntries.map((t, idx) => (
                <View key={idx} style={styles.tafsirCard}>
                  {/* Consecutive Multi-Ayah Range Banner */}
                  {t.is_consecutive_range && t.range_label_ar ? (
                    <View style={styles.rangeBanner}>
                      <Text style={styles.rangeBannerText}>
                        ✦ {t.range_label_ar}
                        {t.range_label_en ? `  •  ${t.range_label_en}` : ''}
                      </Text>
                    </View>
                  ) : null}

                  {/* Meta Badges */}
                  <View style={styles.badgesRow}>
                    {t.badge && (
                      <View style={styles.topicBadge}>
                        <Text style={styles.topicBadgeText}>{t.badge}</Text>
                      </View>
                    )}
                    <View style={styles.bookBadge}>
                      <Text style={styles.bookBadgeText}>
                        {(t.book_title && t.book_title.startsWith('كتاب')) ? t.book_title : `كتاب ${t.book_title || "إحياء علوم الدين"}`}
                      </Text>
                    </View>
                    {t.section_index && (
                      <View style={styles.sectionBadge}>
                        <Text style={styles.sectionBadgeText}>
                          باب #{t.section_index}
                        </Text>
                      </View>
                    )}
                  </View>

                  {t.section_title_en ? (
                    <Text
                      style={[
                        styles.sectionNameText,
                        { fontSize: Math.round(13 * fontScale), lineHeight: Math.round(20 * fontScale) },
                      ]}
                    >
                      {t.section_title_en}
                    </Text>
                  ) : null}

                  {t.topic && (
                    <Text
                      style={[
                        styles.topicText,
                        { fontSize: Math.round(12 * fontScale), lineHeight: Math.round(18 * fontScale) },
                      ]}
                    >
                      {t.topic}
                    </Text>
                  )}

                  {/* Arabic Commentary */}
                  {t.arabic && (
                    <>
                      <Text
                        style={[
                          styles.tafsirArabic,
                          { fontSize: Math.round(20 * fontScale), lineHeight: Math.round(36 * fontScale) },
                        ]}
                      >
                        {t.arabic}
                      </Text>
                      <View style={styles.dividerRow}>
                        <Text style={styles.dividerDots}>◆ ❖ ◆</Text>
                      </View>
                    </>
                  )}

                  {/* English Commentary */}
                  {t.english && (
                    <Text
                      style={[
                        styles.tafsirEnglish,
                        { fontSize: Math.round(15 * fontScale), lineHeight: Math.round(26 * fontScale) },
                      ]}
                    >
                      {t.english}
                    </Text>
                  )}

                  {/* Epistemic Anchors (Kitab al-Ayn & Lisan al-Arab) */}
                  {t.anchors ? (
                    <View style={styles.anchorsContainer}>
                      <TouchableOpacity
                        onPress={() => toggleAnchor(idx)}
                        style={styles.anchorsToggleBtn}
                      >
                        <Text style={styles.anchorsToggleTitle}>
                          معجم الجذور والدلائل اللغوية (العين ولسان العرب)
                        </Text>
                        <Text style={styles.anchorsToggleIcon}>
                          {expandedAnchors[idx] ? '▲ طي' : '▼ تفصيل'}
                        </Text>
                      </TouchableOpacity>
                      {expandedAnchors[idx] ? (
                        <View style={styles.anchorsContent}>
                          <Text
                            style={[
                              styles.anchorsText,
                              { fontSize: Math.round(12 * fontScale), lineHeight: Math.round(20 * fontScale) },
                            ]}
                          >
                            {t.anchors}
                          </Text>
                        </View>
                      ) : null}
                    </View>
                  ) : null}
                </View>
              ))}

              {/* Compact non-repeating pointer if also covered inside a prior multi-ayah passage */}
              {coveredByRanges && coveredByRanges.length > 0 && onNavigateAyah ? (
                <View style={styles.coveredRefBox}>
                  <Text style={styles.coveredRefLabel}>
                    ↪ هذه الآية مشمولة أيضاً في التفسير المتصل السابق:
                  </Text>
                  <View style={styles.coveredRefBtnsRow}>
                    {coveredByRanges.map((cr, cIdx) => (
                      <TouchableOpacity
                        key={`${cr.startAyah}-${cr.endAyah}-${cIdx}`}
                        style={styles.coveredRefBtn}
                        onPress={() => onNavigateAyah(cr.startAyah)}
                        activeOpacity={0.75}
                      >
                        <Text style={styles.coveredRefBtnText}>
                          ✦ الآيات {cr.startAyah} – {cr.endAyah} (آية {cr.startAyah})
                        </Text>
                      </TouchableOpacity>
                    ))}
                  </View>
                </View>
              ) : null}
            </>
          ) : coveredByRanges && coveredByRanges.length > 0 ? (
            <View style={styles.emptyContainer}>
              <Text style={styles.coveredTitleText}>
                ✦ هذه الآية مشمولة ضمن التفسير المتصل في الآية السابقة دون تكرار
              </Text>
              <Text style={styles.coveredSubText}>
                Covered in the continuous multi-ayah commentary above (not repeated here).
              </Text>
              {onNavigateAyah ? (
                <View style={styles.coveredRefBtnsRow}>
                  {coveredByRanges.map((cr, cIdx) => (
                    <TouchableOpacity
                      key={`${cr.startAyah}-${cr.endAyah}-${cIdx}`}
                      style={styles.coveredPrimaryBtn}
                      onPress={() => onNavigateAyah(cr.startAyah)}
                      activeOpacity={0.75}
                    >
                      <Text style={styles.coveredPrimaryBtnText}>
                        عرض تفسير الآيات {cr.startAyah} – {cr.endAyah} (آية {cr.startAyah})
                      </Text>
                    </TouchableOpacity>
                  ))}
                </View>
              ) : null}
              {onNavigateAyah && (prevCommentedAyah || nextCommentedAyah) ? (
                <View style={styles.jumpCommentedRow}>
                  {prevCommentedAyah ? (
                    <TouchableOpacity
                      style={styles.jumpCommentedBtn}
                      onPress={() => onNavigateAyah(prevCommentedAyah)}
                      activeOpacity={0.75}
                    >
                      <Text style={styles.jumpCommentedText}>
                        ⏮ السابقة بتفسير (آية {prevCommentedAyah})
                      </Text>
                    </TouchableOpacity>
                  ) : null}
                  {nextCommentedAyah ? (
                    <TouchableOpacity
                      style={styles.jumpCommentedBtn}
                      onPress={() => onNavigateAyah(nextCommentedAyah)}
                      activeOpacity={0.75}
                    >
                      <Text style={styles.jumpCommentedText}>
                        التالية بتفسير الإحياء (آية {nextCommentedAyah}) ⏭
                      </Text>
                    </TouchableOpacity>
                  ) : null}
                </View>
              ) : null}
            </View>
          ) : (
            <View style={styles.emptyContainer}>
              <Text style={styles.emptyText}>
                لم يرد نص مباشر لهذه الآية في كتاب إحياء علوم الدين.
              </Text>
              {onNavigateAyah && (prevCommentedAyah || nextCommentedAyah) ? (
                <View style={styles.jumpCommentedRow}>
                  {prevCommentedAyah ? (
                    <TouchableOpacity
                      style={styles.jumpCommentedBtn}
                      onPress={() => onNavigateAyah(prevCommentedAyah)}
                      activeOpacity={0.75}
                    >
                      <Text style={styles.jumpCommentedText}>
                        ⏮ السابقة بتفسير (آية {prevCommentedAyah})
                      </Text>
                    </TouchableOpacity>
                  ) : null}
                  {nextCommentedAyah ? (
                    <TouchableOpacity
                      style={styles.jumpCommentedBtn}
                      onPress={() => onNavigateAyah(nextCommentedAyah)}
                      activeOpacity={0.75}
                    >
                      <Text style={styles.jumpCommentedText}>
                        التالية بتفسير الإحياء (آية {nextCommentedAyah}) ⏭
                      </Text>
                    </TouchableOpacity>
                  ) : null}
                </View>
              ) : null}
            </View>
          )}

          <View style={{ height: 60 }} />
        </ScrollView>
        </View>
      </SafeAreaView>
    </Modal>
  );
};

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: '#030712',
    paddingTop: Platform.OS === 'android' ? StatusBar.currentHeight || 24 : 0,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 10,
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: 'rgba(255, 255, 255, 0.1)',
  },
  fontToolbar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 10,
    paddingVertical: 6,
    backgroundColor: 'rgba(15, 23, 42, 0.88)',
    borderBottomWidth: 1,
    borderBottomColor: 'rgba(0, 255, 170, 0.16)',
  },
  fontToolbarLabel: {
    color: '#94a3b8',
    fontSize: 11,
    fontWeight: '600',
  },
  fontToolbarControls: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  fontStepBtn: {
    backgroundColor: 'rgba(0, 255, 170, 0.14)',
    borderWidth: 1,
    borderColor: 'rgba(0, 255, 170, 0.45)',
    borderRadius: 7,
    paddingHorizontal: 10,
    paddingVertical: 3,
    minWidth: 38,
    alignItems: 'center',
  },
  fontStepBtnDisabled: {
    opacity: 0.35,
  },
  fontStepBtnText: {
    color: '#00ffaa',
    fontSize: 12,
    fontWeight: 'bold',
  },
  fontResetPill: {
    backgroundColor: 'rgba(255, 255, 255, 0.08)',
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.18)',
    borderRadius: 7,
    paddingHorizontal: 8,
    paddingVertical: 3,
    minWidth: 48,
    alignItems: 'center',
  },
  fontResetPillText: {
    color: '#f8fafc',
    fontSize: 11,
    fontWeight: '700',
  },
  headerTitleContainer: {
    flex: 1,
    alignItems: 'center',
    paddingHorizontal: 8,
  },
  closeButton: {
    padding: 8,
    borderRadius: 8,
    backgroundColor: 'rgba(255, 255, 255, 0.08)',
  },
  closeButtonText: {
    color: '#00ffaa',
    fontWeight: 'bold',
    fontSize: 13,
  },
  headerTitle: {
    color: '#f8fafc',
    fontSize: 14,
    fontWeight: 'bold',
    textAlign: 'center',
  },
  headerSubtitle: {
    color: '#00ffaa',
    fontSize: 10,
    fontWeight: '600',
    marginTop: 2,
    letterSpacing: 0.5,
  },
  contentScroll: {
    flex: 1,
    paddingHorizontal: 5,
    paddingTop: 8,
  },
  verseCard: {
    backgroundColor: 'rgba(15, 23, 42, 0.8)',
    borderRadius: 12,
    paddingHorizontal: 10,
    paddingVertical: 12,
    borderWidth: 1,
    borderColor: 'rgba(0, 255, 170, 0.2)',
    marginBottom: 12,
  },
  verseNavRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: 12,
  },
  navAyahBtn: {
    backgroundColor: 'rgba(255, 255, 255, 0.08)',
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.15)',
  },
  navAyahBtnDisabled: {
    opacity: 0.35,
  },
  navAyahBtnText: {
    color: '#cbd5e1',
    fontSize: 11,
    fontWeight: 'bold',
  },
  refBadge: {
    backgroundColor: 'rgba(0, 255, 170, 0.15)',
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#00ffaa',
  },
  refBadgeText: {
    color: '#00ffaa',
    fontSize: 11,
    fontWeight: 'bold',
  },
  bookmarkBtn: {
    backgroundColor: 'rgba(255, 255, 255, 0.08)',
    paddingHorizontal: 9,
    paddingVertical: 4,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.15)',
  },
  bookmarkBtnActive: {
    backgroundColor: 'rgba(251, 191, 36, 0.2)',
    borderColor: '#fbbf24',
  },
  bookmarkBtnText: {
    color: '#94a3b8',
    fontSize: 14,
    fontWeight: 'bold',
  },
  bookmarkBtnTextActive: {
    color: '#fbbf24',
  },
  arabicVerseText: {
    color: '#f8fafc',
    fontSize: 22,
    lineHeight: 38,
    textAlign: 'right',
    fontFamily: 'Amiri',
    marginBottom: 8,
  },
  swipeHintText: {
    color: '#64748b',
    fontSize: 10,
    textAlign: 'center',
    marginBottom: 8,
  },
  translationBlock: {
    marginTop: 6,
    paddingTop: 10,
    borderTopWidth: 1,
    borderTopColor: 'rgba(255, 255, 255, 0.08)',
  },
  translationBadge: {
    alignSelf: 'flex-start',
    backgroundColor: 'rgba(56, 189, 248, 0.14)',
    borderWidth: 1,
    borderColor: 'rgba(56, 189, 248, 0.35)',
    borderRadius: 6,
    paddingHorizontal: 8,
    paddingVertical: 2,
    marginBottom: 6,
  },
  translationBadgeText: {
    color: '#38bdf8',
    fontSize: 10,
    fontWeight: '700',
    letterSpacing: 0.4,
  },
  englishVerseText: {
    color: '#cbd5e1',
    fontSize: 14,
    lineHeight: 22,
  },
  commentaryHeadingRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 8,
    paddingHorizontal: 4,
    marginVertical: 8,
  },
  sectionTitle: {
    flex: 1,
    flexShrink: 1,
    color: '#fbbf24',
    fontSize: 13,
    fontWeight: 'bold',
    letterSpacing: 0.3,
  },
  editionTag: {
    flexShrink: 0,
    color: '#38bdf8',
    fontSize: 10,
    fontWeight: 'bold',
    backgroundColor: 'rgba(56, 189, 248, 0.1)',
    paddingHorizontal: 6,
    paddingVertical: 2,
    borderRadius: 6,
    borderWidth: 1,
    borderColor: 'rgba(56, 189, 248, 0.3)',
  },
  tafsirCard: {
    backgroundColor: 'rgba(15, 23, 42, 0.95)',
    borderRadius: 12,
    paddingHorizontal: 10,
    paddingVertical: 12,
    borderWidth: 1,
    borderColor: 'rgba(251, 191, 36, 0.3)',
    marginBottom: 12,
  },
  badgesRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
    marginBottom: 8,
  },
  topicBadge: {
    backgroundColor: 'rgba(147, 51, 234, 0.2)',
    borderColor: 'rgba(147, 51, 234, 0.4)',
    borderWidth: 1,
    borderRadius: 8,
    paddingHorizontal: 8,
    paddingVertical: 3,
  },
  topicBadgeText: {
    color: '#c084fc',
    fontSize: 11,
    fontWeight: 'bold',
  },
  bookBadge: {
    backgroundColor: 'rgba(251, 191, 36, 0.15)',
    borderColor: '#fbbf24',
    borderWidth: 1,
    borderRadius: 8,
    paddingHorizontal: 8,
    paddingVertical: 3,
  },
  bookBadgeText: {
    color: '#fbbf24',
    fontSize: 11,
    fontWeight: 'bold',
  },
  sectionBadge: {
    backgroundColor: 'rgba(34, 197, 94, 0.15)',
    borderColor: 'rgba(34, 197, 94, 0.4)',
    borderWidth: 1,
    borderRadius: 8,
    paddingHorizontal: 8,
    paddingVertical: 3,
  },
  sectionBadgeText: {
    color: '#4ade80',
    fontSize: 11,
    fontWeight: 'bold',
  },
  sectionNameText: {
    color: '#38bdf8',
    fontSize: 13,
    fontWeight: '600',
    marginBottom: 6,
  },
  topicText: {
    color: '#94a3b8',
    fontSize: 12,
    fontStyle: 'italic',
    marginBottom: 12,
  },
  tafsirArabic: {
    color: '#e2e8f0',
    fontSize: 20,
    lineHeight: 36,
    textAlign: 'justify',
  },
  dividerRow: {
    alignItems: 'center',
    marginVertical: 12,
  },
  dividerDots: {
    color: '#fbbf24',
    fontSize: 10,
    opacity: 0.6,
  },
  tafsirEnglish: {
    color: '#cbd5e1',
    fontSize: 15,
    lineHeight: 26,
    textAlign: 'justify',
  },
  anchorsContainer: {
    marginTop: 14,
    backgroundColor: 'rgba(2, 44, 34, 0.4)',
    borderRadius: 10,
    borderWidth: 1,
    borderColor: 'rgba(0, 255, 170, 0.3)',
    overflow: 'hidden',
  },
  anchorsToggleBtn: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: 8,
    paddingHorizontal: 12,
    paddingVertical: 10,
    backgroundColor: 'rgba(0, 255, 170, 0.08)',
  },
  anchorsToggleTitle: {
    flex: 1,
    flexShrink: 1,
    textAlign: 'right',
    color: '#00ffaa',
    fontSize: 12,
    fontWeight: 'bold',
  },
  anchorsToggleIcon: {
    flexShrink: 0,
    color: '#00ffaa',
    fontSize: 11,
    fontWeight: 'bold',
  },
  anchorsContent: {
    padding: 10,
    backgroundColor: 'rgba(3, 7, 18, 0.6)',
  },
  anchorsText: {
    color: '#6ee7b7',
    fontSize: 12,
    lineHeight: 20,
    fontFamily: 'monospace',
  },
  emptyContainer: {
    padding: 30,
    alignItems: 'center',
  },
  emptyText: {
    color: '#64748b',
    fontSize: 14,
    fontStyle: 'italic',
    textAlign: 'center',
  },
  coveredTitleText: {
    color: '#34d399',
    fontSize: 14,
    fontWeight: '700',
    textAlign: 'center',
    lineHeight: 22,
  },
  coveredSubText: {
    color: '#94a3b8',
    fontSize: 12,
    textAlign: 'center',
    marginTop: 6,
    marginBottom: 14,
  },
  coveredRefBox: {
    backgroundColor: 'rgba(15, 23, 42, 0.72)',
    borderRadius: 12,
    borderWidth: 1,
    borderColor: 'rgba(0, 255, 170, 0.22)',
    padding: 12,
    marginTop: 4,
    marginBottom: 14,
  },
  coveredRefLabel: {
    color: '#94a3b8',
    fontSize: 12,
    textAlign: 'right',
    marginBottom: 8,
  },
  coveredRefBtnsRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'center',
    gap: 8,
  },
  coveredRefBtn: {
    backgroundColor: 'rgba(0, 255, 170, 0.1)',
    borderWidth: 1,
    borderColor: 'rgba(0, 255, 170, 0.35)',
    borderRadius: 10,
    paddingHorizontal: 10,
    paddingVertical: 6,
  },
  coveredRefBtnText: {
    color: '#34d399',
    fontSize: 12,
    fontWeight: '600',
  },
  coveredPrimaryBtn: {
    backgroundColor: 'rgba(0, 255, 170, 0.16)',
    borderWidth: 1,
    borderColor: '#00ffaa',
    borderRadius: 10,
    paddingHorizontal: 14,
    paddingVertical: 9,
  },
  coveredPrimaryBtnText: {
    color: '#00ffaa',
    fontSize: 13,
    fontWeight: '700',
  },
  rangeBanner: {
    backgroundColor: 'rgba(0, 255, 170, 0.12)',
    borderColor: 'rgba(0, 255, 170, 0.4)',
    borderWidth: 1,
    borderRadius: 10,
    paddingHorizontal: 10,
    paddingVertical: 6,
    marginBottom: 10,
  },
  rangeBannerText: {
    color: '#34d399',
    fontSize: 12,
    fontWeight: '700',
    textAlign: 'center',
  },
  jumpCommentedRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'center',
    gap: 10,
    marginTop: 18,
  },
  jumpCommentedBtn: {
    backgroundColor: 'rgba(0, 255, 170, 0.14)',
    borderWidth: 1,
    borderColor: 'rgba(0, 255, 170, 0.45)',
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 8,
  },
  jumpCommentedText: {
    color: '#00ffaa',
    fontSize: 12,
    fontWeight: '700',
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
});
