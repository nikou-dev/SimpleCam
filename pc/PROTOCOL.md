# Phone to PC protocol, version 1

One WebSocket, `ws://<ip>:<port>`. The PC is the server. Text messages are JSON, binary messages are video.

## QR code

    simplecam://connect?hosts=192.168.1.20,10.0.0.5&port=4765&code=123456

The phone tries the hosts in order. The code stays the same until the user changes it, so the phone can
save it and reconnect.

## Phone to PC

First message, within 5 seconds:

    {"type": "hello", "version": 1, "code": "123456", "name": "Pixel 8"}

After `welcome`, and again whenever something changes. Leave out what the phone doesn't have:

    {"type": "state", "camera": "back", "cameras": ["back", "front"], "zoom": 1.0, "zoom_min": 1.0,
     "zoom_max": 8.0, "light": false, "battery": 82}

`light` is left out when the current camera has no light.

Video, one binary message per frame: a 12-byte header (big-endian), then the data.

| Bytes | What |
| ----- | ---- |
| 0     | 1 = video |
| 1     | 1 = H.264 (Annex B, SPS and PPS before every key frame, no B-frames), 2 = JPEG |
| 2     | 1 = key frame (always 1 for JPEG) |
| 3     | Quarter turns clockwise that make the picture upright, 0 to 3 |
| 4-11  | Time in microseconds |

## PC to phone

    {"type": "welcome", "version": 1, "name": "DESKTOP"}
    {"type": "denied", "reason": "code"}      also "version", or "wait" after too many wrong codes
    {"type": "set", ...}                      any of: camera, zoom, light, width + height + fps
    {"type": "keyframe"}                      send a key frame now
    {"type": "bye"}                           the user disconnected: don't reconnect by yourself

The phone answers `set` with a new `state`. Width and height are for landscape. If the connection drops
without `bye`, the phone should keep trying to reconnect. The PC sends WebSocket pings and gives up after
8 seconds of silence.
