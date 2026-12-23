package com.simplecam.stream

import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.os.Bundle
import android.os.Handler
import android.os.SystemClock
import android.view.Surface

/** Turns what the camera draws on `surface` into H.264, with the hardware of the phone. */
class Encoder(
  width: Int,
  height: Int,
  fps: Int,
  handler: Handler,
  private val waiting: () -> Long, // bytes on their way to the PC, or -1 without a connection
  private val send: (ByteArray) -> Unit,
  private val turns: () -> Int,
  private val broken: (String) -> Unit
) : MediaCodec.Callback() {
  private val congestion = Congestion(bitRate(width, height, fps))
  private var rate = congestion.bitRate
  private var config: ByteArray? = null
  private var released = false
  private val codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
  val surface: Surface

  init {
    val format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, width, height).apply {
      setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
      setInteger(MediaFormat.KEY_BIT_RATE, rate)
      setInteger(MediaFormat.KEY_FRAME_RATE, fps)
      setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 2)
      // Older versions of Android ignore keys that they don't know.
      setInteger("priority", 0) // real time
      setInteger("latency", 1)
      setInteger("max-bframes", 0)
    }
    try {
      codec.setCallback(this, handler)
      codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
      surface = codec.createInputSurface()
      codec.start()
    } catch (problem: Exception) {
      codec.release()
      throw problem
    }
  }

  fun askKey() = change(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0)

  fun release() {
    if (released) return
    released = true
    try {
      codec.stop()
    } catch (_: IllegalStateException) {
      // It had already failed.
    }
    codec.release()
    surface.release()
  }

  private fun change(name: String, value: Int) {
    if (released) return
    try {
      codec.setParameters(Bundle().apply { putInt(name, value) })
    } catch (_: IllegalStateException) {
      // It has failed, onError deals with that.
    }
  }

  override fun onInputBufferAvailable(codec: MediaCodec, index: Int) = Unit

  override fun onOutputFormatChanged(codec: MediaCodec, format: MediaFormat) {
    val parts = listOfNotNull(format.getByteBuffer("csd-0"), format.getByteBuffer("csd-1"))
    if (parts.isEmpty()) return
    config = parts.map { part -> ByteArray(part.remaining()).also { part.duplicate().get(it) } }
      .reduce { all, part -> all + part }
  }

  override fun onOutputBufferAvailable(codec: MediaCodec, index: Int, info: MediaCodec.BufferInfo) {
    if (released) return
    try {
      val data = codec.getOutputBuffer(index)
      val isConfig = info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0
      if (data != null && info.size > 0 && !isConfig) {
        data.position(info.offset)
        data.limit(info.offset + info.size)
        val key = info.flags and MediaCodec.BUFFER_FLAG_KEY_FRAME != 0
        val waiting = waiting()
        if (waiting >= 0) {
          when (congestion.next(waiting, key, SystemClock.elapsedRealtime())) {
            Congestion.Action.SEND -> send(videoMessage(config, data, key, turns(), info.presentationTimeUs))
            Congestion.Action.SKIP -> Unit
            Congestion.Action.SKIP_AND_ASK_KEY -> askKey()
          }
          if (congestion.bitRate != rate) {
            rate = congestion.bitRate
            change(MediaCodec.PARAMETER_KEY_VIDEO_BITRATE, rate)
          }
        }
      }
      codec.releaseOutputBuffer(index, false)
    } catch (_: IllegalStateException) {
      // Stopped meanwhile.
    }
  }

  override fun onError(codec: MediaCodec, problem: MediaCodec.CodecException) {
    if (!released) broken(problem.toString())
  }
}
