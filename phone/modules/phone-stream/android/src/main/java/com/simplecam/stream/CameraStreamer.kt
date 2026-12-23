package com.simplecam.stream

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Rect
import android.graphics.SurfaceTexture
import android.hardware.camera2.CameraAccessException
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.util.Log
import android.util.Range
import android.util.Size
import android.view.OrientationEventListener
import android.view.Surface
import org.json.JSONArray
import org.json.JSONObject

/** Runs the camera: shows it on the phone and gives it to the encoder. All of it on one thread. */
class CameraStreamer(
  context: Context,
  private val waiting: () -> Long,
  private val send: (ByteArray) -> Unit,
  private val changed: () -> Unit, // there is a new state()
  private val sized: (Size, Int) -> Unit // the size of the picture, and the turns of the sensor
) {
  private val thread = HandlerThread("camera").apply { start() }
  private val handler = Handler(thread.looper)
  private val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
  private val ids = linkedMapOf<String, String>() // "back" and "front", what the phone has of them

  private var texture: SurfaceTexture? = null
  private var preview: Surface? = null
  private var encoder: Encoder? = null
  private var device: CameraDevice? = null
  private var session: CameraCaptureSession? = null
  private var attempt = 0 // answers to an older one don't count anymore
  private var failures = 0

  private var camera = "back"
  private var zoom = 1f
  private var light = false
  private var wanted = Size(1280, 720)
  private var fps = 30

  private var phoneTurn = 0
  @Volatile
  private var turns = 0

  private val orientation = object : OrientationEventListener(context) {
    override fun onOrientationChanged(degrees: Int) {
      if (degrees != ORIENTATION_UNKNOWN) { // it is lying flat
        phoneTurn = newTurn(degrees, phoneTurn)
        handler.post { updateTurns() }
      }
    }
  }

  init {
    handler.post {
      try {
        for (id in manager.cameraIdList) {
          when (manager.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING)) {
            CameraCharacteristics.LENS_FACING_BACK -> ids.getOrPut("back") { id }
            CameraCharacteristics.LENS_FACING_FRONT -> ids.getOrPut("front") { id }
          }
        }
      } catch (problem: CameraAccessException) {
        Log.w(TAG, "Can't list the cameras", problem)
      }
      if (camera !in ids) ids.keys.firstOrNull()?.let { camera = it }
    }
  }

  fun start(texture: SurfaceTexture) {
    orientation.enable()
    handler.post {
      this.texture = texture
      failures = 0
      open()
    }
  }

  /** then: when the camera doesn't use the texture anymore. */
  fun stop(then: () -> Unit = {}) {
    orientation.disable()
    handler.post {
      texture = null
      close()
      then()
    }
  }

  fun quit() {
    stop()
    thread.quitSafely()
  }

  fun askKey() = handler.post { encoder?.askKey() }

  /** What the PC asks for. */
  fun set(message: JSONObject) = handler.post {
    var reopen = false
    message.optString("camera").takeIf { it in ids && it != camera }?.let {
      camera = it
      zoom = 1f
      light = false
      reopen = true
    }
    val size = Size(message.optInt("width"), message.optInt("height"))
    if (size.width in 320..1920 && size.height in 240..1920) {
      val rate = message.optInt("fps", 30).coerceIn(10, 60)
      reopen = reopen || size != wanted || rate != fps
      wanted = size
      fps = rate
    }
    if (message.has("zoom")) zoom = message.optDouble("zoom", 1.0).toFloat()
    if (message.has("light")) light = message.optBoolean("light")
    if (reopen) {
      failures = 0
      open()
    } else {
      repeat()
    }
    changed()
  }

  /** What the PC wants to know. Calls back on the thread of the camera. */
  fun state(then: (JSONObject) -> Unit) = handler.post {
    val state = JSONObject().put("type", "state").put("camera", camera).put("cameras", JSONArray(ids.keys))
    facts()?.let { facts ->
      val range = zoomRange(facts)
      state.put("zoom", zoom.coerceIn(range.lower, range.upper).toDouble())
        .put("zoom_min", range.lower.toDouble()).put("zoom_max", range.upper.toDouble())
      if (facts.get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true) state.put("light", light)
    }
    then(state)
  }

  private fun facts(): CameraCharacteristics? = try {
    ids[camera]?.let { manager.getCameraCharacteristics(it) }
  } catch (_: CameraAccessException) {
    null
  }

  @SuppressLint("MissingPermission") // asked for before this is shown
  private fun open() {
    close()
    val texture = texture ?: return
    val id = ids[camera] ?: return
    val attempt = ++attempt
    try {
      val facts = manager.getCameraCharacteristics(id)
      val size = pickSize(facts)
      updateTurns()
      sized(size, sensorDegrees(facts) / 90)
      texture.setDefaultBufferSize(size.width, size.height)
      preview = Surface(texture)
      encoder = Encoder(size.width, size.height, fps, handler, waiting, send, { turns }) { failed(attempt, it) }
      manager.openCamera(id, object : CameraDevice.StateCallback() {
        override fun onOpened(camera: CameraDevice) {
          if (attempt != this@CameraStreamer.attempt) return camera.close()
          device = camera
          configure(camera, attempt)
        }

        // Another app took the camera.
        override fun onDisconnected(camera: CameraDevice) {
          camera.close()
          failed(attempt, "taken by another app")
        }

        override fun onError(camera: CameraDevice, error: Int) {
          camera.close()
          failed(attempt, "error $error")
        }
      }, handler)
    } catch (problem: Exception) { // the camera and the encoder both have several of their own
      failed(attempt, problem.toString())
    }
  }

  @Suppress("DEPRECATION") // the newer way needs Android 9
  private fun configure(camera: CameraDevice, attempt: Int) {
    val targets = listOfNotNull(preview, encoder?.surface)
    try {
      camera.createCaptureSession(targets, object : CameraCaptureSession.StateCallback() {
        override fun onConfigured(session: CameraCaptureSession) {
          if (attempt != this@CameraStreamer.attempt) return
          this@CameraStreamer.session = session
          failures = 0
          repeat()
          changed()
        }

        override fun onConfigureFailed(session: CameraCaptureSession) = failed(attempt, "can't configure")
      }, handler)
    } catch (problem: Exception) {
      failed(attempt, problem.toString())
    }
  }

  /** Tries again after a moment, with the quality that every phone can do. */
  private fun failed(attempt: Int, why: String) {
    if (attempt != this.attempt) return
    Log.w(TAG, "The camera failed: $why")
    close()
    failures++
    if (failures > 1) {
      wanted = Size(1280, 720)
      fps = 30
    }
    val next = this.attempt
    handler.postDelayed({ if (next == this.attempt) open() }, 1000L * minOf(failures, 3))
  }

  private fun close() {
    attempt++
    session = null
    device?.close() // ends the session too
    device = null
    encoder?.release()
    encoder = null
    preview?.release()
    preview = null
  }

  /** Lets the camera run with the current settings. */
  private fun repeat() {
    val session = session ?: return
    val device = device ?: return
    val facts = facts() ?: return
    try {
      val request = device.createCaptureRequest(CameraDevice.TEMPLATE_RECORD)
      preview?.let(request::addTarget)
      encoder?.let { request.addTarget(it.surface) }
      pickFps(facts)?.let { request.set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, it) }
      val focus = facts.get(CameraCharacteristics.CONTROL_AF_AVAILABLE_MODES)
      if (focus != null && CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_VIDEO in focus) {
        request.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_VIDEO)
      }
      if (light && facts.get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true) {
        request.set(CaptureRequest.FLASH_MODE, CaptureRequest.FLASH_MODE_TORCH)
      }
      setZoom(request, facts)
      session.setRepeatingRequest(request.build(), null, handler)
    } catch (problem: CameraAccessException) {
      failed(attempt, problem.toString())
    } catch (_: IllegalStateException) {
      // Closed meanwhile.
    }
  }

  private fun zoomRange(facts: CameraCharacteristics): Range<Float> {
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
      facts.get(CameraCharacteristics.CONTROL_ZOOM_RATIO_RANGE)?.let { return Range(it.lower, minOf(it.upper, 10f)) }
    }
    val most = facts.get(CameraCharacteristics.SCALER_AVAILABLE_MAX_DIGITAL_ZOOM) ?: 1f
    return Range(1f, most.coerceIn(1f, 10f))
  }

  private fun setZoom(request: CaptureRequest.Builder, facts: CameraCharacteristics) {
    val range = zoomRange(facts)
    zoom = zoom.coerceIn(range.lower, range.upper)
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R &&
      facts.get(CameraCharacteristics.CONTROL_ZOOM_RATIO_RANGE) != null
    ) {
      request.set(CaptureRequest.CONTROL_ZOOM_RATIO, zoom)
      return
    }
    val all = facts.get(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE) ?: return
    val width = (all.width() / zoom).toInt()
    val height = (all.height() / zoom).toInt()
    val left = (all.width() - width) / 2
    val top = (all.height() - height) / 2
    request.set(CaptureRequest.SCALER_CROP_REGION, Rect(left, top, left + width, top + height))
  }

  /** The wanted size, or else the biggest one of the same shape that is not bigger. */
  private fun pickSize(facts: CameraCharacteristics): Size {
    val sizes = facts.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
      ?.getOutputSizes(SurfaceTexture::class.java)?.toList().orEmpty()
    if (wanted in sizes) return wanted
    val fitting = sizes.filter { it.width <= wanted.width && it.height <= wanted.height }
    return fitting.filter { it.width * 9 == it.height * 16 }.maxByOrNull { it.width }
      ?: fitting.maxByOrNull { it.width * it.height } ?: Size(640, 480)
  }

  /** May go down to 15 in the dark at 30 fps, which gives a much brighter picture. */
  private fun pickFps(facts: CameraCharacteristics): Range<Int>? {
    val ranges = facts.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES) ?: return null
    val best = ranges.filter { it.upper <= fps }.maxOfOrNull { it.upper } ?: return null
    val same = ranges.filter { it.upper == best }
    val lowest = if (fps > 30) 30 else 15
    return same.filter { it.lower >= lowest }.minByOrNull { it.lower } ?: same.maxByOrNull { it.lower }
  }

  private fun sensorDegrees(facts: CameraCharacteristics) =
    facts.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 90

  private fun updateTurns() {
    turns = uprightTurns(facts()?.let(::sensorDegrees) ?: 90, camera == "front", phoneTurn)
  }

  private companion object {
    const val TAG = "SimpleCam"
  }
}
