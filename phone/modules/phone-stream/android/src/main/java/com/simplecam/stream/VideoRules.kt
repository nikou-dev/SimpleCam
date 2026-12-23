package com.simplecam.stream

import java.nio.ByteBuffer
import kotlin.math.abs
import kotlin.math.min
import kotlin.math.roundToInt

/** The decisions about the video that need nothing of Android, so they can be tested on a computer. */

const val HEADER = 12

/** One video message: the header from pc/PROTOCOL.md, then the data. */
fun videoMessage(config: ByteArray?, data: ByteBuffer, key: Boolean, turns: Int, timeUs: Long): ByteArray {
  val before = if (key && config != null) config else ByteArray(0)
  val message = ByteBuffer.allocate(HEADER + before.size + data.remaining())
  message.put(1).put(1).put(if (key) 1 else 0).put(turns.toByte()).putLong(timeUs)
  message.put(before).put(data)
  return message.array()
}

/** Which side of the phone is up, in quarter turns clockwise. Only changes when it is clearly turned. */
fun newTurn(degrees: Int, now: Int): Int {
  val distance = abs(degrees - now * 90).let { min(it, 360 - it) }
  return if (distance > 60) (degrees / 90f).roundToInt() % 4 else now
}

/** The quarter turns clockwise that make the picture of the camera upright. */
fun uprightTurns(sensorDegrees: Int, front: Boolean, phoneTurn: Int): Int =
  Math.floorMod(sensorDegrees / 90 + if (front) -phoneTurn else phoneTurn, 4)

fun bitRate(width: Int, height: Int, fps: Int): Int {
  val base = if (width * height > 1280 * 720) 14_000_000 else 8_000_000
  return if (fps > 30) base * 3 / 2 else base
}

/** Keeps the delay short on slow Wi-Fi: leaves out frames, and lowers the quality for a while. */
class Congestion(private val target: Int) {
  enum class Action { SEND, SKIP, SKIP_AND_ASK_KEY }

  var bitRate = target
    private set
  private var skipping = false
  private var asked = false
  private var calmSince = 0L

  /** waiting: bytes that have not gone out yet. now: in ms. */
  fun next(waiting: Long, key: Boolean, now: Long): Action {
    val limit = bitRate / 8 / 2L // half a second of video
    if (!skipping && waiting > limit) {
      skipping = true
      asked = false
      bitRate = maxOf(MIN_RATE, bitRate * 7 / 10)
      calmSince = now
    }
    if (skipping) {
      if (waiting > limit / 4) return Action.SKIP
      if (!key) {
        if (asked) return Action.SKIP
        asked = true
        return Action.SKIP_AND_ASK_KEY
      }
      skipping = false
    }
    if (bitRate < target && now - calmSince > 5000) {
      bitRate = min(target, bitRate * 5 / 4)
      calmSince = now
    }
    return Action.SEND
  }

  companion object {
    const val MIN_RATE = 1_500_000
  }
}
