import { NativeEventEmitter, NativeModules, Platform } from 'react-native';
import { RECITERS } from '../hooks/useQuranAudio';
import { OfflineAudioService } from './offlineAudioService';
import mahVerseTimingsData from '../../assets/mah_verse_timings.json';

export interface FingerAudioStateEvent {
  ayah: number;
  positionMs: number;
  rate: number;
  isPlaying: boolean;
  isBuffering: boolean;
  waitingForNextWord?: boolean;
  autoAdvanced?: boolean;
}

const MAH_SURAH_AUDIO: { [surah: number]: string } = {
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

const mahTimingsMap = (mahVerseTimingsData as unknown) as { [surah: string]: [number, number, number][] };

function padZero(num: number, size = 3): string {
  let s = String(num);
  while (s.length < size) s = '0' + s;
  return s;
}

interface ResolvedVerseAudio {
  uri: string;
  baseOffsetMs: number;
  verseDurationMs: number;
}

async function resolveVerseAudioSpec(
  reciterId: string,
  surah: number,
  ayah: number,
  fallbackDurationMs = 6000
): Promise<ResolvedVerseAudio> {
  const localUri = await OfflineAudioService.getLocalAudioUri(reciterId, surah, ayah);
  const isMah = reciterId === 'mah';
  const mahFile = isMah ? MAH_SURAH_AUDIO[surah] : undefined;
  const mahTimings = isMah ? mahTimingsMap[String(surah)] : undefined;

  if (isMah && mahFile && mahTimings) {
    const entry = mahTimings.find(t => t[0] === ayah);
    const baseOffsetMs = entry ? entry[1] : 0;
    const verseDurationMs = entry ? Math.max(1000, entry[2] - entry[1]) : fallbackDurationMs;
    const uri = localUri || `https://raw.githubusercontent.com/ihyatafsir/mah-audio/main/${mahFile}`;
    return { uri, baseOffsetMs, verseDurationMs };
  }

  const reciter = RECITERS.find(r => r.id === reciterId) || RECITERS[0];
  const baseUrl = OfflineAudioService.getEffectiveRemoteBaseUrl(reciter, surah);
  const uri = localUri || `${baseUrl}${padZero(surah)}${padZero(ayah)}.mp3`;
  return { uri, baseOffsetMs: 0, verseDurationMs: Math.max(1000, fallbackDurationMs) };
}

class FingerFollowService {
  private emitter: NativeEventEmitter | null = null;
  private activeKey: string | null = null;
  private prepareSeq = 0;

  public isNativeAvailable(): boolean {
    return Platform.OS === 'android' && Boolean(NativeModules.FingerFollowAudio);
  }

  public hasActiveVerse(): boolean {
    return this.activeKey !== null;
  }

  public subscribe(listener: (ev: FingerAudioStateEvent) => void): () => void {
    if (!this.isNativeAvailable()) {
      return () => {};
    }
    if (!this.emitter) {
      this.emitter = new NativeEventEmitter(NativeModules.FingerFollowAudio);
    }
    const sub = this.emitter.addListener('AynFingerAudioState', listener);
    return () => sub.remove();
  }

  public syncAutoAdvancedAyah(reciterId: string, surah: number, newAyah: number, totalAyahs: number): void {
    if (!this.isNativeAvailable()) return;
    this.activeKey = `${reciterId}:${surah}:${newAyah}`;
    const nextAyah = newAyah < totalAyahs ? newAyah + 1 : -1;
    if (nextAyah > 0) {
      resolveVerseAudioSpec(reciterId, surah, nextAyah, 5000)
        .then((nextSpec) => {
          if (this.activeKey === `${reciterId}:${surah}:${newAyah}`) {
            NativeModules.FingerFollowAudio.preloadNextVerse(
              nextSpec.uri,
              nextAyah,
              nextSpec.baseOffsetMs,
              nextSpec.verseDurationMs
            );
          }
        })
        .catch(() => {});
    } else {
      try {
        NativeModules.FingerFollowAudio.preloadNextVerse(null, -1, 0, 5000);
      } catch {
        // Non-fatal
      }
    }
  }

  public async ensureVerseLoaded(
    reciterId: string,
    surah: number,
    ayah: number,
    totalAyahs: number,
    verseDurationMs: number,
    nextVerseDurationMs: number,
    wordStartMs: number,
    wordEndMs: number,
    wordIdx: number
  ): Promise<boolean> {
    if (!this.isNativeAvailable()) return false;
    const key = `${reciterId}:${surah}:${ayah}`;
    if (this.activeKey === key) return false;

    const seq = ++this.prepareSeq;
    const curSpec = await resolveVerseAudioSpec(reciterId, surah, ayah, verseDurationMs);
    let nextSpec: ResolvedVerseAudio | null = null;
    const nextAyah = ayah < totalAyahs ? ayah + 1 : -1;
    if (nextAyah > 0) {
      nextSpec = await resolveVerseAudioSpec(reciterId, surah, nextAyah, nextVerseDurationMs);
    }

    if (seq !== this.prepareSeq) return false;
    this.activeKey = key;

    try {
      await NativeModules.FingerFollowAudio.prepareVerse(
        curSpec.uri,
        ayah,
        curSpec.baseOffsetMs,
        curSpec.verseDurationMs,
        nextSpec ? nextSpec.uri : null,
        nextAyah,
        nextSpec ? nextSpec.baseOffsetMs : 0,
        nextSpec ? nextSpec.verseDurationMs : 5000,
        wordStartMs,
        wordEndMs,
        wordIdx
      );
      return true;
    } catch (err) {
      console.warn('[FingerFollowService] prepareVerse error:', err);
      return false;
    }
  }

  public updateFingerWord(
    ayah: number,
    wordIdx: number,
    wordStartMs: number,
    wordEndMs: number,
    fingerDown: boolean,
    isNewTouch: boolean
  ): void {
    if (!this.isNativeAvailable()) return;
    try {
      NativeModules.FingerFollowAudio.updateFingerWord(
        ayah,
        wordIdx,
        wordStartMs,
        wordEndMs,
        fingerDown,
        isNewTouch
      );
    } catch {
      // Non-fatal
    }
  }

  public async stop(): Promise<void> {
    this.prepareSeq++;
    this.activeKey = null;
    if (!this.isNativeAvailable()) return;
    try {
      await NativeModules.FingerFollowAudio.stopFingerFollow();
    } catch {
      // Non-fatal
    }
  }
}

export const fingerFollowService = new FingerFollowService();
