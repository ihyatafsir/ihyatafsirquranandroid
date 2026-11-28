import { Platform } from 'react-native';
import * as LegacyFileSystem from 'expo-file-system/legacy';
import { ReciterConfig, DownloadProgress } from '../types/quran';

const FS: any = LegacyFileSystem;

function resolveBaseAudioDir(): string {
  const base =
    FS?.documentDirectory ||
    FS?.cacheDirectory ||
    '';
  if (!base) return 'file:///data/user/0/com.ihyatafsir.app/files/audio/';
  const normalized = base.endsWith('/') ? base : `${base}/`;
  return `${normalized}audio/`;
}

export const MAH_SURAH_AUDIO: { [surah: number]: string } = {
  1: 'al-fatiha_1.mp3',
  3: 'surah_003_ali-imran.mp3',
  6: 'surah_006_al-anam.mp3',
  10: 'surah_010_yunus.mp3',
  12: 'surah_012_yusuf.mp3',
  14: 'surah_014_ibrahim.mp3',
  18: 'surah_018_al-kahf.mp3',
  19: 'surah_019_maryam.mp3',
  20: 'surah_020_taha.mp3',
  36: 'yasin_36.mp3',
  47: 'muhammad_47.mp3',
  48: 'surah_048_al-fath.mp3',
  53: 'surah_053_an-najm.mp3',
  54: 'surah_054_al-qamar.mp3',
  55: 'surah_055_ar-rahman.mp3',
  56: 'surah_056_al-waqiah.mp3',
  67: 'surah_067_al-mulk.mp3',
  69: 'surah_069_al-haqqah.mp3',
  71: 'surah_071_nuh.mp3',
  75: 'qiyamah_75.mp3',
  80: 'surah_080_abasa.mp3',
  82: 'surah_082_al-infitar.mp3',
  85: 'surah_085_al-buruj.mp3',
  87: 'al-ala_87.mp3',
  89: 'al-fajr_89.mp3',
  90: 'al-balad_90.mp3',
  91: 'ash-shams_91.mp3',
  92: 'al-layl_92.mp3',
  93: 'ad-duha_93.mp3',
  102: 'surah_102_at-takathur.mp3',
  107: 'surah_107_al-maun.mp3',
  109: 'al-kafirun_109.mp3',
  112: 'al-ikhlas_112.mp3',
  113: 'al-falaq_113.mp3',
  114: 'an-nas_114.mp3',
};

const MAH_FALLBACK_RECITER_URL = 'https://everyayah.com/data/Abdul_Basit_Murattal_192kbps/';

function padZero(num: number, size: number = 3): string {
  let s = String(num);
  while (s.length < size) s = '0' + s;
  return s;
}

export class OfflineAudioService {
  private static activeDownloads: Map<string, boolean> = new Map();
  private static activeResumables: Map<string, any> = new Map();

  public static isMahSurahAvailable(surah: number): boolean {
    return Boolean(MAH_SURAH_AUDIO[surah]);
  }

  public static getEffectiveRemoteBaseUrl(reciter: ReciterConfig, surah: number): string {
    if (reciter.id === 'mah' && !MAH_SURAH_AUDIO[surah]) {
      return MAH_FALLBACK_RECITER_URL;
    }
    return reciter.url;
  }

  public static async ensureDirectoryExists(dirUri: string): Promise<void> {
    if (Platform.OS === 'web') return;
    try {
      const dirInfo = await FS.getInfoAsync(dirUri);
      if (!dirInfo.exists) {
        await FS.makeDirectoryAsync(dirUri, { intermediates: true });
      }
    } catch {
      try {
        await FS.makeDirectoryAsync(dirUri, { intermediates: true });
      } catch {
        // Ignore if directory already exists
      }
    }
  }

  public static getSurahDir(reciterId: string, surah: number): string {
    return `${resolveBaseAudioDir()}${reciterId}/${surah}/`;
  }

  public static getLocalFilePath(reciterId: string, surah: number, ayah: number): string {
    const isMah = reciterId === 'mah';
    const mahFile = isMah ? MAH_SURAH_AUDIO[surah] : undefined;
    if (isMah && mahFile) {
      return `${this.getSurahDir(reciterId, surah)}${mahFile}`;
    }
    return `${this.getSurahDir(reciterId, surah)}${padZero(surah)}${padZero(ayah)}.mp3`;
  }

  public static async getLocalAudioUri(reciterId: string, surah: number, ayah: number): Promise<string | null> {
    if (Platform.OS === 'web') return null;
    try {
      const localPath = this.getLocalFilePath(reciterId, surah, ayah);
      const info = await FS.getInfoAsync(localPath);
      if (info && info.exists && (!info.size || info.size > 1000)) {
        return info.uri || localPath;
      }
    } catch {
      // Fallback to remote stream
    }
    return null;
  }

  public static async isSurahDownloaded(reciterId: string, surah: number, numberOfAyahs: number): Promise<boolean> {
    if (Platform.OS === 'web') return false;
    try {
      const isMah = reciterId === 'mah';
      const mahFile = isMah ? MAH_SURAH_AUDIO[surah] : undefined;
      if (isMah && mahFile) {
        const localPath = `${this.getSurahDir(reciterId, surah)}${mahFile}`;
        const info = await FS.getInfoAsync(localPath);
        return Boolean(info && info.exists && (!info.size || info.size > 5000));
      }

      const surahDir = this.getSurahDir(reciterId, surah);
      const dirInfo = await FS.getInfoAsync(surahDir);
      if (!dirInfo || !dirInfo.exists) return false;

      const total = numberOfAyahs || 7;
      const firstAyah = `${surahDir}${padZero(surah)}${padZero(1)}.mp3`;
      const lastAyah = `${surahDir}${padZero(surah)}${padZero(total)}.mp3`;
      const [firstInfo, lastInfo] = await Promise.all([
        FS.getInfoAsync(firstAyah),
        FS.getInfoAsync(lastAyah),
      ]);

      return Boolean(
        firstInfo && firstInfo.exists && (!firstInfo.size || firstInfo.size > 1000) &&
        lastInfo && lastInfo.exists && (!lastInfo.size || lastInfo.size > 1000)
      );
    } catch {
      return false;
    }
  }

  public static async getDownloadedSurahsList(reciterId: string, allSurahs: { number: number; numberOfAyahs?: number; verses?: number }[]): Promise<number[]> {
    if (Platform.OS === 'web') return [];
    const downloaded: number[] = [];
    try {
      const checks = await Promise.all(
        allSurahs.map(async (s) => {
          const ok = await this.isSurahDownloaded(reciterId, s.number, s.numberOfAyahs || s.verses || 7);
          return ok ? s.number : null;
        })
      );
      for (const num of checks) {
        if (num !== null) downloaded.push(num);
      }
    } catch {
      // Ignore errors
    }
    return downloaded;
  }

  public static cancelDownload(reciterId: string, surah: number): void {
    const key = `${reciterId}_${surah}`;
    this.activeDownloads.set(key, false);
    const resumable = this.activeResumables.get(key);
    if (resumable && typeof resumable.pauseAsync === 'function') {
      resumable.pauseAsync().catch(() => {});
    }
    this.activeResumables.delete(key);
  }

  private static async downloadSingleFileWithRetry(
    remoteUrl: string,
    localPath: string,
    downloadKey?: string,
    onByteProgress?: (written: number, total: number) => void,
    retries: number = 2
  ): Promise<void> {
    let lastError: any = null;
    for (let attempt = 0; attempt <= retries; attempt++) {
      try {
        const tmpPath = `${localPath}.tmp`;
        try {
          await FS.deleteAsync(tmpPath, { idempotent: true });
        } catch {}

        if (onByteProgress && typeof FS.createDownloadResumable === 'function') {
          const resumable = FS.createDownloadResumable(
            remoteUrl,
            tmpPath,
            {},
            (prog: { totalBytesWritten: number; totalBytesExpectedToWrite: number }) => {
              if (prog.totalBytesExpectedToWrite > 0) {
                onByteProgress(prog.totalBytesWritten, prog.totalBytesExpectedToWrite);
              }
            }
          );
          if (downloadKey) {
            this.activeResumables.set(downloadKey, resumable);
          }
          const result = await resumable.downloadAsync();
          if (downloadKey) {
            this.activeResumables.delete(downloadKey);
          }
          if (!result || (result.status && result.status >= 400)) {
            throw new Error(`HTTP status ${result?.status || 'unknown'} for ${remoteUrl}`);
          }
        } else {
          const result = await FS.downloadAsync(remoteUrl, tmpPath);
          if (!result || (result.status && result.status >= 400)) {
            throw new Error(`HTTP status ${result?.status || 'unknown'} for ${remoteUrl}`);
          }
        }

        const info = await FS.getInfoAsync(tmpPath);
        if (!info || !info.exists || (info.size !== undefined && info.size < 500)) {
          throw new Error('Downloaded file is empty or corrupted');
        }

        try {
          await FS.deleteAsync(localPath, { idempotent: true });
        } catch {}
        await FS.moveAsync({ from: tmpPath, to: localPath });
        return;
      } catch (err) {
        lastError = err;
        try {
          await FS.deleteAsync(`${localPath}.tmp`, { idempotent: true });
        } catch {}
      }
    }
    throw lastError || new Error(`Failed to download ${remoteUrl}`);
  }

  public static async downloadSurah(
    reciter: ReciterConfig,
    surah: number,
    numberOfAyahs: number,
    onProgress?: (progress: DownloadProgress) => void
  ): Promise<boolean> {
    if (Platform.OS === 'web') {
      if (onProgress) {
        onProgress({
          surahNumber: surah,
          reciterId: reciter.id,
          totalFiles: numberOfAyahs,
          downloadedFiles: 0,
          percent: 0,
          status: 'error',
          errorMessage: 'Offline download requires Android/iOS device storage.',
        });
      }
      return false;
    }

    const downloadKey = `${reciter.id}_${surah}`;
    this.activeDownloads.set(downloadKey, true);

    const surahDir = this.getSurahDir(reciter.id, surah);
    await this.ensureDirectoryExists(surahDir);

    try {
      const isMah = reciter.id === 'mah';
      const mahFile = isMah ? MAH_SURAH_AUDIO[surah] : undefined;

      if (isMah && mahFile) {
        const remoteUrl = `https://raw.githubusercontent.com/ihyatafsir/mah-audio/main/${mahFile}`;
        const localPath = `${surahDir}${mahFile}`;

        if (onProgress) {
          onProgress({
            surahNumber: surah,
            reciterId: reciter.id,
            totalFiles: 1,
            downloadedFiles: 0,
            percent: 1,
            status: 'downloading',
          });
        }

        await this.downloadSingleFileWithRetry(
          remoteUrl,
          localPath,
          downloadKey,
          (written, total) => {
            if (onProgress && this.activeDownloads.get(downloadKey) !== false) {
              const pct = Math.min(99, Math.max(1, Math.round((written / total) * 100)));
              onProgress({
                surahNumber: surah,
                reciterId: reciter.id,
                totalFiles: 1,
                downloadedFiles: 0,
                percent: pct,
                status: 'downloading',
              });
            }
          }
        );

        if (onProgress) {
          onProgress({
            surahNumber: surah,
            reciterId: reciter.id,
            totalFiles: 1,
            downloadedFiles: 1,
            percent: 100,
            status: 'completed',
          });
        }
        return true;
      }

      // Standard multi-ayah download with concurrent batching (4 parallel streams)
      const totalAyahs = numberOfAyahs || 7;
      const baseUrl = this.getEffectiveRemoteBaseUrl(reciter, surah);
      let completedCount = 0;

      if (onProgress) {
        onProgress({
          surahNumber: surah,
          reciterId: reciter.id,
          totalFiles: totalAyahs,
          downloadedFiles: 0,
          percent: 0,
          status: 'downloading',
        });
      }

      const CONCURRENCY = 4;
      const ayahQueue: number[] = [];
      for (let a = 1; a <= totalAyahs; a++) {
        ayahQueue.push(a);
      }

      let cursor = 0;
      let aborted = false;

      const worker = async () => {
        while (cursor < ayahQueue.length) {
          if (this.activeDownloads.get(downloadKey) === false) {
            aborted = true;
            return;
          }
          const myIndex = cursor++;
          if (myIndex >= ayahQueue.length) return;
          const ayah = ayahQueue[myIndex];

          const remoteUrl = `${baseUrl}${padZero(surah)}${padZero(ayah)}.mp3`;
          const localPath = `${surahDir}${padZero(surah)}${padZero(ayah)}.mp3`;

          const fileInfo = await FS.getInfoAsync(localPath);
          if (!fileInfo || !fileInfo.exists || (fileInfo.size !== undefined && fileInfo.size < 1000)) {
            await this.downloadSingleFileWithRetry(remoteUrl, localPath);
          }

          completedCount++;
          if (onProgress && this.activeDownloads.get(downloadKey) !== false) {
            onProgress({
              surahNumber: surah,
              reciterId: reciter.id,
              totalFiles: totalAyahs,
              downloadedFiles: completedCount,
              percent: Math.round((completedCount / totalAyahs) * 100),
              status: completedCount === totalAyahs ? 'completed' : 'downloading',
            });
          }
        }
      };

      const workers = Array.from({ length: Math.min(CONCURRENCY, totalAyahs) }, () => worker());
      await Promise.all(workers);

      if (aborted || this.activeDownloads.get(downloadKey) === false) {
        if (onProgress) {
          onProgress({
            surahNumber: surah,
            reciterId: reciter.id,
            totalFiles: totalAyahs,
            downloadedFiles: completedCount,
            percent: Math.round((completedCount / totalAyahs) * 100),
            status: 'idle',
          });
        }
        return false;
      }

      return true;
    } catch (error: any) {
      if (onProgress) {
        onProgress({
          surahNumber: surah,
          reciterId: reciter.id,
          totalFiles: numberOfAyahs,
          downloadedFiles: 0,
          percent: 0,
          status: 'error',
          errorMessage: error?.message || 'Download failed',
        });
      }
      return false;
    } finally {
      this.activeDownloads.delete(downloadKey);
      this.activeResumables.delete(downloadKey);
    }
  }

  public static async deleteSurahAudio(reciterId: string, surah: number): Promise<void> {
    if (Platform.OS === 'web') return;
    try {
      const surahDir = this.getSurahDir(reciterId, surah);
      const dirInfo = await FS.getInfoAsync(surahDir);
      if (dirInfo && dirInfo.exists) {
        await FS.deleteAsync(surahDir, { idempotent: true });
      }
    } catch {}
  }

  public static async getStorageUsage(): Promise<{ usedBytes: number; formatted: string }> {
    if (Platform.OS === 'web') return { usedBytes: 0, formatted: '0 MB' };
    try {
      const audioDir = resolveBaseAudioDir();
      const dirInfo = await FS.getInfoAsync(audioDir);
      if (!dirInfo || !dirInfo.exists) {
        return { usedBytes: 0, formatted: '0 MB' };
      }

      let totalBytes = 0;
      const reciterDirs: string[] = (await FS.readDirectoryAsync(audioDir)) || [];
      for (const rDir of reciterDirs) {
        const rPath = `${audioDir}${rDir}/`;
        const surahDirs: string[] = (await FS.readDirectoryAsync(rPath).catch(() => [])) || [];
        for (const sDir of surahDirs) {
          const sPath = `${rPath}${sDir}/`;
          const files: string[] = (await FS.readDirectoryAsync(sPath).catch(() => [])) || [];
          for (const f of files) {
            const fInfo = await FS.getInfoAsync(`${sPath}${f}`).catch(() => null);
            if (fInfo && fInfo.exists && fInfo.size) {
              totalBytes += fInfo.size;
            }
          }
        }
      }

      const mb = totalBytes / (1024 * 1024);
      const formatted = mb >= 1 ? `${mb.toFixed(1)} MB` : totalBytes > 0 ? `${Math.round(totalBytes / 1024)} KB` : '0 MB';
      return { usedBytes: totalBytes, formatted };
    } catch {
      return { usedBytes: 0, formatted: '0 MB' };
    }
  }
}
