// Reads frames from shared memory, scales them and converts them for the camera pin.
#pragma once
#include "frame_protocol.h"
#include "no_camera_text.h"
#include <stdlib.h>
#include <string.h>

enum PixelKind { PK_YUY2, PK_NV12, PK_RGB24 };

struct OutputLayout {
    PixelKind kind;
    int width, height;   // visible picture
    int strideWidth;     // buffer width in pixels (>= width)
    int bufferHeight;    // buffer height in rows (>= height)
    bool topDown;        // RGB only
};

class FrameSource {
public:
    ~FrameSource() { Close(); free(m_bgr); free(m_idle); }

    // Fills `out` (`bytes` long) with the newest frame, or with the "No camera connected" picture.
    bool Render(const OutputLayout& o, BYTE* out, size_t bytes) {
        size_t need = (size_t)o.width * o.height * 3;
        if (need > m_cap) {
            BYTE* p = (BYTE*)realloc(m_bgr, need);
            if (!p) return false;
            m_bgr = p; m_cap = need;
        }
        if (ReadFrame(o.width, o.height)) { Convert(o, out); return true; }
        // The idle picture is drawn once per format and then only copied.
        if (!m_idle || m_idleBytes != bytes || !Same(m_idleLayout, o)) {
            BYTE* p = (BYTE*)realloc(m_idle, bytes);
            if (!p) return false;
            m_idle = p; m_idleBytes = bytes; m_idleLayout = o;
            memset(m_idle, 0, bytes);
            DrawNoCamera(o.width, o.height);
            Convert(o, m_idle);
        }
        memcpy(out, m_idle, bytes);
        return true;
    }

private:
    HANDLE m_map = NULL;
    const BYTE* m_view = NULL;
    DWORD m_lastTry = 0;
    BYTE* m_bgr = NULL;
    size_t m_cap = 0;
    BYTE* m_idle = NULL;
    size_t m_idleBytes = 0;
    OutputLayout m_idleLayout = {};

    static bool Same(const OutputLayout& a, const OutputLayout& b) {
        return a.kind == b.kind && a.width == b.width && a.height == b.height &&
               a.strideWidth == b.strideWidth && a.bufferHeight == b.bufferHeight && a.topDown == b.topDown;
    }

    void Close() {
        if (m_view) UnmapViewOfFile(m_view);
        if (m_map) CloseHandle(m_map);
        m_view = NULL; m_map = NULL;
    }

    bool Open() {
        if (m_view) return true;
        DWORD now = GetTickCount();
        if (m_lastTry && now - m_lastTry < 250) return false;
        m_lastTry = now ? now : 1;
        m_map = OpenFileMappingW(FILE_MAP_READ, FALSE, PWC_MAPPING_NAME);
        if (!m_map) return false;
        m_view = (const BYTE*)MapViewOfFile(m_map, FILE_MAP_READ, 0, 0, PWC_MAPPING_BYTES);
        if (!m_view) Close();
        return m_view != NULL;
    }

    bool ReadFrame(int w, int h) {
        if (!Open()) return false;
        const volatile PwcHeader* hd = (const volatile PwcHeader*)m_view;
        if (hd->magic != PWC_MAGIC || hd->version != PWC_VERSION || !hd->counter) return false;
        if (GetTickCount() - hd->heartbeat > PWC_TIMEOUT_MS) return false;
        for (int attempt = 0; attempt < 5; attempt++) {
            DWORD idx = hd->latest;
            if (idx >= PWC_SLOTS) return false;
            const BYTE* base = m_view + PWC_HEADER_BYTES + idx * PWC_SLOT_BYTES;
            const volatile PwcSlot* s = (const volatile PwcSlot*)base;
            DWORD seq = s->seq;
            MemoryBarrier();
            // Copy the fields once and check them: another process owns this memory.
            DWORD sw = s->width, sh = s->height, st = s->stride;
            if (!(seq & 1)) {
                if (!sw || !sh || sw > PWC_MAX_DIM || sh > PWC_MAX_DIM ||
                    st < sw * 3 || st > PWC_MAX_PIXELS || (ULONGLONG)st * sh > PWC_MAX_PIXELS)
                    return false;
                Fit(base + 64, (int)sw, (int)sh, (int)st, w, h);
                MemoryBarrier();
                if (s->seq == seq) return true;
            }
            Sleep(1);
        }
        return false;
    }

    // Scale to fit inside w*h, keeping the aspect ratio, with black bars.
    void Fit(const BYTE* src, int sw, int sh, int st, int w, int h) {
        if (sw == w && sh == h) {
            for (int y = 0; y < h; y++) memcpy(m_bgr + (size_t)y * w * 3, src + (size_t)y * st, w * 3);
            return;
        }
        int dw = w, dh = (int)((LONGLONG)w * sh / sw);
        if (dh > h) { dh = h; dw = (int)((LONGLONG)h * sw / sh); }
        if (dw < 1) dw = 1;
        if (dh < 1) dh = 1;
        int ox = (w - dw) / 2, oy = (h - dh) / 2;
        memset(m_bgr, 0, (size_t)w * h * 3);
        int stepX = (int)(((LONGLONG)sw << 16) / dw), stepY = (int)(((LONGLONG)sh << 16) / dh);
        for (int y = 0; y < dh; y++) {
            int fy = (int)((LONGLONG)y * stepY + stepY / 2 - 32768);
            if (fy < 0) fy = 0;
            int y0 = fy >> 16, wy = (fy >> 8) & 255;
            if (y0 >= sh - 1) { y0 = sh - 1; wy = 0; }
            const BYTE* a = src + (size_t)y0 * st;
            const BYTE* b = wy ? a + st : a;
            BYTE* d = m_bgr + ((size_t)(oy + y) * w + ox) * 3;
            for (int x = 0; x < dw; x++, d += 3) {
                int fx = (int)((LONGLONG)x * stepX + stepX / 2 - 32768);
                if (fx < 0) fx = 0;
                int x0 = fx >> 16, wx = (fx >> 8) & 255;
                if (x0 >= sw - 1) { x0 = sw - 1; wx = 0; }
                int p = x0 * 3, q = wx ? p + 3 : p;
                for (int c = 0; c < 3; c++) {
                    int top = a[p + c] * (256 - wx) + a[q + c] * wx;
                    int bot = b[p + c] * (256 - wx) + b[q + c] * wx;
                    d[c] = (BYTE)((top * (256 - wy) + bot * wy + 32768) >> 16);
                }
            }
        }
    }

    // Draws a mask in one color. (left, top) is its place in a 1920x1080 picture, from the middle.
    // Averaging the mask keeps small sizes smooth.
    void DrawMask(int w, int h, const BYTE* mask, int mw, int mh, int left, int top, const BYTE* ink) {
        int num = w * 1080 < h * 1920 ? w : h, den = num == w ? 1920 : 1080;
        int tw = mw * num / den, th = mh * num / den, ox = w / 2 + left * num / den, oy = h / 2 + top * num / den;
        for (int y = 0; y < th; y++) for (int x = 0; x < tw; x++) {
            int x0 = x * mw / tw, x1 = (x + 1) * mw / tw, y0 = y * mh / th, y1 = (y + 1) * mh / th;
            int sum = 0;
            for (int j = y0; j < y1; j++) for (int i = x0; i < x1; i++) sum += mask[j * mw + i];
            int a = sum / ((x1 - x0) * (y1 - y0));
            BYTE* p = m_bgr + ((size_t)(oy + y) * w + ox + x) * 3;
            for (int c = 0; c < 3; c++) p[c] = (BYTE)((p[c] * (255 - a) + ink[c] * a) / 255);
        }
    }

    // Plain dark picture with the icon and the text in the middle.
    void DrawNoCamera(int w, int h) {
        const BYTE back[3] = {30, 26, 24}, gray[3] = {184, 161, 147}, yellow[3] = {26, 194, 255}, white[3] = {225, 220, 215};
        for (size_t i = 0; i < (size_t)w * h * 3; i++) m_bgr[i] = back[i % 3];
        const int gap = 44, top = -(ICON_SIZE + gap + TEXT_H) / 2;
        DrawMask(w, h, PHONE_MASK, ICON_SIZE, ICON_SIZE, -ICON_SIZE / 2, top, gray);
        DrawMask(w, h, LENS_MASK, ICON_SIZE, ICON_SIZE, -ICON_SIZE / 2, top, yellow);
        DrawMask(w, h, TEXT_MASK, TEXT_W, TEXT_H, -TEXT_W / 2, top + ICON_SIZE + gap, white);
    }

    static BYTE Y(const BYTE* p) { return (BYTE)(((66 * p[2] + 129 * p[1] + 25 * p[0] + 128) >> 8) + 16); }
    static BYTE U(int b, int g, int r) { return (BYTE)(((-38 * r - 74 * g + 112 * b + 128) >> 8) + 128); }
    static BYTE V(int b, int g, int r) { return (BYTE)(((112 * r - 94 * g - 18 * b + 128) >> 8) + 128); }

    void Convert(const OutputLayout& o, BYTE* out) {
        const int w = o.width, h = o.height;
        if (o.kind == PK_RGB24) {
            size_t st = ((size_t)o.strideWidth * 3 + 3) & ~(size_t)3;
            for (int y = 0; y < h; y++) {
                int row = o.topDown ? y : o.bufferHeight - 1 - y;
                memcpy(out + row * st, m_bgr + (size_t)y * w * 3, w * 3);
            }
        } else if (o.kind == PK_YUY2) {
            for (int y = 0; y < h; y++) {
                const BYTE* s = m_bgr + (size_t)y * w * 3;
                BYTE* d = out + (size_t)y * o.strideWidth * 2;
                for (int x = 0; x < w; x += 2, s += 6, d += 4) {
                    int b = (s[0] + s[3]) / 2, g = (s[1] + s[4]) / 2, r = (s[2] + s[5]) / 2;
                    d[0] = Y(s); d[1] = U(b, g, r); d[2] = Y(s + 3); d[3] = V(b, g, r);
                }
            }
        } else {
            BYTE* uv = out + (size_t)o.strideWidth * o.bufferHeight;
            for (int y = 0; y < h; y += 2) {
                const BYTE* s = m_bgr + (size_t)y * w * 3;
                const BYTE* n = s + w * 3;
                BYTE* d0 = out + (size_t)y * o.strideWidth;
                BYTE* d1 = d0 + o.strideWidth;
                BYTE* c = uv + (size_t)(y / 2) * o.strideWidth;
                for (int x = 0; x < w; x += 2, s += 6, n += 6) {
                    d0[x] = Y(s); d0[x + 1] = Y(s + 3); d1[x] = Y(n); d1[x + 1] = Y(n + 3);
                    int b = (s[0] + s[3] + n[0] + n[3]) / 4, g = (s[1] + s[4] + n[1] + n[4]) / 4,
                        r = (s[2] + s[5] + n[2] + n[5]) / 4;
                    c[x] = U(b, g, r); c[x + 1] = V(b, g, r);
                }
            }
        }
    }
};
