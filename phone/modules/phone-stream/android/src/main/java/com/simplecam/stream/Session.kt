package com.simplecam.stream

import android.content.Context
import android.os.BatteryManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import org.json.JSONObject

/** Brings the connection and the camera together. The connection stays when the screen changes. */
object Session {
  private const val BATTERY_EVERY = 60_000L
  private val main = Handler(Looper.getMainLooper())
  private var battery: BatteryManager? = null

  @Volatile
  private var link: PcLink? = null

  /** What is on the screen now, if anything. */
  @Volatile
  var view: PhoneStreamView? = null
    private set

  /** Everything the PC asked for, also from before there was a view. */
  private var wishes = JSONObject()
  private val streamer
    get() = view?.streamer

  private val batteryTimer = object : Runnable {
    override fun run() {
      sayState()
      main.postDelayed(this, BATTERY_EVERY)
    }
  }

  fun connect(
    context: Context,
    hosts: List<String>,
    port: Int,
    code: String,
    status: (state: String, detail: Pair<String, String>?) -> Unit
  ) {
    disconnect()
    synchronized(this) { wishes = JSONObject() }
    battery = context.getSystemService(Context.BATTERY_SERVICE) as? BatteryManager
    val name = Settings.Global.getString(context.contentResolver, "device_name") ?: Build.MODEL
    lateinit var new: PcLink
    new = PcLink(hosts, port, code, name, object : PcLink.Listener {
      // A connection that was replaced has nothing to say anymore.
      private fun tell(state: String, detail: Pair<String, String>? = null) {
        if (link === new) status(state, detail)
      }

      override fun connecting() = tell("connecting")

      override fun connected(pc: String) {
        tell("connected", "pc" to pc)
        main.removeCallbacks(batteryTimer)
        main.post(batteryTimer)
        streamer?.askKey()
      }

      override fun reconnecting() = tell("reconnecting")

      override fun closed(reason: String) {
        if (link !== new) return
        main.removeCallbacks(batteryTimer)
        tell("closed", "reason" to reason)
        link = null
      }

      override fun message(message: JSONObject) {
        when (message.optString("type")) {
          "set" -> synchronized(Session) {
            for (name in message.keys()) wishes.put(name, message.get(name))
            streamer?.set(message)
          }
          "keyframe" -> streamer?.askKey()
        }
      }
    })
    link = new
    new.open()
  }

  fun disconnect() {
    link?.close()
  }

  fun show(new: PhoneStreamView) = synchronized(this) {
    view = new
    new.streamer.set(JSONObject(wishes.toString()))
  }

  fun hide(old: PhoneStreamView) = synchronized(this) {
    if (view === old) view = null
  }

  fun waiting(): Long = link?.waiting() ?: -1

  fun send(data: ByteArray) {
    link?.send(data)
  }

  fun sayState() {
    streamer?.state { state ->
      battery?.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)?.takeIf { it in 0..100 }
        ?.let { state.put("battery", it) }
      link?.say(state)
    }
  }
}
