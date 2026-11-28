import React, { useState, useMemo, useEffect } from 'react';
import {
  Modal,
  View,
  Text,
  TextInput,
  FlatList,
  TouchableOpacity,
  StyleSheet,
  SafeAreaView,
  Platform,
  StatusBar,
} from 'react-native';
import { SurahMetadata, BookmarkEntry } from '../types/quran';
import { OfflineAudioService } from '../services/offlineAudioService';

interface SurahPickerModalProps {
  visible: boolean;
  surahs: SurahMetadata[];
  selectedSurah: number;
  reciterId?: string;
  bookmarks?: BookmarkEntry[];
  initialTab?: 'surahs' | 'bookmarks';
  onSelectSurah: (surahNumber: number) => void;
  onSelectBookmark?: (surah: number, ayah: number) => void;
  onRemoveBookmark?: (surah: number, ayah: number) => void;
  onClose: () => void;
}

export const SurahPickerModal: React.FC<SurahPickerModalProps> = ({
  visible,
  surahs,
  selectedSurah,
  reciterId = 'abdulbasit',
  bookmarks = [],
  initialTab = 'surahs',
  onSelectSurah,
  onSelectBookmark,
  onRemoveBookmark,
  onClose,
}) => {
  const [searchQuery, setSearchQuery] = useState('');
  const [activeTab, setActiveTab] = useState<'surahs' | 'bookmarks'>(initialTab);
  const [downloadedSurahs, setDownloadedSurahs] = useState<Set<number>>(new Set());

  useEffect(() => {
    if (visible) {
      setActiveTab(initialTab);
    }
  }, [visible, initialTab]);

  useEffect(() => {
    if (visible && surahs.length > 0) {
      OfflineAudioService.getDownloadedSurahsList(reciterId, surahs).then(list => {
        setDownloadedSurahs(new Set(list));
      });
    }
  }, [visible, reciterId, surahs]);

  const filteredSurahs = useMemo(() => {
    if (!searchQuery.trim()) return surahs;
    const q = searchQuery.toLowerCase().trim();
    return surahs.filter(s =>
      s.name.includes(q) ||
      s.englishName.toLowerCase().includes(q) ||
      s.englishNameTranslation.toLowerCase().includes(q) ||
      String(s.number).includes(q)
    );
  }, [surahs, searchQuery]);

  return (
    <Modal visible={visible} animationType="slide" transparent={false} onRequestClose={onClose}>
      <SafeAreaView style={styles.safeArea}>
        {/* Header */}
        <View style={styles.header}>
          <TouchableOpacity onPress={onClose} style={styles.closeButton}>
            <Text style={styles.closeButtonText}>إغلاق ✕</Text>
          </TouchableOpacity>
          <Text style={styles.headerTitle}>
            {activeTab === 'surahs' ? 'فهرس السور الكريمة' : 'الآيات المحفوظة'}
          </Text>
          <View style={{ width: 60 }} />
        </View>

        {/* Tab Switcher */}
        <View style={styles.tabRow}>
          <TouchableOpacity
            style={[styles.tabBtn, activeTab === 'surahs' && styles.tabBtnActive]}
            onPress={() => setActiveTab('surahs')}
          >
            <Text style={[styles.tabText, activeTab === 'surahs' && styles.tabTextActive]}>
              السور (114)
            </Text>
          </TouchableOpacity>
          <TouchableOpacity
            style={[styles.tabBtn, activeTab === 'bookmarks' && styles.tabBtnActive]}
            onPress={() => setActiveTab('bookmarks')}
          >
            <Text style={[styles.tabText, activeTab === 'bookmarks' && styles.tabTextActive]}>
              ★ المحفوظات ({bookmarks.length})
            </Text>
          </TouchableOpacity>
        </View>

        {activeTab === 'surahs' ? (
          <>
            {/* Search Bar */}
            <View style={styles.searchContainer}>
              <TextInput
                style={styles.searchInput}
                placeholder="ابحث برقم السورة أو اسمها (Search Surah)..."
                placeholderTextColor="#64748b"
                value={searchQuery}
                onChangeText={setSearchQuery}
                autoCorrect={false}
              />
            </View>

            {/* Surah List */}
            <FlatList
              data={filteredSurahs}
              keyExtractor={surahEntry => String(surahEntry.number)}
              contentContainerStyle={styles.listContent}
              renderItem={({ item: surahEntry }) => {
                const isSelected = surahEntry.number === selectedSurah;
                const isDownloaded = downloadedSurahs.has(surahEntry.number);
                return (
                  <TouchableOpacity
                    onPress={() => {
                      onSelectSurah(surahEntry.number);
                      onClose();
                    }}
                    style={[
                      styles.surahRow,
                      isSelected && styles.surahRowSelected
                    ]}
                  >
                    <View style={styles.numberBadge}>
                      <Text style={styles.numberText}>{surahEntry.number}</Text>
                    </View>
                    <View style={styles.infoCol}>
                      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
                        <Text style={styles.englishTitle}>{surahEntry.englishName}</Text>
                        {isDownloaded && (
                          <View style={styles.offlineBadge}>
                            <Text style={styles.offlineBadgeText}>⬇ Offline</Text>
                          </View>
                        )}
                      </View>
                      <Text style={styles.subInfo}>
                        {surahEntry.revelationType === 'Meccan' ? 'مكية' : 'مدنية'} • {surahEntry.numberOfAyahs} آية
                      </Text>
                    </View>
                    <Text style={styles.arabicName}>{surahEntry.name}</Text>
                  </TouchableOpacity>
                );
              }}
            />
          </>
        ) : (
          <FlatList
            data={bookmarks}
            keyExtractor={bm => `${bm.surah}:${bm.ayah}`}
            contentContainerStyle={styles.listContent}
            ListEmptyComponent={
              <View style={styles.emptyBookmarks}>
                <Text style={styles.emptyBookmarksTitle}>لا توجد آيات محفوظة بعد</Text>
                <Text style={styles.emptyBookmarksSub}>
                  اضغط على أيقونة النجمة (☆) في الشريط العلوي أو نافذة التفسير لحفظ الآية للرجوع إليها لاحقاً.
                </Text>
              </View>
            }
            renderItem={({ item: bm }) => (
              <TouchableOpacity
                style={styles.surahRow}
                onPress={() => {
                  if (onSelectBookmark) {
                    onSelectBookmark(bm.surah, bm.ayah);
                  } else {
                    onSelectSurah(bm.surah);
                  }
                  onClose();
                }}
              >
                <View style={styles.numberBadge}>
                  <Text style={styles.numberText}>{bm.surah}:{bm.ayah}</Text>
                </View>
                <View style={styles.infoCol}>
                  <Text style={styles.englishTitle}>
                    {bm.surahNameArabic || `سورة ${bm.surah}`} • آية {bm.ayah}
                  </Text>
                  {bm.snippet ? (
                    <Text style={styles.subInfo} numberOfLines={1}>
                      {bm.snippet}
                    </Text>
                  ) : null}
                </View>
                {onRemoveBookmark ? (
                  <TouchableOpacity
                    onPress={() => onRemoveBookmark(bm.surah, bm.ayah)}
                    style={styles.removeBmBtn}
                    hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                  >
                    <Text style={styles.removeBmText}>✕</Text>
                  </TouchableOpacity>
                ) : null}
              </TouchableOpacity>
            )}
          />
        )}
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
    paddingHorizontal: 16,
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: 'rgba(255, 255, 255, 0.1)',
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
    fontSize: 16,
    fontWeight: 'bold',
  },
  searchContainer: {
    paddingHorizontal: 16,
    paddingVertical: 10,
  },
  searchInput: {
    backgroundColor: 'rgba(15, 23, 42, 0.8)',
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 10,
    color: '#f8fafc',
    fontSize: 14,
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.15)',
  },
  listContent: {
    paddingHorizontal: 16,
    paddingBottom: 24,
  },
  surahRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 14,
    paddingHorizontal: 12,
    borderRadius: 14,
    backgroundColor: 'rgba(15, 23, 42, 0.6)',
    marginBottom: 8,
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.06)',
  },
  surahRowSelected: {
    borderColor: '#00ffaa',
    backgroundColor: 'rgba(0, 255, 170, 0.08)',
  },
  numberBadge: {
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: 'rgba(0, 255, 170, 0.15)',
    justifyContent: 'center',
    alignItems: 'center',
    marginRight: 12,
  },
  numberText: {
    color: '#00ffaa',
    fontWeight: 'bold',
    fontSize: 13,
  },
  infoCol: {
    flex: 1,
  },
  englishTitle: {
    color: '#f8fafc',
    fontSize: 15,
    fontWeight: '600',
  },
  subInfo: {
    color: '#94a3b8',
    fontSize: 12,
    marginTop: 2,
  },
  arabicName: {
    color: '#fbbf24',
    fontSize: 18,
    fontFamily: 'Amiri',
    fontWeight: 'bold',
  },
  offlineBadge: {
    backgroundColor: 'rgba(0, 255, 170, 0.15)',
    borderWidth: 1,
    borderColor: '#00ffaa',
    paddingHorizontal: 6,
    paddingVertical: 1,
    borderRadius: 6,
  },
  offlineBadgeText: {
    color: '#00ffaa',
    fontSize: 10,
    fontWeight: 'bold',
  },
  tabRow: {
    flexDirection: 'row',
    paddingHorizontal: 16,
    paddingTop: 10,
    gap: 8,
  },
  tabBtn: {
    flex: 1,
    paddingVertical: 8,
    borderRadius: 10,
    alignItems: 'center',
    backgroundColor: 'rgba(255, 255, 255, 0.05)',
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.1)',
  },
  tabBtnActive: {
    backgroundColor: 'rgba(0, 255, 170, 0.16)',
    borderColor: '#00ffaa',
  },
  tabText: {
    color: '#94a3b8',
    fontSize: 13,
    fontWeight: '600',
  },
  tabTextActive: {
    color: '#00ffaa',
    fontWeight: 'bold',
  },
  emptyBookmarks: {
    marginTop: 56,
    alignItems: 'center',
    paddingHorizontal: 24,
  },
  emptyBookmarksTitle: {
    color: '#e2e8f0',
    fontSize: 15,
    fontWeight: 'bold',
    marginBottom: 8,
  },
  emptyBookmarksSub: {
    color: '#64748b',
    fontSize: 12,
    textAlign: 'center',
    lineHeight: 18,
  },
  removeBmBtn: {
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 8,
    backgroundColor: 'rgba(239, 68, 68, 0.15)',
    marginLeft: 8,
  },
  removeBmText: {
    color: '#f87171',
    fontSize: 12,
    fontWeight: 'bold',
  },
});
