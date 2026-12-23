// Shared-memory contract between the PC app (writer) and the camera DLL (reader).
// tests/simplecam.py implements the writer side. Keep the two in sync.
//
//   [Header 64 bytes][Slot 0][Slot 1][Slot 2]
//   Slot = [SlotHeader 64 bytes][pixels: BGR24, top row first]
//
// Writer: pick the slot after `latest`, make slot.seq odd, write size + pixels,
//         make slot.seq even, set `latest`, then update `counter` and `heartbeat`.
// Reader: copy from `latest`; if slot.seq was odd or changed meanwhile, retry.
#pragma once
#include <windows.h>

#define PWC_MAPPING_NAME L"Local\\SimpleCam_v1"

const DWORD PWC_MAGIC = 0x31435750;           // "PWC1"
const DWORD PWC_VERSION = 1;
const DWORD PWC_SLOTS = 3;
const DWORD PWC_MAX_DIM = 1920;               // max width or height (portrait is fine)
const DWORD PWC_MAX_PIXELS = 1920 * 1080 * 3; // bytes per slot
const DWORD PWC_HEADER_BYTES = 64;
const DWORD PWC_SLOT_BYTES = 64 + PWC_MAX_PIXELS;
const DWORD PWC_MAPPING_BYTES = PWC_HEADER_BYTES + PWC_SLOTS * PWC_SLOT_BYTES;
const DWORD PWC_TIMEOUT_MS = 3000;            // no heartbeat for this long = "No camera connected"

struct PwcHeader {
    DWORD magic, version;
    DWORD latest;     // slot index of the newest frame
    DWORD counter;    // frames written
    DWORD heartbeat;  // GetTickCount() of the last write
};
struct PwcSlot {
    DWORD seq, width, height, stride;
};
