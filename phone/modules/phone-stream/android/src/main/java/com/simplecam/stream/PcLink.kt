package com.simplecam.stream

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString.Companion.toByteString
import org.json.JSONException
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit

/**
 * The connection to the PC. The messages are described in pc/PROTOCOL.md.
 * Has nothing of Android in it, so it can be tested on a computer.
 */
class PcLink(
  private val hosts: List<String>,
  private val port: Int,
  private val code: String,
  private val phone: String,
  private val listener: Listener
) {
  /** Called from other threads. */
  interface Listener {
    fun connecting()
    fun connected(pc: String)
    fun reconnecting()
    /** The end, it doesn't try again. */
    fun closed(reason: String)
    fun message(message: JSONObject)
  }

  // Everything but sending video happens on this one thread.
  private val worker = Executors.newSingleThreadScheduledExecutor()
  private val client = OkHttpClient.Builder()
    .connectTimeout(3, TimeUnit.SECONDS)
    .pingInterval(3, TimeUnit.SECONDS)
    .build()
  private var socket: WebSocket? = null
  private var answer: ScheduledFuture<*>? = null
  private var next = 0
  private var failed = 0
  private var wasConnected = false
  private var ended = false

  @Volatile
  private var ready: WebSocket? = null

  fun open() = onWorker {
    listener.connecting()
    dial()
  }

  /** The user disconnects. */
  fun close() = onWorker { end("user") }

  fun say(message: JSONObject) {
    ready?.send(message.toString())
  }

  /** How many bytes are still waiting to go out, or -1 when there is no connection. */
  fun send(data: ByteArray): Long {
    val socket = ready ?: return -1
    return if (socket.send(data.toByteString(0, data.size))) socket.queueSize() else -1
  }

  fun waiting(): Long = ready?.queueSize() ?: -1

  private fun dial() {
    if (ended) return
    val request = try {
      Request.Builder().url("http://${hosts[next % hosts.size]}:$port/").build()
    } catch (_: IllegalArgumentException) {
      end("unreachable") // not an address at all
      return
    }
    socket = client.newWebSocket(request, Events())
  }

  private inner class Events : WebSocketListener() {
    override fun onOpen(webSocket: WebSocket, response: Response) = about(webSocket) {
      val hello = JSONObject().put("type", "hello").put("version", 1).put("code", code).put("name", phone)
      webSocket.send(hello.toString())
      // Something else may be listening there.
      answer = worker.schedule({ lost(webSocket) }, 5, TimeUnit.SECONDS)
    }

    override fun onMessage(webSocket: WebSocket, text: String) = about(webSocket) {
      val message = try {
        JSONObject(text)
      } catch (_: JSONException) {
        return@about
      }
      when (message.optString("type")) {
        "welcome" -> {
          answer?.cancel(false)
          failed = 0
          wasConnected = true
          ready = webSocket
          listener.connected(message.optString("name", "PC"))
        }
        "denied" -> end(message.optString("reason", "code"))
        "bye" -> end("pc")
        else -> if (ready === webSocket) listener.message(message)
      }
    }

    override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
      webSocket.close(1000, null)
      about(webSocket) { lost(webSocket) }
    }

    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) =
      about(webSocket) { lost(webSocket) }
  }

  /** Runs on the worker, unless it is about a connection that was given up. */
  private fun about(webSocket: WebSocket, action: () -> Unit) = onWorker {
    if (socket === webSocket && !ended) action()
  }

  private fun lost(webSocket: WebSocket) {
    if (socket !== webSocket || ended) return
    answer?.cancel(false)
    webSocket.cancel()
    socket = null
    ready = null
    if (wasConnected) {
      if (failed == 0) listener.reconnecting()
      if (failed > 0) next++ // first the address that worked
      failed++
      worker.schedule({ dial() }, 1500, TimeUnit.MILLISECONDS)
    } else {
      next++
      if (next < hosts.size) dial() else end("unreachable")
    }
  }

  private fun end(reason: String) {
    if (ended) return
    ended = true
    ready = null
    answer?.cancel(false)
    if (socket?.close(1000, null) == false) socket?.cancel()
    socket = null
    listener.closed(reason)
    worker.shutdownNow()
    client.dispatcher.executorService.shutdown()
  }

  private fun onWorker(action: () -> Unit) {
    try {
      worker.execute(action)
    } catch (_: RejectedExecutionException) {
      // It has ended.
    }
  }
}
