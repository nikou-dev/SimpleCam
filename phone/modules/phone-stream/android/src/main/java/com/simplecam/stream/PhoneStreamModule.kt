package com.simplecam.stream

import android.content.Context
import android.os.Build
import android.view.WindowInsets
import expo.modules.kotlin.exception.Exceptions
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

class PhoneStreamModule : Module() {
  private val context: Context
    get() = appContext.reactContext?.applicationContext ?: throw Exceptions.ReactContextLost()
  private val saved
    get() = context.getSharedPreferences("simplecam", Context.MODE_PRIVATE)

  @Suppress("DEPRECATION") // the newer way needs Android 11
  private fun insets(): Map<String, Double> {
    val insets = appContext.currentActivity?.window?.decorView?.rootWindowInsets
    val (top, bottom) = when {
      insets == null -> return mapOf("top" to 32.0, "bottom" to 48.0) // the usual ones
      Build.VERSION.SDK_INT >= Build.VERSION_CODES.R -> {
        val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
        bars.top to bars.bottom
      }
      else -> insets.stableInsetTop to insets.stableInsetBottom
    }
    val scale = context.resources.displayMetrics.density.toDouble()
    return mapOf("top" to top / scale, "bottom" to bottom / scale)
  }

  override fun definition() = ModuleDefinition {
    Name("PhoneStream")
    Events("onStatus")

    Function("connect") { hosts: List<String>, port: Int, code: String ->
      Session.connect(context, hosts, port, code) { state, detail ->
        sendEvent("onStatus", mapOf("state" to state) + listOfNotNull(detail))
      }
    }
    Function("disconnect") { Session.disconnect() }
    Function("insets") { insets() }
    Function("load") { saved.getString("last", "") ?: "" }
    Function("save") { text: String -> saved.edit().putString("last", text).apply() }

    OnActivityEntersForeground { Session.view?.setActive(true) }
    OnActivityEntersBackground { Session.view?.setActive(false) }
    OnDestroy { Session.disconnect() }

    View(PhoneStreamView::class) {
      OnViewDestroys { view: PhoneStreamView -> view.destroy() }
    }
  }
}
