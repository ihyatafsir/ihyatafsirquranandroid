package com.ihyatafsir.app

import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.modules.core.DeviceEventManagerModule
import com.google.android.exoplayer2.MediaItem
import com.google.android.exoplayer2.PlaybackParameters
import com.google.android.exoplayer2.Player
import com.google.android.exoplayer2.SimpleExoPlayer
import kotlin.math.abs

/**
 * Native Android Continuous Hold-to-Recite Finger-Follow Audio Engine (القراءة باللمس).
 *
 * Design principles:
 *   1. ALWAYS plays at the reciter's authentic original 1.00x speed (`PlaybackParameters(1.0f, 1.0f)`)
 *      — never stretches or distorts Tajweed/Madd speed.
 *   2. ZERO mid-word or word-boundary cutoffs: as long as the user's finger is touching the Mushaf
 *      (resting on letters/words/ayahs or gliding along), audio recites continuously word after word
 *      and seamlessly hands off across ayahs via the pre-buffered `nextPlayer`.
 *   3. Smooth natural pause on lift: lifting the finger fades audio down gently (~140ms) and pauses;
 *      re-touching during the brief fade (e.g., moving from line end to next line) continues without interruption.
 *   4. Smart non-interrupting glide: moving forward alongside/behind the reciter never seeks backward
 *      or stutters; sliding backward to an earlier word or deliberately jumping far ahead seeks cleanly
 *      to that exact word's acoustic start.
 */
class FingerFollowAudioModule(
    reactContext: ReactApplicationContext
) : ReactContextBaseJavaModule(reactContext) {

    override fun getName(): String = "FingerFollowAudio"

    private val mainHandler = Handler(Looper.getMainLooper())

    private var activePlayer: SimpleExoPlayer? = null
    private var nextPlayer: SimpleExoPlayer? = null

    private var activeUri: String? = null
    private var activeAyah: Int = 1
    private var activeBaseOffsetMs: Long = 0L
    private var activeVerseDurMs: Long = 5000L

    private var preloadedUri: String? = null
    private var preloadedAyah: Int = -1
    private var preloadedBaseOffsetMs: Long = 0L
    private var preloadedVerseDurMs: Long = 5000L

    // Continuous Hold-to-Recite state
    private var isSessionActive: Boolean = false
    private var isFingerDown: Boolean = false
    private var lastFingerAyah: Int = -1
    private var lastFingerWordIdx: Int = -1
    private var smoothedVolume: Float = 1.0f
    private var lastEmitWallMs: Long = 0L

    private val tickRunnable = object : Runnable {
        override fun run() {
            if (!isSessionActive) return
            stepAudioTick()
            mainHandler.postDelayed(this, 20L)
        }
    }

    private fun createPlayer(): SimpleExoPlayer {
        val p = SimpleExoPlayer.Builder(reactApplicationContext)
            .setLooper(Looper.getMainLooper())
            .build()
        // ALWAYS original 1.00x speed & original 1.00x pitch for authentic Tajweed
        p.setPlaybackParameters(PlaybackParameters(1.0f, 1.0f))
        return p
    }

    private fun prepareNextPlayerInternal(
        nextUri: String?,
        nextAyah: Int,
        nextBaseOffsetMs: Long,
        nextVerseDurationMs: Long
    ) {
        if (nextUri.isNullOrEmpty() || nextAyah <= 0) {
            nextPlayer?.stop()
            nextPlayer?.release()
            nextPlayer = null
            preloadedUri = null
            preloadedAyah = -1
            preloadedBaseOffsetMs = 0L
            preloadedVerseDurMs = 5000L
            return
        }

        preloadedAyah = nextAyah
        preloadedBaseOffsetMs = nextBaseOffsetMs.coerceAtLeast(0L)
        preloadedVerseDurMs = nextVerseDurationMs.coerceAtLeast(1000L)

        // Same full-Surah MP3 file (e.g., MAH): no second ExoPlayer needed, just record next ayah's offset!
        if (nextUri == activeUri) {
            nextPlayer?.stop()
            nextPlayer?.release()
            nextPlayer = null
            preloadedUri = nextUri
            return
        }

        if (nextPlayer != null && preloadedUri == nextUri) {
            return
        }

        nextPlayer?.stop()
        nextPlayer?.release()
        val np = createPlayer()
        np.setMediaItem(MediaItem.fromUri(Uri.parse(nextUri)))
        np.prepare()
        np.playWhenReady = false
        nextPlayer = np
        preloadedUri = nextUri
    }

    @ReactMethod
    fun addListener(eventName: String) {
        // Required for React Native NativeEventEmitter
    }

    @ReactMethod
    fun removeListeners(count: Int) {
        // Required for React Native NativeEventEmitter
    }

    @ReactMethod
    fun prepareVerse(
        uri: String,
        ayah: Int,
        baseOffsetMs: Double,
        verseDurationMs: Double,
        nextUri: String?,
        nextAyah: Int,
        nextBaseOffsetMs: Double,
        nextVerseDurationMs: Double,
        initialStartMs: Double,
        initialEndMs: Double,
        initialWordIdx: Int,
        promise: Promise
    ) {
        mainHandler.post {
            try {
                val reqBase = baseOffsetMs.toLong().coerceAtLeast(0L)
                val reqDur = verseDurationMs.toLong().coerceAtLeast(1000L)
                val wStart = initialStartMs.toLong().coerceAtLeast(0L)
                val seekAbs = reqBase + wStart

                // Fast-path 1: same full-Surah audio file (e.g. MAH)
                if (activePlayer != null && activeUri == uri) {
                    val ayahChanged = activeAyah != ayah
                    activeAyah = ayah
                    activeBaseOffsetMs = reqBase
                    activeVerseDurMs = reqDur
                    if (ayahChanged) {
                        activePlayer?.seekTo(seekAbs)
                    }
                    activePlayer?.setPlaybackParameters(PlaybackParameters(1.0f, 1.0f))
                    activePlayer?.volume = 1.0f
                    activePlayer?.playWhenReady = isFingerDown
                }
                // Fast-path 2: instant gapless handoff from preloaded nextPlayer
                else if (nextPlayer != null && preloadedUri == uri && preloadedAyah == ayah) {
                    activePlayer?.stop()
                    activePlayer?.release()
                    activePlayer = nextPlayer
                    nextPlayer = null
                    activeUri = preloadedUri
                    activeAyah = ayah
                    activeBaseOffsetMs = reqBase
                    activeVerseDurMs = reqDur
                    preloadedUri = null
                    preloadedAyah = -1
                    if (wStart > 40L) {
                        activePlayer?.seekTo(seekAbs)
                    }
                    activePlayer?.setPlaybackParameters(PlaybackParameters(1.0f, 1.0f))
                    activePlayer?.volume = 1.0f
                    activePlayer?.playWhenReady = isFingerDown
                } else {
                    // Cold load new verse player
                    activePlayer?.stop()
                    activePlayer?.release()
                    val p = createPlayer()
                    p.setMediaItem(MediaItem.fromUri(Uri.parse(uri)))
                    p.prepare()
                    if (seekAbs > 0L) {
                        p.seekTo(seekAbs)
                    }
                    p.volume = 1.0f
                    p.playWhenReady = isFingerDown
                    activePlayer = p
                    activeUri = uri
                    activeAyah = ayah
                    activeBaseOffsetMs = reqBase
                    activeVerseDurMs = reqDur
                }

                // Pre-buffer next ayah asynchronously for gapless cross-ayah continuation
                prepareNextPlayerInternal(
                    nextUri,
                    nextAyah,
                    nextBaseOffsetMs.toLong(),
                    nextVerseDurationMs.toLong()
                )

                lastFingerAyah = ayah
                lastFingerWordIdx = initialWordIdx
                smoothedVolume = if (isFingerDown) 1.0f else smoothedVolume

                if (!isSessionActive) {
                    isSessionActive = true
                    mainHandler.removeCallbacks(tickRunnable)
                    mainHandler.post(tickRunnable)
                }
                promise.resolve(true)
            } catch (e: Exception) {
                promise.reject("FINGER_PREPARE_ERR", e.message, e)
            }
        }
    }

    @ReactMethod
    fun preloadNextVerse(
        nextUri: String?,
        nextAyah: Int,
        nextBaseOffsetMs: Double,
        nextVerseDurationMs: Double
    ) {
        mainHandler.post {
            try {
                prepareNextPlayerInternal(
                    nextUri,
                    nextAyah,
                    nextBaseOffsetMs.toLong(),
                    nextVerseDurationMs.toLong()
                )
            } catch (_: Exception) {
                // Non-fatal pre-buffer error
            }
        }
    }

    @ReactMethod
    fun updateFingerWord(
        ayah: Int,
        wordIdx: Int,
        wordStartMs: Double,
        wordEndMs: Double,
        fingerDown: Boolean,
        isNewTouch: Boolean
    ) {
        mainHandler.post {
            val prevDown = isFingerDown
            isFingerDown = fingerDown

            if (!fingerDown) {
                // Finger lifted: stepAudioTick() will smoothly fade out (~140ms) and pause!
                return@post
            }

            val player = activePlayer ?: return@post
            player.setPlaybackParameters(PlaybackParameters(1.0f, 1.0f))

            // Touching blank space / holding anywhere on the Mushaf (ayah <= 0):
            // Just keep playing or smoothly resume from exact current position!
            if (ayah <= 0 || wordIdx < 0) {
                if (!player.playWhenReady) {
                    if (player.playbackState == Player.STATE_ENDED) {
                        player.seekTo(activeBaseOffsetMs)
                    }
                    smoothedVolume = smoothedVolume.coerceAtLeast(0.35f)
                    player.volume = smoothedVolume
                    player.playWhenReady = true
                }
                return@post
            }

            if (ayah != activeAyah) {
                // New ayah is being loaded via prepareVerse(); keep playing smoothly until swap completes
                lastFingerAyah = ayah
                lastFingerWordIdx = wordIdx
                return@post
            }

            val wStart = wordStartMs.toLong().coerceAtLeast(0L)
            val relPos = (player.currentPosition - activeBaseOffsetMs).coerceAtLeast(0L)
            val wasPaused = !player.playWhenReady || !prevDown

            val movedBackwardInAyah =
                !isNewTouch && lastFingerAyah == ayah && lastFingerWordIdx >= 0 && wordIdx < lastFingerWordIdx
            val movedForwardInAyah =
                !isNewTouch && lastFingerAyah == ayah && lastFingerWordIdx >= 0 && wordIdx > lastFingerWordIdx

            lastFingerAyah = ayah
            lastFingerWordIdx = wordIdx

            if (isNewTouch || wasPaused) {
                // Fresh touch down on a word:
                // If touching right where playback paused (within 240ms), resume seamlessly without any seek!
                // If touching a different/earlier/later word, seek cleanly to that word's start and play continuously!
                if (player.playbackState == Player.STATE_ENDED || abs(relPos - wStart) > 240L) {
                    player.seekTo(activeBaseOffsetMs + wStart)
                }
                smoothedVolume = smoothedVolume.coerceAtLeast(0.35f)
                player.volume = smoothedVolume
                player.playWhenReady = true
            } else if (movedBackwardInAyah) {
                // Deliberate slide backward to an earlier word: replay cleanly from that word's start
                if (relPos - wStart > 280L) {
                    player.seekTo(activeBaseOffsetMs + wStart)
                }
                player.playWhenReady = true
            } else if (movedForwardInAyah) {
                // Gliding forward across words:
                // NEVER seek backward if finger is simply trailing behind the reciter's natural 1.0x flow!
                // Only jump ahead if user intentionally skipped far ahead (> 1600ms ahead of audio).
                val aheadMs = wStart - relPos
                if (aheadMs > 1600L) {
                    player.seekTo(activeBaseOffsetMs + wStart)
                }
                player.playWhenReady = true
            } else {
                // Resting on the same word while finger stays down: never interrupt continuous recitation!
                if (!player.playWhenReady) {
                    player.playWhenReady = true
                }
            }

            if (!isSessionActive) {
                isSessionActive = true
                mainHandler.removeCallbacks(tickRunnable)
                mainHandler.post(tickRunnable)
            }
        }
    }

    @ReactMethod
    fun stopFingerFollow(promise: Promise) {
        mainHandler.post {
            try {
                isSessionActive = false
                isFingerDown = false
                lastFingerAyah = -1
                lastFingerWordIdx = -1
                smoothedVolume = 1.0f
                mainHandler.removeCallbacks(tickRunnable)
                activePlayer?.stop()
                activePlayer?.release()
                activePlayer = null
                activeUri = null
                nextPlayer?.stop()
                nextPlayer?.release()
                nextPlayer = null
                preloadedUri = null
                preloadedAyah = -1
                promise.resolve(true)
            } catch (e: Exception) {
                promise.reject("FINGER_STOP_ERR", e.message, e)
            }
        }
    }

    private fun tryAutoAdvanceToNextAyah(): Boolean {
        if (preloadedAyah <= 0 || preloadedUri.isNullOrEmpty()) return false

        // Case A: Full-Surah single audio file (e.g., MAH) — just advance logical ayah offset with zero seek!
        if (preloadedUri == activeUri && activePlayer != null) {
            activeAyah = preloadedAyah
            activeBaseOffsetMs = preloadedBaseOffsetMs
            activeVerseDurMs = preloadedVerseDurMs
            preloadedAyah = -1
            preloadedUri = null
            return true
        }

        // Case B: Gapless handoff to pre-buffered per-ayah nextPlayer
        val np = nextPlayer ?: return false
        activePlayer?.stop()
        activePlayer?.release()
        activePlayer = np
        nextPlayer = null
        activeUri = preloadedUri
        activeAyah = preloadedAyah
        activeBaseOffsetMs = preloadedBaseOffsetMs
        activeVerseDurMs = preloadedVerseDurMs
        preloadedUri = null
        preloadedAyah = -1

        np.setPlaybackParameters(PlaybackParameters(1.0f, 1.0f))
        smoothedVolume = 1.0f
        np.volume = 1.0f
        np.playWhenReady = true
        return true
    }

    private fun stepAudioTick() {
        val player = activePlayer ?: return
        val now = SystemClock.elapsedRealtime()
        val isReady = player.playbackState == Player.STATE_READY
        val isBuffering = player.playbackState == Player.STATE_BUFFERING
        val isEnded = player.playbackState == Player.STATE_ENDED
        val relAudioMs = (player.currentPosition - activeBaseOffsetMs).coerceAtLeast(0L)
        var autoAdvanced = false

        if (isFingerDown) {
            // Smoothly ramp volume back up to 1.0f when finger is on the Mushaf
            if (smoothedVolume < 1.0f) {
                smoothedVolume = (smoothedVolume + 0.25f).coerceAtMost(1.0f)
                player.volume = smoothedVolume
            }

            // Check if current ayah ended (per-ayah MP3 reached STATE_ENDED, or full-Surah MP3 crossed next ayah boundary)
            val crossedFullSurahBoundary =
                preloadedUri != null && preloadedUri == activeUri && preloadedAyah > activeAyah &&
                player.currentPosition >= preloadedBaseOffsetMs

            if (isEnded || crossedFullSurahBoundary) {
                if (tryAutoAdvanceToNextAyah()) {
                    autoAdvanced = true
                }
            } else if (!player.playWhenReady && !isEnded) {
                player.playWhenReady = true
            }
        } else {
            // Finger lifted: gently fade out over ~140ms and pause cleanly (never a harsh click!)
            if (player.playWhenReady) {
                smoothedVolume = (smoothedVolume - 0.15f).coerceAtLeast(0.0f)
                player.volume = smoothedVolume
                if (smoothedVolume <= 0.02f) {
                    player.playWhenReady = false
                    smoothedVolume = 1.0f
                    player.volume = 1.0f
                }
            }
        }

        val currentP = activePlayer ?: return
        val currentRelMs = (currentP.currentPosition - activeBaseOffsetMs).coerceAtLeast(0L)
        val playingNow = currentP.playWhenReady && currentP.playbackState == Player.STATE_READY
        val bufferingNow = currentP.playbackState == Player.STATE_BUFFERING

        emitStateIfDue(now, currentRelMs.toFloat(), playingNow, bufferingNow, !isFingerDown, autoAdvanced)
    }

    private fun emitStateIfDue(
        now: Long,
        relAudioMs: Float,
        playing: Boolean,
        buffering: Boolean,
        waiting: Boolean,
        autoAdvanced: Boolean
    ) {
        if (!autoAdvanced && now - lastEmitWallMs < 32L) return
        lastEmitWallMs = now
        try {
            val map = Arguments.createMap().apply {
                putInt("ayah", activeAyah)
                putDouble("positionMs", relAudioMs.toDouble())
                putDouble("rate", 1.0)
                putBoolean("isPlaying", playing)
                putBoolean("isBuffering", buffering)
                putBoolean("waitingForNextWord", waiting)
                putBoolean("autoAdvanced", autoAdvanced)
            }
            reactApplicationContext
                .getJSModule(DeviceEventManagerModule.RCTDeviceEventEmitter::class.java)
                .emit("AynFingerAudioState", map)
        } catch (_: Exception) {
            // Ignore when catalyst instance is tearing down
        }
    }

    override fun onCatalystInstanceDestroy() {
        super.onCatalystInstanceDestroy()
        mainHandler.post {
            isSessionActive = false
            isFingerDown = false
            mainHandler.removeCallbacks(tickRunnable)
            activePlayer?.release()
            activePlayer = null
            nextPlayer?.release()
            nextPlayer = null
        }
    }
}
