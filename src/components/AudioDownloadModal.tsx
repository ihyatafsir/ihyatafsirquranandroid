import React, { useState, useEffect } from 'react';
import {
  View,
  Text,
  Modal,
  TouchableOpacity,
  StyleSheet,
  ActivityIndicator,
} from 'react-native';
import { OfflineAudioService } from '../services/offlineAudioService';
import { ReciterConfig, SurahMetadata, DownloadProgress } from '../types/quran';

interface AudioDownloadModalProps {
  visible: boolean;
  onClose: () => void;
  reciter: ReciterConfig;
  currentSurah: SurahMetadata;
}

export const AudioDownloadModal: React.FC<AudioDownloadModalProps> = ({
  visible,
  onClose,
  reciter,
  currentSurah,
}) => {
  const [isSurahDownloaded, setIsSurahDownloaded] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);
  const [downloadProgress, setDownloadProgress] = useState<DownloadProgress | null>(null);
  const [statusMessage, setStatusMessage] = useState<string>('');
  const [storageFormatted, setStorageFormatted] = useState<string>('0 MB');

  useEffect(() => {
    if (visible && reciter && currentSurah) {
      checkDownloadStatus();
    }
  }, [visible, reciter, currentSurah]);

  const checkDownloadStatus = async () => {
    const [downloaded, storage] = await Promise.all([
      OfflineAudioService.isSurahDownloaded(
        reciter.id,
        currentSurah.number,
        currentSurah.numberOfAyahs || currentSurah.verses || 7
      ),
      OfflineAudioService.getStorageUsage(),
    ]);
    setIsSurahDownloaded(downloaded);
    setStorageFormatted(storage.formatted);
    setStatusMessage(downloaded ? 'Downloaded locally (Offline Ready)' : 'Not downloaded');
  };

  const handleDownloadSurah = async () => {
    setIsDownloading(true);
    setDownloadProgress({
      surahNumber: currentSurah.number,
      reciterId: reciter.id,
      totalFiles: currentSurah.numberOfAyahs || currentSurah.verses || 7,
      downloadedFiles: 0,
      percent: 0,
      status: 'downloading',
    });
    setStatusMessage('Downloading Surah audio...');

    let lastError = '';
    const success = await OfflineAudioService.downloadSurah(
      reciter,
      currentSurah.number,
      currentSurah.numberOfAyahs || currentSurah.verses || 7,
      (prog) => {
        setDownloadProgress(prog);
        if (prog.status === 'error' && prog.errorMessage) {
          lastError = prog.errorMessage;
          setStatusMessage(`Error: ${prog.errorMessage}`);
        } else if (prog.totalFiles === 1) {
          setStatusMessage(`Downloading Full Surah Audio (${prog.percent}%)`);
        } else {
          setStatusMessage(`Downloading Ayah ${prog.downloadedFiles}/${prog.totalFiles} (${prog.percent}%)`);
        }
      }
    );

    setIsDownloading(false);
    const storage = await OfflineAudioService.getStorageUsage();
    setStorageFormatted(storage.formatted);

    if (success) {
      setIsSurahDownloaded(true);
      setStatusMessage('Surah downloaded successfully! 100% offline.');
    } else if (!lastError) {
      setStatusMessage('Download cancelled or interrupted.');
    }
  };

  const handleCancelDownload = () => {
    OfflineAudioService.cancelDownload(reciter.id, currentSurah.number);
    setIsDownloading(false);
    setStatusMessage('Download cancelled.');
  };

  const handleDeleteSurah = async () => {
    await OfflineAudioService.deleteSurahAudio(reciter.id, currentSurah.number);
    const storage = await OfflineAudioService.getStorageUsage();
    setStorageFormatted(storage.formatted);
    setIsSurahDownloaded(false);
    setDownloadProgress(null);
    setStatusMessage('Surah audio deleted from local storage.');
  };

  const isMahFallback = reciter.id === 'mah' && !OfflineAudioService.isMahSurahAvailable(currentSurah.number);

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <View style={styles.modalOverlay}>
        <View style={styles.modalCard}>
          {/* Header */}
          <View style={styles.header}>
            <Text style={styles.title}>Offline Audio Downloader</Text>
            <TouchableOpacity onPress={onClose} style={styles.closeBtn}>
              <Text style={styles.closeBtnText}>✕</Text>
            </TouchableOpacity>
          </View>

          {/* Details */}
          <View style={styles.body}>
            <Text style={styles.label}>Reciter: <Text style={styles.val}>{reciter.name}</Text></Text>
            <Text style={styles.label}>Surah: <Text style={styles.val}>{currentSurah.number}. {currentSurah.englishName || currentSurah.name} ({currentSurah.numberOfAyahs || currentSurah.verses} Ayahs)</Text></Text>
            <Text style={styles.label}>Offline Storage Used: <Text style={styles.val}>{storageFormatted}</Text></Text>
            {isMahFallback ? (
              <Text style={styles.fallbackNotice}>
                Note: Reciter MAH full-surah studio recording for Surah {currentSurah.number} uses Murattal fallback until the MAH recording is added.
              </Text>
            ) : null}
            <Text style={styles.statusLabel}>Status: <Text style={[styles.statusVal, isSurahDownloaded && styles.statusReady]}>{statusMessage}</Text></Text>

            {/* Progress Bar */}
            {isDownloading && downloadProgress ? (
              <View style={styles.progressContainer}>
                <View style={styles.progressBarTrack}>
                  <View style={[styles.progressBarFill, { width: `${downloadProgress.percent}%` }]} />
                </View>
                <Text style={styles.progressPercent}>{downloadProgress.percent}%</Text>
              </View>
            ) : null}

            {/* Action Buttons */}
            <View style={styles.btnRow}>
              {!isSurahDownloaded ? (
                <>
                  <TouchableOpacity
                    style={[styles.primaryBtn, isDownloading && styles.btnDisabled]}
                    disabled={isDownloading}
                    onPress={handleDownloadSurah}
                  >
                    {isDownloading ? (
                      <ActivityIndicator size="small" color="#030712" />
                    ) : (
                      <Text style={styles.primaryBtnText}>Download This Surah</Text>
                    )}
                  </TouchableOpacity>
                  {isDownloading ? (
                    <TouchableOpacity
                      style={styles.cancelBtn}
                      onPress={handleCancelDownload}
                    >
                      <Text style={styles.deleteBtnText}>Cancel</Text>
                    </TouchableOpacity>
                  ) : null}
                </>
              ) : (
                <TouchableOpacity
                  style={styles.deleteBtn}
                  onPress={handleDeleteSurah}
                >
                  <Text style={styles.deleteBtnText}>Delete Local Audio</Text>
                </TouchableOpacity>
              )}
            </View>
          </View>
        </View>
      </View>
    </Modal>
  );
};

const styles = StyleSheet.create({
  modalOverlay: {
    flex: 1,
    backgroundColor: 'rgba(0, 0, 0, 0.75)',
    justifyContent: 'center',
    alignItems: 'center',
    padding: 16,
  },
  modalCard: {
    width: '90%',
    maxWidth: 420,
    backgroundColor: '#0f172a',
    borderRadius: 20,
    padding: 20,
    borderWidth: 1,
    borderColor: 'rgba(0, 255, 170, 0.3)',
    shadowColor: '#00ffaa',
    shadowOpacity: 0.25,
    shadowRadius: 15,
    elevation: 8,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 16,
    borderBottomWidth: 1,
    borderBottomColor: 'rgba(255, 255, 255, 0.08)',
    paddingBottom: 10,
  },
  title: {
    color: '#00ffaa',
    fontSize: 17,
    fontWeight: 'bold',
  },
  closeBtn: {
    padding: 6,
  },
  closeBtnText: {
    color: '#94a3b8',
    fontSize: 16,
    fontWeight: 'bold',
  },
  body: {
    gap: 10,
  },
  label: {
    color: '#94a3b8',
    fontSize: 13,
  },
  val: {
    color: '#f8fafc',
    fontWeight: '600',
  },
  fallbackNotice: {
    color: '#38bdf8',
    fontSize: 11,
    lineHeight: 16,
    backgroundColor: 'rgba(56, 189, 248, 0.1)',
    padding: 8,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: 'rgba(56, 189, 248, 0.25)',
  },
  statusLabel: {
    color: '#94a3b8',
    fontSize: 13,
    marginTop: 4,
  },
  statusVal: {
    color: '#fbbf24',
    fontWeight: 'bold',
  },
  statusReady: {
    color: '#00ffaa',
  },
  progressContainer: {
    marginVertical: 10,
    gap: 6,
  },
  progressBarTrack: {
    height: 8,
    backgroundColor: 'rgba(255, 255, 255, 0.1)',
    borderRadius: 4,
    overflow: 'hidden',
  },
  progressBarFill: {
    height: '100%',
    backgroundColor: '#00ffaa',
    borderRadius: 4,
  },
  progressPercent: {
    color: '#38bdf8',
    fontSize: 12,
    textAlign: 'center',
    fontWeight: 'bold',
  },
  btnRow: {
    marginTop: 14,
    flexDirection: 'row',
    justifyContent: 'flex-end',
    gap: 10,
  },
  primaryBtn: {
    backgroundColor: '#00ffaa',
    paddingVertical: 12,
    paddingHorizontal: 18,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
    flex: 1,
  },
  primaryBtnText: {
    color: '#030712',
    fontWeight: 'bold',
    fontSize: 14,
  },
  btnDisabled: {
    opacity: 0.6,
  },
  cancelBtn: {
    backgroundColor: 'rgba(239, 68, 68, 0.15)',
    borderWidth: 1,
    borderColor: '#ef4444',
    paddingVertical: 12,
    paddingHorizontal: 14,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
  },
  deleteBtn: {
    backgroundColor: 'rgba(239, 68, 68, 0.15)',
    borderWidth: 1,
    borderColor: '#ef4444',
    paddingVertical: 12,
    paddingHorizontal: 18,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
    flex: 1,
  },
  deleteBtnText: {
    color: '#ef4444',
    fontWeight: 'bold',
    fontSize: 14,
  },
});
