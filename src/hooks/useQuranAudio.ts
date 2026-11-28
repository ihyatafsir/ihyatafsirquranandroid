import { useState, useRef, useEffect, useCallback } from 'react';
import { Audio, AVPlaybackStatus } from 'expo-av';
import { mediaNotificationService } from '../services/mediaNotificationService';
import { OfflineAudioService } from '../services/offlineAudioService';
import { stopIsolatedWordAudio } from '../utils/audioPhonetics';
import { ReciterConfig, SurahMetadata } from '../types/quran';
import mahVerseTimingsData from '../../assets/mah_verse_timings.json';

export const RECITERS: ReciterConfig[] = [
  { id: 'abdulbasit', name: 'Abdul Basit (Murattal)', url: 'https://everyayah.com/data/Abdul_Basit_Murattal_192kbps/', narration: 'hafs', letterSync: true },
  { id: 'abdulbasit_mujawwad', name: 'Abdul Basit (Mujawwad - تجويد)', url: 'https://everyayah.com/data/Abdul_Basit_Mujawwad_128kbps/', narration: 'hafs', letterSync: true },
  { id: 'abdulbasit_warsh', name: 'Abdul Basit (Warsh - ورش)', url: 'https://everyayah.com/data/warsh/warsh_Abdul_Basit_128kbps/', narration: 'warsh', letterSync: true },
  { id: 'minshawi', name: 'Mohamed Siddiq Al-Minshawi', url: 'https://everyayah.com/data/Minshawy_Murattal_128kbps/', narration: 'hafs', letterSync: true },
  { id: 'mah', name: 'Mohammad Ahmed Hussein (محمد أحمد حسين - MAH)', url: 'https://raw.githubusercontent.com/ihyatafsir/mah-audio/main/', narration: 'hafs', letterSync: true },
];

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

function padZero(num: number, size: number = 3): string {
  let s = String(num);
  while (s.length < size) s = '0' + s;
  return s;
}

export function useQuranAudio(selectedReciterId: string = 'abdulbasit') {
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTimeMs, setCurrentTimeMs] = useState(0);
  const [durationMs, setDurationMs] = useState(0);
  const [currentVerseKey, setCurrentVerseKey] = useState<string | null>(null);
  const [isAyahLooping, setIsAyahLooping] = useState(false);
  const [ayahRepeatTarget, setAyahRepeatTarget] = useState<0 | 3 | 5>(0);
  const [playbackSpeed, setPlaybackSpeed] = useState<number>(1.0);

  const soundRef = useRef<Audio.Sound | null>(null);
  const activeSurahRef = useRef<number>(1);
  const activeAyahRef = useRef<number>(1);
  const totalAyahsRef = useRef<number>(7);
  const isLoopingRef = useRef<boolean>(false);
  const ayahRepeatTargetRef = useRef<0 | 3 | 5>(0);
  const loopCountDoneRef = useRef<number>(0);
  const loadedSurahFileRef = useRef<string | null>(null);
  const prevReciterRef = useRef<string>(selectedReciterId);
  const isPlayingRef = useRef<boolean>(false);
  const selectedReciterRef = useRef<string>(selectedReciterId);
  const isTransitioningRef = useRef<boolean>(false);
  const playRequestSeqRef = useRef<number>(0);
  const lastLoopSeekTimeRef = useRef<number>(0);
  const playbackRateRef = useRef<number>(playbackSpeed);
  const lastStatusPosRef = useRef<number>(0);
  const lastStatusTimestampRef = useRef<number>(0);
  const currentDurationRef = useRef<number>(0);

  useEffect(() => {
    selectedReciterRef.current = selectedReciterId;
  }, [selectedReciterId]);

  useEffect(() => {
    playbackRateRef.current = playbackSpeed;
  }, [playbackSpeed]);

  useEffect(() => {
    isLoopingRef.current = isAyahLooping;
  }, [isAyahLooping]);

  useEffect(() => {
    isPlayingRef.current = isPlaying;
    if (isPlaying) {
      lastStatusTimestampRef.current = Date.now();
    }
  }, [isPlaying]);

  // High-frequency 25ms (40 FPS) smooth clock interpolation between Android MediaPlayer status callbacks
  useEffect(() => {
    if (!isPlaying) return;
    const interval = setInterval(() => {
      if (!isPlayingRef.current || isTransitioningRef.current) return;
      const now = Date.now();
      const elapsed = (now - lastStatusTimestampRef.current) * playbackRateRef.current;
      if (elapsed > 16 && elapsed < 250) {
        const nextTime = lastStatusPosRef.current + elapsed;
        const maxDur = currentDurationRef.current;
        if (maxDur <= 0 || nextTime <= maxDur) {
          setCurrentTimeMs(Math.round(nextTime));
        }
      }
    }, 25);
    return () => clearInterval(interval);
  }, [isPlaying]);

  useEffect(() => {
    const setupAudio = async () => {
      try {
        await Audio.setAudioModeAsync({
          playsInSilentModeIOS: true,
          staysActiveInBackground: true,
          shouldDuckAndroid: true,
          playThroughEarpieceAndroid: false,
        });
      } catch (err) {
        console.warn('Failed to set audio mode:', err);
      }
    };
    setupAudio();

    return () => {
      if (soundRef.current) {
        soundRef.current.unloadAsync().catch(() => {});
      }
      mediaNotificationService.clear();
    };
  }, []);

  const onPlaybackStatusUpdate = (status: AVPlaybackStatus) => {
    if (!status.isLoaded) {
      if ('error' in status && status.error) {
        setIsPlaying(false);
      }
      return;
    }

    const curReciterId = selectedReciterRef.current;
    const isMah = curReciterId === 'mah';
    const mahFile = isMah ? MAH_SURAH_AUDIO[activeSurahRef.current] : undefined;
    const mahTimings = isMah ? mahTimingsMap[String(activeSurahRef.current)] : undefined;

    let versePos = status.positionMillis || 0;

    if (isMah && mahFile && mahTimings && mahTimings.length > 0) {
      const pos = status.positionMillis || 0;

      // 1. If single-Ayah looping is enabled, loop strictly within the active Ayah bounds
      if (isLoopingRef.current) {
        const targetAyahTiming = mahTimings.find(t => t[0] === activeAyahRef.current);
        if (targetAyahTiming) {
          const start = targetAyahTiming[1];
          const end = targetAyahTiming[2];
          const dur = Math.max(1000, end - start);
          currentDurationRef.current = dur;
          setDurationMs(dur);

          if (pos >= end) {
            const target = ayahRepeatTargetRef.current;
            const shouldLoopAgain = target === 0 || loopCountDoneRef.current + 1 < target;
            if (shouldLoopAgain) {
              const now = Date.now();
              if (now - lastLoopSeekTimeRef.current > 400 && soundRef.current) {
                lastLoopSeekTimeRef.current = now;
                loopCountDoneRef.current += 1;
                soundRef.current.setPositionAsync(start).catch(() => {});
              }
              versePos = 0;
              lastStatusPosRef.current = 0;
              lastStatusTimestampRef.current = Date.now();
              setCurrentTimeMs(0);
              return;
            }
            // Completed target repeats: reset counter and let continuous playback advance
            loopCountDoneRef.current = 0;
          } else {
            versePos = Math.max(0, pos - start);
            lastStatusPosRef.current = versePos;
            lastStatusTimestampRef.current = Date.now();
            setCurrentTimeMs(versePos);
            return;
          }
        }
      }

      // 2. Normal continuous full-Surah playback: NEVER call setPositionAsync or playVerse on verse boundaries!
      // Let Android MediaPlayer stream continuously without seek interruptions.
      const lastAyahTiming = mahTimings[mahTimings.length - 1];
      if (lastAyahTiming && pos >= lastAyahTiming[2] + 300) {
        if (!isTransitioningRef.current) {
          isTransitioningRef.current = true;
          stopAudio().finally(() => {
            isTransitioningRef.current = false;
          });
        }
        return;
      }

      if (pos < mahTimings[0][1]) {
        versePos = 0;
        const dur = Math.max(1000, mahTimings[0][2] - mahTimings[0][1]);
        currentDurationRef.current = dur;
        setDurationMs(dur);
        if (activeAyahRef.current !== mahTimings[0][0]) {
          activeAyahRef.current = mahTimings[0][0];
          setCurrentVerseKey(`${activeSurahRef.current}:${mahTimings[0][0]}`);
        }
      } else {
        const curAyah = mahTimings.find(t => pos >= t[1] && pos < t[2])
                     || mahTimings.filter(t => pos >= t[1]).pop()
                     || mahTimings[0];
        if (curAyah) {
          versePos = Math.max(0, pos - curAyah[1]);
          const dur = Math.max(1000, curAyah[2] - curAyah[1]);
          currentDurationRef.current = dur;
          setDurationMs(dur);
          if (curAyah[0] !== activeAyahRef.current) {
            activeAyahRef.current = curAyah[0];
            setCurrentVerseKey(`${activeSurahRef.current}:${curAyah[0]}`);
            const reciter = RECITERS.find(r => r.id === curReciterId) || RECITERS[0];
            mediaNotificationService.updateMetadata({
              surahNumber: activeSurahRef.current,
              surahName: `سورة ${activeSurahRef.current}`,
              ayahNumber: curAyah[0],
              reciterName: reciter.name,
              isPlaying: status.isPlaying,
            });
          }
        }
      }
    } else {
      const dur = status.durationMillis || 0;
      currentDurationRef.current = dur;
      setDurationMs(dur);
    }

    lastStatusPosRef.current = versePos;
    lastStatusTimestampRef.current = Date.now();
    setCurrentTimeMs(versePos);

    if (status.didJustFinish) {
      handleVerseFinished();
    }
  };

  const handleVerseFinished = () => {
    if (isTransitioningRef.current) return;
    isTransitioningRef.current = true;

    const curReciterId = selectedReciterRef.current;
    const isMah = curReciterId === 'mah';
    const mahFile = isMah ? MAH_SURAH_AUDIO[activeSurahRef.current] : undefined;

    // If a full-Surah MAH file finished completely at the end of the track:
    if (isMah && mahFile && !isLoopingRef.current) {
      setIsPlaying(false);
      setCurrentTimeMs(0);
      setCurrentVerseKey(null);
      mediaNotificationService.setPlaybackState(false);
      isTransitioningRef.current = false;
      return;
    }

    const target = ayahRepeatTargetRef.current;
    const shouldRepeatSame =
      isLoopingRef.current && (target === 0 || loopCountDoneRef.current + 1 < target);

    if (shouldRepeatSame) {
      loopCountDoneRef.current += 1;
      playVerse(activeSurahRef.current, activeAyahRef.current).finally(() => {
        isTransitioningRef.current = false;
      });
    } else {
      loopCountDoneRef.current = 0;
      if (activeAyahRef.current < totalAyahsRef.current) {
        playVerse(activeSurahRef.current, activeAyahRef.current + 1).finally(() => {
          isTransitioningRef.current = false;
        });
      } else {
        setIsPlaying(false);
        setCurrentTimeMs(0);
        setCurrentVerseKey(null);
        mediaNotificationService.setPlaybackState(false);
        isTransitioningRef.current = false;
      }
    }
  };

  const playVerse = useCallback(async (surah: number, ayah: number, surahMeta?: SurahMetadata, startOffsetMs?: number) => {
    const reqId = ++playRequestSeqRef.current;
    try {
      stopIsolatedWordAudio().catch(() => {});
      activeSurahRef.current = surah;
      activeAyahRef.current = ayah;
      if (surahMeta) {
        totalAyahsRef.current = surahMeta.numberOfAyahs || 7;
      }

      const isMah = selectedReciterId === 'mah';
      const mahFile = isMah ? MAH_SURAH_AUDIO[surah] : undefined;
      const mahTimings = isMah ? mahTimingsMap[String(surah)] : undefined;

      // Immediately stop & unload any previous sound unless we are reusing the exact same loaded MAH Surah file
      if (soundRef.current && !(isMah && mahFile && loadedSurahFileRef.current && loadedSurahFileRef.current.endsWith(mahFile))) {
        const prevSound = soundRef.current;
        soundRef.current = null;
        loadedSurahFileRef.current = null;
        await prevSound.stopAsync().catch(() => {});
        await prevSound.unloadAsync().catch(() => {});
      }

      // Check for offline local audio first
      const localUri = await OfflineAudioService.getLocalAudioUri(selectedReciterId, surah, ayah);
      if (reqId !== playRequestSeqRef.current) return;

      if (isMah && mahFile && mahTimings) {
        const targetAyahTiming = mahTimings.find(t => t[0] === ayah);
        const ayahStartMs = targetAyahTiming ? targetAyahTiming[1] : 0;
        const ayahEndMs = targetAyahTiming ? targetAyahTiming[2] : ayahStartMs + 5000;
        const startMs = ayahStartMs + (startOffsetMs || 0);
        setDurationMs(Math.max(1000, ayahEndMs - ayahStartMs));

        if (soundRef.current && loadedSurahFileRef.current === (localUri || mahFile)) {
          await soundRef.current.setPositionAsync(startMs);
          await soundRef.current.playAsync();
          setIsPlaying(true);
          setCurrentVerseKey(`${surah}:${ayah}`);
          return;
        }

        if (soundRef.current) {
          const prevSound = soundRef.current;
          soundRef.current = null;
          await prevSound.stopAsync().catch(() => {});
          await prevSound.unloadAsync().catch(() => {});
        }

        const audioSourceUri = localUri || `https://raw.githubusercontent.com/ihyatafsir/mah-audio/main/${mahFile}`;
        loadedSurahFileRef.current = localUri || mahFile;

        const { sound } = await Audio.Sound.createAsync(
          { uri: audioSourceUri },
          { shouldPlay: true, positionMillis: startMs, rate: playbackSpeed, progressUpdateIntervalMillis: 30 },
          onPlaybackStatusUpdate
        );

        if (reqId !== playRequestSeqRef.current) {
          await sound.stopAsync().catch(() => {});
          await sound.unloadAsync().catch(() => {});
          return;
        }

        soundRef.current = sound;
        setIsPlaying(true);
        setCurrentVerseKey(`${surah}:${ayah}`);

        const reciter = RECITERS.find(r => r.id === selectedReciterId) || RECITERS[0];
        mediaNotificationService.updateMetadata({
          surahNumber: surah,
          surahName: surahMeta ? surahMeta.name : `سورة ${surah}`,
          ayahNumber: ayah,
          reciterName: reciter.name,
          isPlaying: true,
        });
        return;
      }

      // Standard EveryAyah reciters (or fallback)
      if (soundRef.current) {
        const prevSound = soundRef.current;
        soundRef.current = null;
        await prevSound.stopAsync().catch(() => {});
        await prevSound.unloadAsync().catch(() => {});
      }
      loadedSurahFileRef.current = null;

      const reciter = RECITERS.find(r => r.id === selectedReciterId) || RECITERS[0];
      const baseUrl = OfflineAudioService.getEffectiveRemoteBaseUrl(reciter, surah);
      const audioSourceUri = localUri || `${baseUrl}${padZero(surah)}${padZero(ayah)}.mp3`;
      const startMs = startOffsetMs || 0;

      const { sound } = await Audio.Sound.createAsync(
        { uri: audioSourceUri },
        { shouldPlay: true, positionMillis: startMs, rate: playbackSpeed, progressUpdateIntervalMillis: 30 },
        onPlaybackStatusUpdate
      );

      if (reqId !== playRequestSeqRef.current) {
        await sound.stopAsync().catch(() => {});
        await sound.unloadAsync().catch(() => {});
        return;
      }

      soundRef.current = sound;
      setIsPlaying(true);
      setCurrentVerseKey(`${surah}:${ayah}`);

      mediaNotificationService.updateMetadata({
        surahNumber: surah,
        surahName: surahMeta ? surahMeta.name : `سورة ${surah}`,
        ayahNumber: ayah,
        reciterName: reciter.name,
        isPlaying: true,
      });
    } catch {
      if (reqId === playRequestSeqRef.current) {
        setIsPlaying(false);
      }
    }
  }, [selectedReciterId, playbackSpeed]);

  // Handle live reciter switch seamlessly
  useEffect(() => {
    if (prevReciterRef.current !== selectedReciterId) {
      prevReciterRef.current = selectedReciterId;
      if (isPlayingRef.current) {
        playVerse(activeSurahRef.current, activeAyahRef.current);
      } else if (soundRef.current) {
        playRequestSeqRef.current++;
        const prevSound = soundRef.current;
        soundRef.current = null;
        loadedSurahFileRef.current = null;
        prevSound.stopAsync().catch(() => {});
        prevSound.unloadAsync().catch(() => {});
        setCurrentTimeMs(0);
      }
    }
  }, [selectedReciterId, playVerse]);

  const pauseAudio = async () => {
    playRequestSeqRef.current++;
    if (soundRef.current) {
      await soundRef.current.pauseAsync();
      setIsPlaying(false);
      mediaNotificationService.setPlaybackState(false);
    }
  };

  const resumeAudio = async () => {
    stopIsolatedWordAudio().catch(() => {});
    if (soundRef.current) {
      await soundRef.current.playAsync();
      setIsPlaying(true);
      mediaNotificationService.setPlaybackState(true);
    } else {
      playVerse(activeSurahRef.current, activeAyahRef.current);
    }
  };

  const stopAudio = async () => {
    playRequestSeqRef.current++;
    stopIsolatedWordAudio().catch(() => {});
    if (soundRef.current) {
      const prevSound = soundRef.current;
      soundRef.current = null;
      await prevSound.stopAsync().catch(() => {});
      await prevSound.unloadAsync().catch(() => {});
    }
    loadedSurahFileRef.current = null;
    setIsPlaying(false);
    setCurrentTimeMs(0);
    setCurrentVerseKey(null);
    mediaNotificationService.setPlaybackState(false);
  };

  const seekRelative = async (deltaMs: number) => {
    if (soundRef.current) {
      const st = await soundRef.current.getStatusAsync();
      if (st.isLoaded) {
        const isMah = selectedReciterId === 'mah';
        const mahFile = isMah ? MAH_SURAH_AUDIO[activeSurahRef.current] : undefined;
        const mahTimings = isMah ? mahTimingsMap[String(activeSurahRef.current)] : undefined;
        if (isMah && mahFile && mahTimings && mahTimings.length > 0) {
          const curAyahTiming = mahTimings.find(t => t[0] === activeAyahRef.current);
          if (curAyahTiming) {
            const minPos = curAyahTiming[1];
            const maxPos = Math.max(minPos, curAyahTiming[2] - 100);
            const nextPos = Math.max(minPos, Math.min(maxPos, (st.positionMillis || minPos) + deltaMs));
            await soundRef.current.setPositionAsync(nextPos);
            return;
          }
        }
        const nextPos = Math.max(0, Math.min(st.durationMillis || 0, (st.positionMillis || 0) + deltaMs));
        await soundRef.current.setPositionAsync(nextPos);
      }
    }
  };

  const seekToMs = async (targetMs: number) => {
    if (soundRef.current) {
      try {
        let absPos = targetMs;
        if (selectedReciterId === 'mah') {
          const mahTimings = mahTimingsMap[String(activeSurahRef.current)];
          if (mahTimings && mahTimings.length > 0) {
            const curAyahTiming = mahTimings.find(t => t[0] === activeAyahRef.current);
            if (curAyahTiming) {
              absPos = curAyahTiming[1] + targetMs;
            }
          }
        }
        await soundRef.current.setPositionAsync(Math.max(0, absPos));
      } catch (seekErr) {
        console.warn("Audio setPositionAsync error:", seekErr);
      }
    }
  };

  const toggleAyahLoop = () => {
    loopCountDoneRef.current = 0;
    if (!isLoopingRef.current) {
      isLoopingRef.current = true;
      ayahRepeatTargetRef.current = 0;
      setIsAyahLooping(true);
      setAyahRepeatTarget(0);
    } else if (ayahRepeatTargetRef.current === 0) {
      ayahRepeatTargetRef.current = 3;
      setAyahRepeatTarget(3);
    } else if (ayahRepeatTargetRef.current === 3) {
      ayahRepeatTargetRef.current = 5;
      setAyahRepeatTarget(5);
    } else {
      isLoopingRef.current = false;
      ayahRepeatTargetRef.current = 0;
      setIsAyahLooping(false);
      setAyahRepeatTarget(0);
    }
  };

  const cyclePlaybackSpeed = async () => {
    const speeds = [1.0, 1.25, 1.5, 0.75];
    const nextIdx = (speeds.indexOf(playbackSpeed) + 1) % speeds.length;
    const next = speeds[nextIdx];
    setPlaybackSpeed(next);
    if (soundRef.current) {
      try {
        await soundRef.current.setRateAsync(next, true);
      } catch (rateErr) {
        console.warn("Audio setRateAsync error:", rateErr);
      }
    }
  };

  return {
    isPlaying,
    currentTimeMs,
    durationMs,
    currentVerseKey,
    isAyahLooping,
    ayahRepeatTarget,
    playbackSpeed,
    playVerse,
    pauseAudio,
    resumeAudio,
    stopAudio,
    seekRelative,
    seekToMs,
    toggleAyahLoop,
    cyclePlaybackSpeed,
  };
}
