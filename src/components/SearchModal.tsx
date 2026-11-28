import React, { useState, useRef, useEffect } from 'react';
import {
  Modal,
  View,
  Text,
  TextInput,
  TouchableOpacity,
  FlatList,
  StyleSheet,
  SafeAreaView,
  ActivityIndicator,
  Platform,
  StatusBar,
} from 'react-native';
import { QuranDataProvider } from '../services/quranDataProvider';
import { TafsirEntry, Verse } from '../types/quran';

export type SearchFilter = 'all' | 'quran' | 'tafsir';

export interface SearchResultItem {
  id: string;
  type: 'quran' | 'tafsir';
  surah: number;
  ayah: number;
  surahNameAr: string;
  surahNameEn: string;
  badgeText: string;
  arabicSnippet: string;
  secondarySnippet?: string;
}

interface SearchModalProps {
  visible: boolean;
  onSelectResult: (surah: number, ayah: number, openTafsir: boolean) => void;
  onClose: () => void;
}

const MAX_RESULTS = 80;
const BATCH_SIZE = 6;

export function normalizeArabicForSearch(text: string): string {
  if (!text) return '';
  return text
    .replace(/[\u064B-\u065F\u0670\u06D6-\u06ED\u0640]/g, '')
    .replace(/[\u0622\u0623\u0625\u0671]/g, '\u0627')
    .replace(/\u0649/g, '\u064A')
    .replace(/\u0629/g, '\u0647')
    .toLowerCase()
    .trim();
}

function getVerseSearchableTranslations(v: Verse): string[] {
  return [
    v.translation,
    v.haleemTranslation,
    v.clearyTranslation,
    v.ridaGermanTranslation,
    v.ibnKathirTranslation,
    v.jalalaynTranslation,
  ].filter((t): t is string => Boolean(t));
}

export const SearchModal: React.FC<SearchModalProps> = ({
  visible,
  onSelectResult,
  onClose,
}) => {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<SearchFilter>('all');
  const [results, setResults] = useState<SearchResultItem[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const [progressText, setProgressText] = useState('');
  const searchTokenRef = useRef(0);

  useEffect(() => {
    if (!visible) {
      searchTokenRef.current += 1;
      setIsSearching(false);
    }
  }, [visible]);

  const runSearch = async (rawQuery: string, activeFilter: SearchFilter) => {
    const trimmed = rawQuery.trim();
    const token = ++searchTokenRef.current;

    if (trimmed.length < 2) {
      setResults([]);
      setIsSearching(false);
      setProgressText('');
      return;
    }

    const normQuery = normalizeArabicForSearch(trimmed);
    const lowerQuery = trimmed.toLowerCase();

    setIsSearching(true);
    setResults([]);
    setProgressText('جاري البحث... 0 / 114');

    const collected: SearchResultItem[] = [];
    const surahs = QuranDataProvider.getAllSurahs();

    for (let i = 0; i < surahs.length; i++) {
      if (searchTokenRef.current !== token || collected.length >= MAX_RESULTS) {
        break;
      }

      const meta = surahs[i];
      try {
        const data = await QuranDataProvider.loadSurah(meta.number);
        if (searchTokenRef.current !== token) break;

        if (activeFilter === 'all' || activeFilter === 'quran') {
          for (const verse of data.verses || []) {
            if (collected.length >= MAX_RESULTS) break;
            const normAr = normalizeArabicForSearch(verse.text);
            const arMatch = normAr.includes(normQuery);
            const translations = getVerseSearchableTranslations(verse);
            const matchedTrans = translations.find(t => t.toLowerCase().includes(lowerQuery));

            if (arMatch || matchedTrans) {
              collected.push({
                id: `q-${meta.number}-${verse.ayah}`,
                type: 'quran',
                surah: meta.number,
                ayah: verse.ayah,
                surahNameAr: meta.name,
                surahNameEn: meta.englishName,
                badgeText: `القرآن • ${meta.number}:${verse.ayah}`,
                arabicSnippet: verse.text,
                secondarySnippet: matchedTrans || verse.translation || undefined,
              });
            }
          }
        }

        if ((activeFilter === 'all' || activeFilter === 'tafsir') && data.tafsir) {
          for (const [key, entries] of Object.entries(data.tafsir)) {
            if (collected.length >= MAX_RESULTS) break;
            const ayahNum = Number(key.split(':')[1] || key);
            if (!Array.isArray(entries) || !ayahNum) continue;

            for (let idx = 0; idx < entries.length; idx++) {
              if (collected.length >= MAX_RESULTS) break;
              const entry: TafsirEntry = entries[idx];
              const arMatch = entry.arabic && normalizeArabicForSearch(entry.arabic).includes(normQuery);
              const enMatch = entry.english && entry.english.toLowerCase().includes(lowerQuery);
              const topicMatch = entry.topic && (
                normalizeArabicForSearch(entry.topic).includes(normQuery) ||
                entry.topic.toLowerCase().includes(lowerQuery)
              );

              if (arMatch || enMatch || topicMatch) {
                collected.push({
                  id: `t-${meta.number}-${ayahNum}-${idx}`,
                  type: 'tafsir',
                  surah: meta.number,
                  ayah: ayahNum,
                  surahNameAr: meta.name,
                  surahNameEn: meta.englishName,
                  badgeText: `تفسير الإحياء • ${meta.number}:${ayahNum}`,
                  arabicSnippet: (entry.arabic || entry.topic || '').slice(0, 180),
                  secondarySnippet: (entry.english || entry.book_title || '').slice(0, 160),
                });
                break; // One tafsir match per ayah keeps results diverse
              }
            }
          }
        }
      } catch {
        // Skip unreadable surah cleanly
      }

      if ((i + 1) % BATCH_SIZE === 0 || i === surahs.length - 1) {
        if (searchTokenRef.current !== token) break;
        setResults([...collected]);
        setProgressText(`جاري البحث... ${i + 1} / 114`);
        await new Promise(resolve => setTimeout(resolve, 0));
      }
    }

    if (searchTokenRef.current === token) {
      setResults(collected);
      setIsSearching(false);
      setProgressText(
        collected.length >= MAX_RESULTS
          ? `تم عرض أول ${MAX_RESULTS} نتيجة`
          : `${collected.length} نتيجة`
      );
    }
  };

  const handleFilterChange = (nextFilter: SearchFilter) => {
    setFilter(nextFilter);
    if (query.trim().length >= 2) {
      runSearch(query, nextFilter);
    }
  };

  return (
    <Modal visible={visible} animationType="slide" transparent={false} onRequestClose={onClose}>
      <SafeAreaView style={styles.safeArea}>
        <View style={styles.header}>
          <Text style={styles.title}>البحث الشامل — القرآن وتفسير الإحياء</Text>
          <TouchableOpacity onPress={onClose} style={styles.closeBtn}>
            <Text style={styles.closeBtnText}>✕</Text>
          </TouchableOpacity>
        </View>

        <View style={styles.searchRow}>
          <TextInput
            style={styles.searchInput}
            placeholder="ابحث في الآيات أو الترجمة أو تفسير الغزالي..."
            placeholderTextColor="#64748b"
            value={query}
            onChangeText={setQuery}
            onSubmitEditing={() => runSearch(query, filter)}
            returnKeyType="search"
            autoFocus={visible}
          />
          <TouchableOpacity
            style={styles.searchActionBtn}
            onPress={() => runSearch(query, filter)}
            activeOpacity={0.8}
          >
            <Text style={styles.searchActionText}>بحث</Text>
          </TouchableOpacity>
        </View>

        <View style={styles.filterRow}>
          {(
            [
              { id: 'all', label: 'الكل (All)' },
              { id: 'quran', label: 'القرآن (Quran)' },
              { id: 'tafsir', label: 'الإحياء (Tafsir)' },
            ] as { id: SearchFilter; label: string }[]
          ).map(tab => (
            <TouchableOpacity
              key={tab.id}
              style={[styles.filterTab, filter === tab.id && styles.filterTabActive]}
              onPress={() => handleFilterChange(tab.id)}
            >
              <Text style={[styles.filterTabText, filter === tab.id && styles.filterTabTextActive]}>
                {tab.label}
              </Text>
            </TouchableOpacity>
          ))}
        </View>

        {(isSearching || progressText) ? (
          <View style={styles.statusBar}>
            {isSearching && <ActivityIndicator size="small" color="#00ffaa" style={{ marginRight: 8 }} />}
            <Text style={styles.statusText}>{progressText}</Text>
          </View>
        ) : null}

        <FlatList
          data={results}
          keyExtractor={item => item.id}
          contentContainerStyle={styles.listContent}
          keyboardShouldPersistTaps="handled"
          ListEmptyComponent={
            !isSearching ? (
              <View style={styles.emptyBox}>
                <Text style={styles.emptyTitle}>
                  {query.trim().length < 2
                    ? 'اكتب كلمتين أو حرفين على الأقل ثم اضغط بحث'
                    : 'لا توجد نتائج مطابقة'}
                </Text>
                <Text style={styles.emptySubtitle}>
                  Search Arabic verses (diacritic-insensitive), English/German translations, or Imam al-Ghazali’s Ihya Ulum al-Din commentary.
                </Text>
              </View>
            ) : null
          }
          renderItem={({ item }) => (
            <TouchableOpacity
              style={[
                styles.resultCard,
                item.type === 'tafsir' && styles.resultCardTafsir,
              ]}
              onPress={() => {
                onSelectResult(item.surah, item.ayah, item.type === 'tafsir');
                onClose();
              }}
              activeOpacity={0.75}
            >
              <View style={styles.resultHeader}>
                <View style={[styles.badge, item.type === 'tafsir' && styles.badgeTafsir]}>
                  <Text style={[styles.badgeText, item.type === 'tafsir' && styles.badgeTextTafsir]}>
                    {item.badgeText}
                  </Text>
                </View>
                <Text style={styles.surahMetaText}>
                  {item.surahNameAr} • {item.surahNameEn}
                </Text>
              </View>
              {item.arabicSnippet ? (
                <Text style={styles.arabicSnippet} numberOfLines={3}>
                  {item.arabicSnippet}
                </Text>
              ) : null}
              {item.secondarySnippet ? (
                <Text style={styles.secondarySnippet} numberOfLines={2}>
                  {item.secondarySnippet}
                </Text>
              ) : null}
            </TouchableOpacity>
          )}
        />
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
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: 16,
    paddingVertical: 14,
    borderBottomWidth: 1,
    borderBottomColor: 'rgba(255, 255, 255, 0.1)',
  },
  title: {
    color: '#00ffaa',
    fontSize: 16,
    fontWeight: 'bold',
  },
  closeBtn: {
    backgroundColor: 'rgba(255, 255, 255, 0.1)',
    width: 34,
    height: 34,
    borderRadius: 17,
    justifyContent: 'center',
    alignItems: 'center',
  },
  closeBtnText: {
    color: '#f8fafc',
    fontSize: 16,
    fontWeight: 'bold',
  },
  searchRow: {
    flexDirection: 'row',
    paddingHorizontal: 16,
    paddingTop: 12,
    gap: 8,
  },
  searchInput: {
    flex: 1,
    backgroundColor: 'rgba(15, 23, 42, 0.9)',
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 10,
    color: '#f8fafc',
    fontSize: 14,
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.15)',
  },
  searchActionBtn: {
    backgroundColor: '#00ffaa',
    borderRadius: 12,
    paddingHorizontal: 18,
    justifyContent: 'center',
    alignItems: 'center',
  },
  searchActionText: {
    color: '#040711',
    fontWeight: 'bold',
    fontSize: 14,
  },
  filterRow: {
    flexDirection: 'row',
    paddingHorizontal: 16,
    paddingVertical: 10,
    gap: 8,
  },
  filterTab: {
    flex: 1,
    paddingVertical: 7,
    borderRadius: 10,
    alignItems: 'center',
    backgroundColor: 'rgba(255, 255, 255, 0.05)',
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.08)',
  },
  filterTabActive: {
    backgroundColor: 'rgba(0, 255, 170, 0.16)',
    borderColor: '#00ffaa',
  },
  filterTabText: {
    color: '#94a3b8',
    fontSize: 12,
    fontWeight: '600',
  },
  filterTabTextActive: {
    color: '#00ffaa',
    fontWeight: 'bold',
  },
  statusBar: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 16,
    paddingBottom: 8,
  },
  statusText: {
    color: '#94a3b8',
    fontSize: 12,
  },
  listContent: {
    paddingHorizontal: 16,
    paddingBottom: 28,
  },
  emptyBox: {
    marginTop: 48,
    alignItems: 'center',
    paddingHorizontal: 24,
  },
  emptyTitle: {
    color: '#e2e8f0',
    fontSize: 15,
    fontWeight: '600',
    textAlign: 'center',
    marginBottom: 8,
  },
  emptySubtitle: {
    color: '#64748b',
    fontSize: 12,
    textAlign: 'center',
    lineHeight: 18,
  },
  resultCard: {
    backgroundColor: 'rgba(15, 23, 42, 0.75)',
    borderRadius: 14,
    padding: 14,
    marginBottom: 10,
    borderWidth: 1,
    borderColor: 'rgba(0, 255, 170, 0.2)',
  },
  resultCardTafsir: {
    borderColor: 'rgba(251, 191, 36, 0.28)',
  },
  resultHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  badge: {
    backgroundColor: 'rgba(0, 255, 170, 0.14)',
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 8,
  },
  badgeTafsir: {
    backgroundColor: 'rgba(251, 191, 36, 0.14)',
  },
  badgeText: {
    color: '#00ffaa',
    fontSize: 11,
    fontWeight: 'bold',
  },
  badgeTextTafsir: {
    color: '#fbbf24',
  },
  surahMetaText: {
    color: '#94a3b8',
    fontSize: 12,
  },
  arabicSnippet: {
    color: '#f8fafc',
    fontSize: 18,
    fontFamily: 'Amiri',
    lineHeight: 30,
    textAlign: 'right',
  },
  secondarySnippet: {
    color: '#cbd5e1',
    fontSize: 12,
    marginTop: 6,
    lineHeight: 18,
  },
});
