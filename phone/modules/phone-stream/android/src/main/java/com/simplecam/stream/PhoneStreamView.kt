package com.simplecam.stream

import android.content.Context
import android.graphics.SurfaceTexture
import android.view.TextureView
import expo.modules.kotlin.AppContext
import expo.modules.kotlin.views.ExpoView
import kotlin.math.roundToInt

/** Shows the picture of the camera as a whole, in the middle of the view. */
class PhoneStreamView(context: Context, appContext: AppContext) :
  ExpoView(context, appContext), TextureView.SurfaceTextureListener {

  private val texture = TextureView(context)
  private var shape = 9f / 16 // width by height, as it is shown on the upright phone
  val streamer = CameraStreamer(
    context.applicationContext,
    waiting = { Session.waiting() },
    send = { Session.send(it) },
    changed = { Session.sayState() },
    sized = { size, sensorTurns ->
      post {
        val wide = size.width.toFloat() / size.height
        shape = if (sensorTurns % 2 == 1) 1 / wide else wide
        place()
      }
    }
  )

  init {
    keepScreenOn = true
    texture.surfaceTextureListener = this
    addView(texture)
    Session.show(this)
  }

  // React Native only gives this view its place, not what is in it.
  override fun onLayout(changed: Boolean, left: Int, top: Int, right: Int, bottom: Int) = place()

  private fun place() {
    if (width == 0 || height == 0) return
    val wide = minOf(width, (height * shape).roundToInt())
    val high = minOf(height, (width / shape).roundToInt())
    texture.measure(
      MeasureSpec.makeMeasureSpec(wide, MeasureSpec.EXACTLY),
      MeasureSpec.makeMeasureSpec(high, MeasureSpec.EXACTLY)
    )
    val x = (width - wide) / 2
    val y = (height - high) / 2
    texture.layout(x, y, x + wide, y + high)
  }

  /** The app went to the background, where Android doesn't allow the camera, or came back. */
  fun setActive(active: Boolean) {
    val surface = texture.surfaceTexture
    if (!active) streamer.stop() else if (surface != null) streamer.start(surface)
  }

  fun destroy() {
    Session.hide(this)
    streamer.quit()
  }

  override fun onSurfaceTextureAvailable(surface: SurfaceTexture, width: Int, height: Int) = streamer.start(surface)

  override fun onSurfaceTextureDestroyed(surface: SurfaceTexture): Boolean {
    streamer.stop { surface.release() }
    return false // it is released above, when the camera is done with it
  }

  override fun onSurfaceTextureSizeChanged(surface: SurfaceTexture, width: Int, height: Int) = Unit

  override fun onSurfaceTextureUpdated(surface: SurfaceTexture) = Unit
}
