import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  StyleSheet,
  View,
  Text,
  TouchableOpacity,
  StatusBar,
  Platform,
} from 'react-native';
import * as FileSystem from 'expo-file-system/legacy';
import { QuranDataProvider } from './src/services/quranDataProvider';
import { useQuranAudio, RECITERS } from './src/hooks/useQuranAudio';
import { NativeMushafWebView, FingerTracePayload } from './components/NativeMushafWebView';
import { WordStudyView } from './src/components/WordStudyView';
import { AudioPlayerControls } from './src/components/AudioPlayerControls';
import { SurahPickerModal } from './src/components/SurahPickerModal';
import { SettingsModal } from './src/components/SettingsModal';
import { TafsirModal } from './src/components/TafsirModal';
import { WordLearnHUD } from './src/components/WordLearnHUD';
import { AudioDownloadModal } from './src/components/AudioDownloadModal';
import { TranslationSelectorModal } from './src/components/TranslationSelectorModal';
import { SearchModal } from './src/components/SearchModal';
import {
  fingerFollowService,
  FingerAudioStateEvent,
} from './src/services/fingerFollowService';
import {
  playLetterPhoneticAudio,
  playIsolatedWordAudio,
  stopIsolatedWordAudio,
} from './src/utils/audioPhonetics';
import {
  SurahMetadata,
  Verse,
  Word,
  TafsirEntry,
  AppSettings,
  LetterTimingEntry,
  TranslationId,
  TransliterationMode,
  BookmarkEntry,
} from './src/types/quran';

const ANDROID_STATUS_BAR_HEIGHT = Platform.OS === 'android' ? (StatusBar.currentHeight || 24) : 0;

export default function App() {
  const [selectedSurah, setSelectedSurah] = useState<number>(1);
  const [selectedAyah, setSelectedAyah] = useState<number>(1);
  const [verses, setVerses] = useState<Verse[]>([]);
  const [wordTimingMap, setWordTimingMap] = useState<{ [key: string]: any[] }>({});
  const [letterTimingMap, setLetterTimingMap] = useState<{ [key: string]: LetterTimingEntry[] }>({});
  const [viewMode, setViewMode] = useState<'mushaf' | 'study'>('mushaf');
  const [fingerFollowMode, setFingerFollowMode] = useState<boolean>(false);
  const [fingerAudioState, setFingerAudioState] = useState<FingerAudioStateEvent | null>(null);
  const [fingerActiveWord, setFingerActiveWord] = useState<string>('');
  const [fingerActiveWordEn, setFingerActiveWordEn] = useState<string>('');
  const [bookmarks, setBookmarks] = useState<BookmarkEntry[]>([]);
  const prefsLoadedRef = useRef<boolean>(false);

  // App Settings State
  const [settings, setSettings] = useState<AppSettings>({
    theme: 'dark',
    reciter: 'abdulbasit',
    fontSize: 24,
    translitFontSize: 13,
    tafsirFontScale: 1.0,
    showTajweed: true,
    showTransliteration: true,
    transliterationMode: 'specialRTL',
    showTranslation: true,
    activeTranslation: 'haleem',
    autoScroll: true,
    repeatMode: 'none',
    highlightMode: 'letter',
  });

  // Load persisted user preferences on startup
  useEffect(() => {
    async function loadSavedPreferences() {
      try {
        if (!FileSystem.documentDirectory) {
          prefsLoadedRef.current = true;
          return;
        }
        const prefsPath = `${FileSystem.documentDirectory}ihya_user_settings.json`;
        const info = await FileSystem.getInfoAsync(prefsPath);
        if (info.exists) {
          const raw = await FileSystem.readAsStringAsync(prefsPath);
          const parsed = JSON.parse(raw);
          if (parsed.settings && typeof parsed.settings === 'object') {
            setSettings(prev => ({ ...prev, ...parsed.settings }));
          }
          if (typeof parsed.selectedSurah === 'number' && parsed.selectedSurah >= 1 && parsed.selectedSurah <= 114) {
            setSelectedSurah(parsed.selectedSurah);
          }
          if (typeof parsed.selectedAyah === 'number' && parsed.selectedAyah >= 1) {
            setSelectedAyah(parsed.selectedAyah);
          }
          if (parsed.viewMode === 'mushaf' || parsed.viewMode === 'study') {
            setViewMode(parsed.viewMode);
          }
          if (Array.isArray(parsed.bookmarks)) {
            setBookmarks(parsed.bookmarks);
          }
        }
      } catch {
        // Fallback to defaults on first run
      } finally {
        prefsLoadedRef.current = true;
      }
    }
    loadSavedPreferences();
  }, []);

  // Persist user preferences when settings, selectedSurah, selectedAyah, viewMode, or bookmarks change
  useEffect(() => {
    if (!prefsLoadedRef.current || !FileSystem.documentDirectory) return;
    const prefsPath = `${FileSystem.documentDirectory}ihya_user_settings.json`;
    FileSystem.writeAsStringAsync(
      prefsPath,
      JSON.stringify({ settings, selectedSurah, selectedAyah, viewMode, bookmarks })
    ).catch(() => {});
  }, [settings, selectedSurah, selectedAyah, viewMode, bookmarks]);

  // Modals Visibility State
  const [surahPickerVisible, setSurahPickerVisible] = useState(false);
  const [surahPickerInitialTab, setSurahPickerInitialTab] = useState<'surahs' | 'bookmarks'>('surahs');
  const [settingsVisible, setSettingsVisible] = useState(false);
  const [tafsirVisible, setTafsirVisible] = useState(false);
  const [downloadModalVisible, setDownloadModalVisible] = useState(false);
  const [translationModalVisible, setTranslationModalVisible] = useState(false);
  const [searchVisible, setSearchVisible] = useState(false);

  // Active Tafsir Data
  const [tafsirVerse, setTafsirVerse] = useState<Verse | null>(null);
  const [tafsirEntries, setTafsirEntries] = useState<TafsirEntry[]>([]);
  const [tafsirCoveredByRanges, setTafsirCoveredByRanges] = useState<Array<{ startAyah: number; endAyah: number; bookTitle?: string }>>([]);

  // Letter/Word Decomposition HUD State
  const [activeWordHUD, setActiveWordHUD] = useState<{
    surah: number;
    ayah: number;
    wordIdx: number;
    wordText: string;
    translit?: string;
    latinTranslit?: string;
    root?: string;
    translation?: string;
  } | null>(null);

  // All Surahs catalog
  const allSurahs = QuranDataProvider.getAllSurahs();
  const baseSurahMeta = QuranDataProvider.getSurahMetadata(selectedSurah) || allSurahs[0];
  const selectedReciterConfig = RECITERS.find(r => r.id === settings.reciter) || RECITERS[0];
  const surahMeta: SurahMetadata = verses.length > 0
    ? { ...baseSurahMeta, numberOfAyahs: verses.length, verses: verses.length }
    : baseSurahMeta;

  // Core Audio Hook
  const audio = useQuranAudio(settings.reciter);

  // Calculate Active Word & Character Index Unified during Playback (Supports both array [wIdx, start, end] and object formats)
  const getActiveWordAndCharIdx = useCallback((): { wordIdx: number; charIdx: number } => {
    if (!audio.currentVerseKey || !audio.isPlaying) return { wordIdx: -1, charIdx: -1 };
    const ayahPart = audio.currentVerseKey.includes(':') ? audio.currentVerseKey.split(':')[1] : audio.currentVerseKey;
    const letters = letterTimingMap[audio.currentVerseKey] || letterTimingMap[ayahPart];

    // 1. Primary lookup from high-precision GPU letterTimingMap (bridging inter-word pauses smoothly)
    if (letters && letters.length > 0) {
      for (let i = 0; i < letters.length; i++) {
        const l = letters[i];
        let nextSt = l.end;
        if (i + 1 < letters.length) {
          nextSt = Math.max(l.end, letters[i + 1].start);
        } else {
          nextSt = l.end + 400;
        }
        if (audio.currentTimeMs >= l.start && audio.currentTimeMs < nextSt) {
          return {
            wordIdx: l.wordIdx !== undefined ? l.wordIdx : -1,
            charIdx: l.charIdx !== undefined ? l.charIdx : 0,
          };
        }
      }
      // If past the final letter's start time at the end of the verse, hold the final word & final letter (never jump back to index 0!)
      const lastL = letters[letters.length - 1];
      if (audio.currentTimeMs >= lastL.start) {
        return {
          wordIdx: lastL.wordIdx !== undefined ? lastL.wordIdx : -1,
          charIdx: lastL.charIdx !== undefined ? lastL.charIdx : 0,
        };
      }
    }

    // 2. Fallback to wordTimingMap if letterTimingMap is unavailable
    const words = wordTimingMap[audio.currentVerseKey] || wordTimingMap[ayahPart];
    if (words && words.length > 0) {
      for (let i = 0; i < words.length; i++) {
        const entry = words[i];
        let st = 0, en = 0, wIdx = i;
        if (Array.isArray(entry)) {
          wIdx = (typeof entry[0] === 'number' && entry[0] >= 1) ? entry[0] - 1 : i;
          st = entry[1] || 0;
          en = entry[2] || 0;
        } else if (entry && typeof entry === 'object') {
          wIdx = entry.wordIdx !== undefined ? entry.wordIdx :
                 (entry.w !== undefined ? entry.w :
                 (entry.word !== undefined && typeof entry.word === 'number' ? entry.word - 1 : i));
          st = entry.start !== undefined ? entry.start : (entry.s !== undefined ? entry.s : 0);
          en = entry.end !== undefined ? entry.end : (entry.e !== undefined ? entry.e : 0);
        }
        let effectiveEnd = en;
        const nextEntry = words[i + 1];
        if (nextEntry) {
          let nextSt = en;
          if (Array.isArray(nextEntry)) nextSt = nextEntry[1] || en;
          else if (nextEntry && typeof nextEntry === 'object') {
            nextSt = nextEntry.start !== undefined ? nextEntry.start : (nextEntry.s !== undefined ? nextEntry.s : en);
          }
          if (nextSt > en) effectiveEnd = nextSt;
        }
        if (audio.currentTimeMs >= st && audio.currentTimeMs < effectiveEnd) {
          return { wordIdx: wIdx, charIdx: -1 };
        }
      }
    }

    return { wordIdx: -1, charIdx: -1 };
  }, [audio.currentVerseKey, audio.isPlaying, audio.currentTimeMs, wordTimingMap, letterTimingMap]);

  const { wordIdx: activeWordIdx, charIdx: rawActiveCharIdx } = getActiveWordAndCharIdx();
  const activeCharIdx = settings.highlightMode === 'letter' ? rawActiveCharIdx : -1;

  // Load Surah Data (Verses, Timing Maps, Preloads)
  useEffect(() => {
    let isMounted = true;

    async function loadSurahData() {
      try {
        const narration = selectedReciterConfig.narration || 'hafs';
        const vList = await QuranDataProvider.getVerses(selectedSurah, narration);
        const wMap = await QuranDataProvider.getWordTiming(settings.reciter, selectedSurah);
        const lMap = await QuranDataProvider.getLetterTiming(settings.reciter, selectedSurah);

        if (isMounted) {
          setVerses(vList);
          setWordTimingMap(wMap);
          setLetterTimingMap(lMap);
        }

        QuranDataProvider.preloadSurah(selectedSurah + 1);
      } catch (err) {
        console.warn(`[App] Failed to load Surah ${selectedSurah}:`, err);
      }
    }

    loadSurahData();

    return () => {
      isMounted = false;
    };
  }, [selectedSurah, settings.reciter]);

  // Handle Surah Selection
  const handleSelectSurah = (surahNumber: number) => {
    audio.stopAudio();
    setSelectedSurah(surahNumber);
    setSelectedAyah(1);
    setSurahPickerVisible(false);
  };

  // Keep selectedAyah synced with audio playback when a verse advances
  useEffect(() => {
    if (audio.currentVerseKey && audio.currentVerseKey.startsWith(`${selectedSurah}:`)) {
      const aNum = parseInt(audio.currentVerseKey.split(':')[1], 10);
      if (!isNaN(aNum) && aNum >= 1) {
        setSelectedAyah(aNum);
      }
    }
  }, [audio.currentVerseKey, selectedSurah]);

  // Playback Navigation Handlers
  const handleSeekAyah = (ayah: number) => {
    setSelectedAyah(ayah);
    audio.playVerse(selectedSurah, ayah, surahMeta);
  };

  const handleNextAyah = () => {
    const currentAyah = audio.currentVerseKey
      ? parseInt(audio.currentVerseKey.split(':')[1], 10)
      : selectedAyah;
    const total = surahMeta?.numberOfAyahs || 7;
    if (currentAyah < total) {
      setSelectedAyah(currentAyah + 1);
      audio.playVerse(selectedSurah, currentAyah + 1, surahMeta);
    }
  };

  const handlePrevAyah = () => {
    const currentAyah = audio.currentVerseKey
      ? parseInt(audio.currentVerseKey.split(':')[1], 10)
      : selectedAyah;
    if (currentAyah > 1) {
      setSelectedAyah(currentAyah - 1);
      audio.playVerse(selectedSurah, currentAyah - 1, surahMeta);
    }
  };

  // Interactive Gesture Handlers: Mushaf Mode
  const handleMushafWordSingleClick = (surah: number, ayah: number) => {
    setSelectedAyah(ayah);
    audio.playVerse(surah, ayah, surahMeta);
  };

  const handleWordDoubleClick = (
    surah: number,
    ayah: number,
    wordIdx: number,
    wordText: string,
    wordObj?: Word
  ) => {
    setSelectedAyah(ayah);
    const resolvedWordObj = wordObj || verses.find(v => v.ayah === ayah)?.words?.[wordIdx];
    const primaryTranslit =
      settings.transliterationMode === 'specialRTL'
        ? resolvedWordObj?.translit || resolvedWordObj?.transliteration || resolvedWordObj?.latinTranslit
        : resolvedWordObj?.latinTranslit || resolvedWordObj?.transliteration || resolvedWordObj?.translit;
    setActiveWordHUD({
      surah,
      ayah,
      wordIdx,
      wordText,
      translit: primaryTranslit,
      latinTranslit: resolvedWordObj?.latinTranslit,
      root: resolvedWordObj?.root,
      translation: resolvedWordObj?.translation,
    });
  };

  // Interactive Gesture Handlers: Word Study Mode
  const handleWordStudyWordSingleClick = (
    surah: number,
    ayah: number,
    wordIdx: number,
    wordText: string
  ) => {
    setSelectedAyah(ayah);
    if (audio.isPlaying) {
      audio.pauseAudio();
    }
    playIsolatedWordAudio(surah, ayah, wordIdx, wordText);
  };

  // Open Tafsir Modal for Current or Specific Verse
  const handleOpenTafsir = async (targetAyah?: number) => {
    let currentAyah = typeof targetAyah === 'number' ? targetAyah : selectedAyah || 1;
    if (typeof targetAyah !== 'number' && audio.currentVerseKey && audio.currentVerseKey.startsWith(`${selectedSurah}:`)) {
      currentAyah = parseInt(audio.currentVerseKey.split(':')[1], 10);
    }
    setSelectedAyah(currentAyah);
    const currentVerseObj = verses.find(v => v.ayah === currentAyah) || verses[0] || null;
    const hafsAyahs: number[] = (currentVerseObj as any)?.hafs_ayahs || [currentAyah];
    const mergedEntries: TafsirEntry[] = [];
    const seenAr = new Set<string>();
    const coveredRanges: Array<{ startAyah: number; endAyah: number; bookTitle?: string }> = [];
    const seenRangeSig = new Set<string>();
    for (const hAyah of hafsAyahs) {
      const subEntries = await QuranDataProvider.getTafsir(selectedSurah, hAyah);
      if (subEntries && subEntries.length > 0) {
        for (const se of subEntries) {
          const sig = (se.arabic || '').slice(0, 80);
          if (!seenAr.has(sig)) {
            seenAr.add(sig);
            mergedEntries.push(se);
          }
        }
      }
      const subCovered = await QuranDataProvider.getCoveringRanges(selectedSurah, hAyah);
      for (const cr of subCovered) {
        const rSig = `${cr.startAyah}-${cr.endAyah}`;
        if (!seenRangeSig.has(rSig)) {
          seenRangeSig.add(rSig);
          coveredRanges.push(cr);
        }
      }
    }

    setTafsirVerse(currentVerseObj);
    setTafsirEntries(mergedEntries);
    setTafsirCoveredByRanges(coveredRanges);
    setTafsirVisible(true);
  };

  const activeAyahForBookmark =
    (audio.currentVerseKey && audio.currentVerseKey.startsWith(`${selectedSurah}:`))
      ? parseInt(audio.currentVerseKey.split(':')[1], 10)
      : (selectedAyah || 1);

  const isAyahBookmarked = (surah: number, ayah: number) =>
    bookmarks.some(b => b.surah === surah && b.ayah === ayah);

  const toggleBookmark = (surah: number, ayah: number, snippet?: string) => {
    setBookmarks(prev => {
      const exists = prev.some(b => b.surah === surah && b.ayah === ayah);
      if (exists) {
        return prev.filter(b => !(b.surah === surah && b.ayah === ayah));
      }
      const meta = QuranDataProvider.getSurahMetadata(surah);
      const entry: BookmarkEntry = {
        surah,
        ayah,
        surahNameArabic: meta?.name,
        surahNameEnglish: meta?.englishName,
        snippet: snippet || verses.find(v => v.ayah === ayah)?.text?.slice(0, 70),
        createdAt: Date.now(),
      };
      return [entry, ...prev];
    });
  };

  const removeBookmark = (surah: number, ayah: number) => {
    setBookmarks(prev => prev.filter(b => !(b.surah === surah && b.ayah === ayah)));
  };

  const handleJumpToAyah = async (surah: number, ayah: number, openTafsir = false) => {
    audio.stopAudio();
    setSelectedSurah(surah);
    setSelectedAyah(ayah);
    if (openTafsir) {
      const data = await QuranDataProvider.loadSurah(surah);
      const targetVerse = (data.verses || []).find(v => v.ayah === ayah) || data.verses?.[0] || null;
      const hafsAyahs: number[] = (targetVerse as any)?.hafs_ayahs || [ayah];
      const mergedEntries: TafsirEntry[] = [];
      const seenAr = new Set<string>();
      for (const hAyah of hafsAyahs) {
        const subEntries = await QuranDataProvider.getTafsir(surah, hAyah);
        if (subEntries && subEntries.length > 0) {
          for (const se of subEntries) {
            const sig = (se.arabic || '').slice(0, 80);
            if (!seenAr.has(sig)) {
              seenAr.add(sig);
              mergedEntries.push(se);
            }
          }
        }
      }
      setTafsirVerse(targetVerse ? { ...targetVerse, surah: targetVerse.surah ?? surah } : null);
      setTafsirEntries(mergedEntries);
      setTafsirVisible(true);
    }
  };

  const fingerContextRef = useRef({
    reciter: settings.reciter,
    surah: selectedSurah,
    totalAyahs: surahMeta.numberOfAyahs || verses.length || 7,
  });
  fingerContextRef.current = {
    reciter: settings.reciter,
    surah: selectedSurah,
    totalAyahs: surahMeta.numberOfAyahs || verses.length || 7,
  };

  // Subscribe to Native Android ExoPlayer Continuous Hold-to-Recite 1.0x state & auto-preload upcoming ayahs
  useEffect(() => {
    if (!fingerFollowMode) {
      fingerFollowService.stop().catch(() => {});
      setFingerAudioState(null);
      setFingerActiveWord('');
      setFingerActiveWordEn('');
      return;
    }
    const unsubscribe = fingerFollowService.subscribe((ev) => {
      setFingerAudioState(ev);
      if (ev.autoAdvanced && ev.ayah > 0) {
        setSelectedAyah(ev.ayah);
        const ctx = fingerContextRef.current;
        fingerFollowService.syncAutoAdvancedAyah(ctx.reciter, ctx.surah, ev.ayah, ctx.totalAyahs);
      }
    });
    return () => {
      unsubscribe();
      fingerFollowService.stop().catch(() => {});
    };
  }, [fingerFollowMode]);

  useEffect(() => {
    if (fingerFollowMode) {
      fingerFollowService.stop().catch(() => {});
      setFingerAudioState(null);
      setFingerActiveWord('');
      setFingerActiveWordEn('');
    }
  }, [selectedSurah, settings.reciter, viewMode]);

  const handleToggleFingerFollow = useCallback(async () => {
    if (fingerFollowMode) {
      setFingerFollowMode(false);
      await fingerFollowService.stop();
      setFingerAudioState(null);
      setFingerActiveWord('');
      setFingerActiveWordEn('');
    } else {
      await audio.stopAudio();
      await stopIsolatedWordAudio().catch(() => {});
      setViewMode('mushaf');
      setFingerFollowMode(true);
    }
  }, [fingerFollowMode, audio]);

  const handleFingerTrace = useCallback(
    (payload: FingerTracePayload) => {
      if (!fingerFollowMode) return;
      if (payload.ayah > 0) {
        setSelectedAyah(payload.ayah);
      }
      if (payload.wordText) {
        setFingerActiveWord(payload.wordText);
        setFingerActiveWordEn(payload.wordTranslation || '');
      }
      if (payload.isFingerDown && (payload.wordIdx >= 0 || !fingerFollowService.hasActiveVerse())) {
        const targetAyah = payload.wordIdx >= 0 && payload.ayah > 0 ? payload.ayah : (selectedAyah || 1);
        fingerFollowService
          .ensureVerseLoaded(
            settings.reciter,
            selectedSurah,
            targetAyah,
            surahMeta.numberOfAyahs || verses.length || 7,
            payload.verseDurationMs || 5000,
            payload.nextVerseDurationMs || 5000,
            payload.wordIdx >= 0 ? (payload.wordStartMs || 0) : 0,
            payload.wordEndMs || 450,
            payload.wordIdx >= 0 ? payload.wordIdx : 0
          )
          .catch(() => {});
      }
      fingerFollowService.updateFingerWord(
        payload.wordIdx >= 0 ? payload.ayah : -1,
        payload.wordIdx,
        payload.wordStartMs || 0,
        payload.wordEndMs || 450,
        payload.isFingerDown,
        payload.isNewTouch
      );
    },
    [fingerFollowMode, settings.reciter, selectedSurah, selectedAyah, surahMeta.numberOfAyahs, verses.length]
  );

  return (
    <View style={styles.container}>
      <StatusBar barStyle="light-content" backgroundColor="#070d1a" />

      {/* TOP LUXURY APP BAR */}
      <View style={styles.safeHeader}>
        <View style={styles.headerBar}>
          {/* Left Utility Icons: Settings, Search, Translation */}
          <View style={styles.headerSideGroup}>
            <TouchableOpacity
              style={styles.iconCircle}
              onPress={() => setSettingsVisible(true)}
              activeOpacity={0.7}
            >
              <Text style={styles.iconCircleText}>⚙</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={styles.iconCircle}
              onPress={() => setSearchVisible(true)}
              activeOpacity={0.7}
            >
              <Text style={styles.iconCircleText}>🔍</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={styles.translationBadgeBtn}
              onPress={() => setTranslationModalVisible(true)}
              activeOpacity={0.7}
            >
              <Text style={styles.translationBadgeText} numberOfLines={1}>
                {settings.activeTranslation === 'haleem'
                  ? 'Haleem'
                  : settings.activeTranslation === 'cleary'
                  ? 'Cleary'
                  : settings.activeTranslation === 'rida'
                  ? 'Rida'
                  : settings.activeTranslation === 'kathir'
                  ? 'Kathir'
                  : settings.activeTranslation === 'jalalayn'
                  ? 'Jalalayn'
                  : 'Sahih'}
              </Text>
            </TouchableOpacity>
          </View>

          {/* Center Surah Picker (Clean single-line Arabic Surah name, no Surah/Ayah numbers) */}
          <TouchableOpacity
            style={styles.surahTitleBtn}
            onPress={() => {
              setSurahPickerInitialTab('surahs');
              setSurahPickerVisible(true);
            }}
            activeOpacity={0.8}
          >
            <Text
              style={styles.surahArabicTitle}
              numberOfLines={1}
              adjustsFontSizeToFit
              minimumFontScale={0.72}
            >
              {surahMeta.name}
            </Text>
            <Text style={styles.surahChevron}>▾</Text>
          </TouchableOpacity>

          {/* Right Action Icons: Bookmark, Offline Download, Ihya Tafsir */}
          <View style={styles.headerSideGroup}>
            <TouchableOpacity
              style={[
                styles.iconCircle,
                isAyahBookmarked(selectedSurah, activeAyahForBookmark) && styles.bookmarkCircleActive,
              ]}
              onPress={() => toggleBookmark(selectedSurah, activeAyahForBookmark)}
              onLongPress={() => {
                setSurahPickerInitialTab('bookmarks');
                setSurahPickerVisible(true);
              }}
              activeOpacity={0.7}
            >
              <Text
                style={[
                  styles.iconCircleText,
                  isAyahBookmarked(selectedSurah, activeAyahForBookmark) && styles.bookmarkStarActive,
                ]}
              >
                {isAyahBookmarked(selectedSurah, activeAyahForBookmark) ? '★' : '☆'}
              </Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={styles.iconCircle}
              onPress={() => setDownloadModalVisible(true)}
              activeOpacity={0.7}
            >
              <Text style={styles.downloadIconText}>⬇</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={styles.tafsirTriggerBtn}
              onPress={() => handleOpenTafsir()}
              activeOpacity={0.75}
            >
              <Text style={styles.tafsirTriggerText}>إحياء</Text>
            </TouchableOpacity>
          </View>
        </View>

        {/* Sleek Single-Line Segmented Mode Switcher */}
        <View style={styles.viewModeSegmentWrap}>
          <View style={styles.viewModeSegment}>
            <TouchableOpacity
              style={[styles.segmentBtn, viewMode === 'mushaf' && !fingerFollowMode && styles.segmentBtnActive]}
              onPress={() => {
                if (fingerFollowMode) setFingerFollowMode(false);
                setViewMode('mushaf');
              }}
              activeOpacity={0.75}
            >
              <Text
                style={[styles.segmentText, viewMode === 'mushaf' && !fingerFollowMode && styles.segmentTextActive]}
                numberOfLines={1}
                adjustsFontSizeToFit
                minimumFontScale={0.8}
              >
                مصحف المدينة
              </Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={[styles.segmentBtn, fingerFollowMode && styles.fingerSegmentBtnActive]}
              onPress={handleToggleFingerFollow}
              activeOpacity={0.75}
            >
              <Text
                style={[styles.segmentText, fingerFollowMode && styles.fingerSegmentTextActive]}
                numberOfLines={1}
                adjustsFontSizeToFit
                minimumFontScale={0.8}
              >
                التلقين بالإصبع
              </Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={[styles.segmentBtn, viewMode === 'study' && styles.segmentBtnActive]}
              onPress={() => {
                if (fingerFollowMode) setFingerFollowMode(false);
                setViewMode('study');
              }}
              activeOpacity={0.75}
            >
              <Text
                style={[styles.segmentText, viewMode === 'study' && styles.segmentTextActive]}
                numberOfLines={1}
                adjustsFontSizeToFit
                minimumFontScale={0.8}
              >
                دراسة الكلمات
              </Text>
            </TouchableOpacity>
          </View>
        </View>

        {fingerFollowMode ? (
          <View style={styles.fingerBanner}>
            <View style={styles.fingerBannerRight}>
              <Text style={styles.fingerBannerTitle} numberOfLines={1}>
                {fingerActiveWord
                  ? `👆 ${fingerActiveWord}${fingerActiveWordEn ? `  —  ${fingerActiveWordEn}` : ''}`
                  : '👆 مرّر إصبعك على الخط المضيء أسفل الكلمات'}
              </Text>
              <Text style={styles.fingerBannerSub} numberOfLines={1}>
                تلاوة متصلة 1.0× دون حجب الحروف • ارفع إصبعك للتوقف • بإصبعين للتمرير
              </Text>
            </View>
            <View
              style={[
                styles.fingerRateBadge,
                !fingerAudioState?.isPlaying && !fingerAudioState?.isBuffering && styles.fingerWaitBadge,
              ]}
            >
              <Text
                style={[
                  styles.fingerRateText,
                  !fingerAudioState?.isPlaying && !fingerAudioState?.isBuffering && styles.fingerWaitText,
                ]}
              >
                {fingerAudioState?.isBuffering
                  ? '⏳'
                  : fingerAudioState?.isPlaying
                  ? '▶ 1.0×'
                  : '⏸ المس'}
              </Text>
            </View>
            <TouchableOpacity
              onPress={handleToggleFingerFollow}
              style={styles.fingerStopBtn}
              activeOpacity={0.75}
            >
              <Text style={styles.fingerStopText}>إيقاف ✕</Text>
            </TouchableOpacity>
          </View>
        ) : null}
      </View>

      {/* MAIN CANVAS: MADANI MUSHAF OR WORD-BY-WORD STUDY */}
      <View style={styles.mushafContainer}>
        {viewMode === 'mushaf' ? (
          <NativeMushafWebView
            key={`mushaf-view-${selectedSurah}-${settings.reciter}`}
            verses={verses}
            wordTimingMap={wordTimingMap}
            letterTimingMap={letterTimingMap}
            currentVerseKey={
              fingerFollowMode && fingerAudioState
                ? `${selectedSurah}:${fingerAudioState.ayah}`
                : audio.currentVerseKey
            }
            currentTimeMs={
              fingerFollowMode && fingerAudioState
                ? fingerAudioState.positionMs
                : audio.currentTimeMs
            }
            isPlaying={
              fingerFollowMode
                ? Boolean(fingerAudioState?.isPlaying)
                : audio.isPlaying
            }
            surahNumber={selectedSurah}
            highlightMode={settings.highlightMode || 'letter'}
            fontSize={settings.fontSize}
            showTajweed={settings.showTajweed}
            autoScroll={fingerFollowMode ? false : settings.autoScroll}
            fingerFollowMode={fingerFollowMode}
            fingerIsPlaying={Boolean(fingerAudioState?.isPlaying)}
            fingerWaiting={Boolean(fingerAudioState?.waitingForNextWord)}
            onSeekAyah={handleSeekAyah}
            onWordSingleClick={handleMushafWordSingleClick}
            onWordDoubleClick={handleWordDoubleClick}
            onWordClick={(surah, ayah, wordIdx, wordText) => handleWordDoubleClick(surah, ayah, wordIdx, wordText)}
            onSwipeSurah={(delta) => {
              const next = selectedSurah + delta;
              if (next >= 1 && next <= 114) handleSelectSurah(next);
            }}
            onFingerTrace={handleFingerTrace}
          />
        ) : (
          <WordStudyView
            verses={verses}
            surahNumber={selectedSurah}
            currentVerseKey={audio.currentVerseKey}
            currentTimeMs={audio.currentTimeMs}
            isPlaying={audio.isPlaying}
            activeWordIdx={activeWordIdx}
            activeCharIdx={activeCharIdx}
            highlightMode={settings.highlightMode || 'letter'}
            letterTimingMap={letterTimingMap}
            fontSize={settings.fontSize}
            translitFontSize={settings.translitFontSize}
            autoScroll={settings.autoScroll}
            showTajweed={settings.showTajweed}
            showTransliteration={settings.showTransliteration}
            transliterationMode={settings.transliterationMode}
            showTranslation={settings.showTranslation}
            activeTranslation={settings.activeTranslation}
            onSeekAyah={handleSeekAyah}
            onOpenTafsirForAyah={(ayahNum) => handleOpenTafsir(ayahNum)}
            onSwipeSurah={(delta) => {
              const next = selectedSurah + delta;
              if (next >= 1 && next <= 114) handleSelectSurah(next);
            }}
            onWordSingleClick={handleWordStudyWordSingleClick}
            onWordDoubleClick={handleWordDoubleClick}
          />
        )}
      </View>

      {/* FLOATING AUDIO CONTROLS (hidden in Finger-Follow mode for full Mushaf tracing area) */}
      {!fingerFollowMode ? (
        <AudioPlayerControls
          isPlaying={audio.isPlaying}
          currentVerseKey={audio.currentVerseKey}
          currentTimeMs={audio.currentTimeMs}
          durationMs={audio.durationMs}
          isAyahLooping={audio.isAyahLooping}
          ayahRepeatTarget={audio.ayahRepeatTarget}
          playbackSpeed={audio.playbackSpeed}
          onPlayPause={() => {
            if (audio.isPlaying) {
              audio.pauseAudio();
            } else if (audio.currentVerseKey && audio.currentVerseKey.startsWith(`${selectedSurah}:`)) {
              audio.resumeAudio();
            } else {
              audio.playVerse(selectedSurah, selectedAyah || 1, surahMeta);
            }
          }}
          onSeekRelative={(delta) => audio.seekRelative(delta)}
          onSeekToMs={(targetMs) => audio.seekToMs(targetMs)}
          onNextAyah={handleNextAyah}
          onPrevAyah={handlePrevAyah}
          onToggleLoop={audio.toggleAyahLoop}
          onChangeSpeed={audio.cyclePlaybackSpeed}
        />
      ) : null}

      {/* MODAL DIALOGS */}
      <SurahPickerModal
        visible={surahPickerVisible}
        surahs={allSurahs}
        selectedSurah={selectedSurah}
        reciterId={settings.reciter}
        bookmarks={bookmarks}
        initialTab={surahPickerInitialTab}
        onSelectSurah={handleSelectSurah}
        onSelectBookmark={(surah, ayah) => handleJumpToAyah(surah, ayah, false)}
        onRemoveBookmark={removeBookmark}
        onClose={() => setSurahPickerVisible(false)}
      />

      <SearchModal
        visible={searchVisible}
        onSelectResult={(surah, ayah, openTafsir) => handleJumpToAyah(surah, ayah, openTafsir)}
        onClose={() => setSearchVisible(false)}
      />

      <SettingsModal
        visible={settingsVisible}
        settings={settings}
        onUpdateSettings={setSettings}
        onOpenTranslationModal={() => {
          setSettingsVisible(false);
          setTranslationModalVisible(true);
        }}
        onOpenDownloadModal={() => {
          setSettingsVisible(false);
          setDownloadModalVisible(true);
        }}
        onClose={() => setSettingsVisible(false)}
      />

      <TranslationSelectorModal
        visible={translationModalVisible}
        activeTranslation={settings.activeTranslation}
        onSelectTranslation={(id: TranslationId) => {
          setSettings(prev => ({ ...prev, activeTranslation: id }));
        }}
        onClose={() => setTranslationModalVisible(false)}
      />

      <AudioDownloadModal
        visible={downloadModalVisible}
        reciter={selectedReciterConfig}
        currentSurah={surahMeta}
        onClose={() => setDownloadModalVisible(false)}
      />

      <TafsirModal
        visible={tafsirVisible}
        verse={tafsirVerse}
        totalAyahs={surahMeta?.numberOfAyahs || verses.length || 7}
        tafsirEntries={tafsirEntries}
        coveredByRanges={tafsirCoveredByRanges}
        commentedAyahs={verses.filter(v => v.hasIhya).map(v => v.ayah)}
        activeTranslation={settings.activeTranslation}
        tafsirFontScale={settings.tafsirFontScale ?? 1.0}
        onChangeTafsirFontScale={(nextScale: number) => {
          setSettings(prev => ({ ...prev, tafsirFontScale: nextScale }));
        }}
        isBookmarked={tafsirVerse ? isAyahBookmarked(tafsirVerse.surah, tafsirVerse.ayah) : false}
        onToggleBookmark={
          tafsirVerse
            ? () => toggleBookmark(tafsirVerse.surah, tafsirVerse.ayah, tafsirVerse.text?.slice(0, 70))
            : undefined
        }
        onNavigateAyah={(ayahNum) => handleOpenTafsir(ayahNum)}
        onNavigateSurahStep={(delta) => {
          const targetSurah = selectedSurah + delta;
          if (targetSurah >= 1 && targetSurah <= 114) {
            const targetMeta = QuranDataProvider.getSurahMetadata(targetSurah);
            const targetAyah = delta > 0 ? 1 : (targetMeta?.numberOfAyahs || 1);
            handleJumpToAyah(targetSurah, targetAyah, true);
          }
        }}
        onOpenTranslationModal={() => setTranslationModalVisible(true)}
        onClose={() => setTafsirVisible(false)}
      />

      <WordLearnHUD
        hudData={activeWordHUD}
        onClose={() => setActiveWordHUD(null)}
        onPlayLetterAudio={(char, letterNameAr) => {
          if (audio.isPlaying) {
            audio.pauseAudio();
          }
          playLetterPhoneticAudio(char, letterNameAr);
        }}
        onPlayWordAudio={() => {
          if (activeWordHUD) {
            if (audio.isPlaying) {
              audio.pauseAudio();
            }
            playIsolatedWordAudio(
              activeWordHUD.surah,
              activeWordHUD.ayah,
              activeWordHUD.wordIdx,
              activeWordHUD.wordText
            );
          }
        }}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#030712',
  },
  safeHeader: {
    backgroundColor: 'rgba(7, 13, 26, 0.95)',
    borderBottomWidth: 1,
    borderBottomColor: 'rgba(255, 255, 255, 0.08)',
    paddingTop: ANDROID_STATUS_BAR_HEIGHT,
  },
  headerBar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 8,
    paddingTop: 5,
    paddingBottom: 5,
    gap: 5,
  },
  headerSideGroup: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    flexShrink: 0,
  },
  iconCircle: {
    width: 30,
    height: 30,
    borderRadius: 9,
    backgroundColor: 'rgba(255, 255, 255, 0.05)',
    justifyContent: 'center',
    alignItems: 'center',
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.09)',
  },
  iconCircleText: {
    color: '#cbd5e1',
    fontSize: 14,
  },
  bookmarkCircleActive: {
    backgroundColor: 'rgba(251, 191, 36, 0.14)',
    borderColor: 'rgba(251, 191, 36, 0.55)',
  },
  bookmarkStarActive: {
    color: '#fbbf24',
  },
  translationBadgeBtn: {
    height: 30,
    backgroundColor: 'rgba(56, 189, 248, 0.10)',
    paddingHorizontal: 7,
    borderRadius: 9,
    borderWidth: 1,
    borderColor: 'rgba(56, 189, 248, 0.35)',
    justifyContent: 'center',
    alignItems: 'center',
  },
  translationBadgeText: {
    color: '#7dd3fc',
    fontSize: 10,
    fontWeight: '700',
  },
  downloadIconText: {
    color: '#34d399',
    fontSize: 13,
    fontWeight: 'bold',
  },
  tafsirTriggerBtn: {
    height: 30,
    backgroundColor: 'rgba(251, 191, 36, 0.13)',
    paddingHorizontal: 9,
    borderRadius: 9,
    borderWidth: 1,
    borderColor: 'rgba(251, 191, 36, 0.5)',
    justifyContent: 'center',
    alignItems: 'center',
  },
  tafsirTriggerText: {
    color: '#fbbf24',
    fontSize: 12,
    fontWeight: 'bold',
  },
  surahTitleBtn: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    height: 30,
    paddingHorizontal: 6,
    borderRadius: 9,
    backgroundColor: 'rgba(0, 255, 170, 0.06)',
    borderWidth: 1,
    borderColor: 'rgba(0, 255, 170, 0.18)',
    gap: 3,
  },
  surahArabicTitle: {
    color: '#f8fafc',
    fontSize: 17,
    fontWeight: 'bold',
    fontFamily: 'Amiri',
    flexShrink: 1,
  },
  surahChevron: {
    color: '#00ffaa',
    fontSize: 11,
  },
  viewModeSegmentWrap: {
    paddingHorizontal: 8,
    paddingBottom: 6,
  },
  viewModeSegment: {
    flexDirection: 'row',
    backgroundColor: 'rgba(255, 255, 255, 0.04)',
    padding: 3,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.08)',
    gap: 3,
  },
  segmentBtn: {
    flex: 1,
    paddingVertical: 5,
    paddingHorizontal: 4,
    borderRadius: 7,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1,
    borderColor: 'transparent',
  },
  segmentBtnActive: {
    backgroundColor: 'rgba(0, 255, 170, 0.14)',
    borderColor: 'rgba(0, 255, 170, 0.42)',
  },
  segmentText: {
    color: '#94a3b8',
    fontSize: 12,
    fontWeight: '600',
  },
  segmentTextActive: {
    color: '#00ffaa',
    fontWeight: '700',
  },
  fingerSegmentBtnActive: {
    backgroundColor: 'rgba(251, 191, 36, 0.15)',
    borderColor: 'rgba(251, 191, 36, 0.5)',
  },
  fingerSegmentTextActive: {
    color: '#fde047',
    fontWeight: '700',
  },
  fingerBanner: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: 'rgba(251, 191, 36, 0.10)',
    borderBottomWidth: 1,
    borderBottomColor: 'rgba(251, 191, 36, 0.35)',
    paddingHorizontal: 12,
    paddingVertical: 7,
    gap: 8,
  },
  fingerBannerRight: {
    flex: 1,
  },
  fingerBannerTitle: {
    color: '#fde047',
    fontSize: 13,
    fontWeight: '700',
  },
  fingerBannerSub: {
    color: '#94a3b8',
    fontSize: 10,
    marginTop: 1,
  },
  fingerRateBadge: {
    backgroundColor: 'rgba(0, 255, 170, 0.14)',
    borderWidth: 1,
    borderColor: '#00ffaa',
    borderRadius: 10,
    paddingHorizontal: 9,
    paddingVertical: 4,
    minWidth: 52,
    alignItems: 'center',
  },
  fingerRateText: {
    color: '#00ffaa',
    fontSize: 12,
    fontWeight: 'bold',
  },
  fingerWaitBadge: {
    backgroundColor: 'rgba(251, 191, 36, 0.16)',
    borderColor: '#fbbf24',
  },
  fingerWaitText: {
    color: '#fde047',
  },
  fingerStopBtn: {
    backgroundColor: 'rgba(248, 113, 113, 0.16)',
    borderWidth: 1,
    borderColor: 'rgba(248, 113, 113, 0.45)',
    borderRadius: 10,
    paddingHorizontal: 10,
    paddingVertical: 5,
  },
  fingerStopText: {
    color: '#fca5a5',
    fontSize: 11,
    fontWeight: 'bold',
  },
  mushafContainer: {
    flex: 1,
    width: '100%',
    height: '100%',
    backgroundColor: '#030712',
  },
});
