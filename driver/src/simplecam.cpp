// SimpleCam virtual camera: a DirectShow capture source, no kernel driver.
// Apps load this DLL when they open the "SimpleCam" camera.
#include <windows.h>
#include <initguid.h>
#include <dshow.h>
#include <dvdmedia.h>
#include <new>
#include "frame_source.h"

#define CAMERA_NAME L"SimpleCam"

// {7A6C1E52-3B0D-4F7E-9C41-5D2B8E60A1F3}
static const GUID CLSID_SimpleCam =
    {0x7a6c1e52, 0x3b0d, 0x4f7e, {0x9c, 0x41, 0x5d, 0x2b, 0x8e, 0x60, 0xa1, 0xf3}};
#define CLSID_TEXT L"{7A6C1E52-3B0D-4F7E-9C41-5D2B8E60A1F3}"

static const GUID SUB_YUY2 = {0x32595559, 0, 0x10, {0x80, 0, 0, 0xaa, 0, 0x38, 0x9b, 0x71}};
static const GUID SUB_NV12 = {0x3231564e, 0, 0x10, {0x80, 0, 0, 0xaa, 0, 0x38, 0x9b, 0x71}};
static const GUID SUB_RGB24 = {0xe436eb7d, 0x524f, 0x11ce, {0x9f, 0x53, 0, 0x20, 0xaf, 0x0b, 0xa7, 0x70}};

// Declared here because its header differs between compilers.
static const GUID IID_KsPropertySet = {0x31efac30, 0x515c, 0x11d0, {0xa9, 0xaa, 0, 0xaa, 0, 0x61, 0xbe, 0x93}};
static const GUID PROPSET_Pin = {0x9b00f101, 0x1567, 0x11d1, {0xb3, 0xf1, 0, 0xaa, 0, 0x37, 0x61, 0xc5}};
static const GUID CATEGORY_Capture = {0xfb6c4281, 0x0353, 0x11d1, {0x90, 0x5f, 0, 0, 0xc0, 0xcc, 0x16, 0xba}};
struct IKsProps : IUnknown {
    virtual HRESULT STDMETHODCALLTYPE Set(REFGUID, DWORD, void*, DWORD, void*, DWORD) = 0;
    virtual HRESULT STDMETHODCALLTYPE Get(REFGUID, DWORD, void*, DWORD, void*, DWORD, DWORD*) = 0;
    virtual HRESULT STDMETHODCALLTYPE QuerySupported(REFGUID, DWORD, DWORD*) = 0;
};

static HINSTANCE g_dll;
static LONG g_objects;

struct Lock {
    CRITICAL_SECTION& c;
    explicit Lock(CRITICAL_SECTION& s) : c(s) { EnterCriticalSection(&c); }
    ~Lock() { LeaveCriticalSection(&c); }
};

// ---------------------------------------------------------------- media types

static const struct { int w, h; } SIZES[] = {{1280, 720}, {1920, 1080}, {640, 480}, {640, 360}};
static const PixelKind KINDS[] = {PK_YUY2, PK_NV12, PK_RGB24};
static const int N_SIZES = 4, N_KINDS = 3, N_TYPES = N_SIZES * N_KINDS;
static const LONGLONG FRAME_30 = 333333, FRAME_MIN = 166666, FRAME_MAX = 2000000;

struct Format { OutputLayout o; LONGLONG frame; };

static DWORD ImageBytes(PixelKind k, int w, int h) {
    if (k == PK_YUY2) return w * h * 2;
    if (k == PK_NV12) return w * h * 3 / 2;
    return ((w * 3 + 3) & ~3) * h;
}
static DWORD ImageBytes(const OutputLayout& o) { return ImageBytes(o.kind, o.strideWidth, o.bufferHeight); }

static Format FormatAt(int i) {
    Format f;
    f.o.kind = KINDS[i % N_KINDS];
    f.o.width = f.o.strideWidth = SIZES[i / N_KINDS].w;
    f.o.height = f.o.bufferHeight = SIZES[i / N_KINDS].h;
    f.o.topDown = false;
    f.frame = FRAME_30;
    return f;
}

static void FreeType(AM_MEDIA_TYPE& m) {
    if (m.pbFormat) CoTaskMemFree(m.pbFormat);
    if (m.pUnk) m.pUnk->Release();
    ZeroMemory(&m, sizeof(m));
}
static void DeleteType(AM_MEDIA_TYPE* m) { if (m) { FreeType(*m); CoTaskMemFree(m); } }

static HRESULT MakeType(const Format& f, AM_MEDIA_TYPE* m) {
    ZeroMemory(m, sizeof(*m));
    VIDEOINFOHEADER* v = (VIDEOINFOHEADER*)CoTaskMemAlloc(sizeof(VIDEOINFOHEADER));
    if (!v) return E_OUTOFMEMORY;
    ZeroMemory(v, sizeof(*v));
    const OutputLayout& o = f.o;
    BITMAPINFOHEADER& b = v->bmiHeader;
    b.biSize = sizeof(b);
    b.biWidth = o.strideWidth;
    b.biHeight = o.topDown ? -o.bufferHeight : o.bufferHeight;
    b.biPlanes = 1;
    b.biBitCount = o.kind == PK_YUY2 ? 16 : o.kind == PK_NV12 ? 12 : 24;
    b.biCompression = o.kind == PK_YUY2 ? 0x32595559 : o.kind == PK_NV12 ? 0x3231564e : BI_RGB;
    b.biSizeImage = ImageBytes(o);
    if (o.strideWidth != o.width || o.bufferHeight != o.height)
        SetRect(&v->rcSource, 0, 0, o.width, o.height), v->rcTarget = v->rcSource;
    v->AvgTimePerFrame = f.frame;
    v->dwBitRate = (DWORD)(b.biSizeImage * 8.0 * 10000000.0 / f.frame);
    m->majortype = MEDIATYPE_Video;
    m->subtype = o.kind == PK_YUY2 ? SUB_YUY2 : o.kind == PK_NV12 ? SUB_NV12 : SUB_RGB24;
    m->bFixedSizeSamples = TRUE;
    m->lSampleSize = b.biSizeImage;
    m->formattype = FORMAT_VideoInfo;
    m->cbFormat = sizeof(VIDEOINFOHEADER);
    m->pbFormat = (BYTE*)v;
    return S_OK;
}
static HRESULT NewType(const Format& f, AM_MEDIA_TYPE** out) {
    *out = (AM_MEDIA_TYPE*)CoTaskMemAlloc(sizeof(AM_MEDIA_TYPE));
    if (!*out) return E_OUTOFMEMORY;
    HRESULT hr = MakeType(f, *out);
    if (FAILED(hr)) { CoTaskMemFree(*out); *out = NULL; }
    return hr;
}

// Reads a media type; false if this camera cannot produce it.
static bool ParseType(const AM_MEDIA_TYPE* m, Format* f) {
    if (!m || m->majortype != MEDIATYPE_Video || !m->pbFormat) return false;
    if (m->subtype == SUB_YUY2) f->o.kind = PK_YUY2;
    else if (m->subtype == SUB_NV12) f->o.kind = PK_NV12;
    else if (m->subtype == SUB_RGB24) f->o.kind = PK_RGB24;
    else return false;
    RECT src, dst;
    LONGLONG frame;
    BITMAPINFOHEADER b;
    if (m->formattype == FORMAT_VideoInfo && m->cbFormat >= sizeof(VIDEOINFOHEADER)) {
        const VIDEOINFOHEADER* v = (const VIDEOINFOHEADER*)m->pbFormat;
        src = v->rcSource; dst = v->rcTarget; frame = v->AvgTimePerFrame; b = v->bmiHeader;
    } else if (m->formattype == FORMAT_VideoInfo2 && m->cbFormat >= sizeof(VIDEOINFOHEADER2)) {
        const VIDEOINFOHEADER2* v = (const VIDEOINFOHEADER2*)m->pbFormat;
        src = v->rcSource; dst = v->rcTarget; frame = v->AvgTimePerFrame; b = v->bmiHeader;
    } else return false;
    if (b.biWidth <= 0 || b.biWidth > 8192 || b.biHeight == 0 || b.biHeight > 8192 || b.biHeight < -8192)
        return false;
    int bw = b.biWidth, bh = b.biHeight < 0 ? -b.biHeight : b.biHeight;
    const RECT& r = IsRectEmpty(&dst) ? src : dst;
    int w = bw, h = bh;
    if (!IsRectEmpty(&r)) {
        if (r.left || r.top || r.right > bw || r.bottom > bh) return false;
        w = r.right; h = r.bottom;
    }
    bool known = false;
    for (int i = 0; i < N_SIZES; i++) known |= SIZES[i].w == w && SIZES[i].h == h;
    if (!known || (bw & 1) || (bh & 1)) return false;
    f->o.width = w; f->o.height = h;
    f->o.strideWidth = bw; f->o.bufferHeight = bh;
    f->o.topDown = b.biHeight < 0;
    f->frame = frame <= 0 ? FRAME_30 : frame < FRAME_MIN ? FRAME_MIN : frame > FRAME_MAX ? FRAME_MAX : frame;
    return true;
}

// --------------------------------------------------------------- enumerators

class PinEnum : public IEnumPins {
    LONG m_ref; IPin* m_pin; ULONG m_pos;
public:
    PinEnum(IPin* p, ULONG pos) : m_ref(1), m_pin(p), m_pos(pos) { p->AddRef(); InterlockedIncrement(&g_objects); }
    virtual ~PinEnum() { m_pin->Release(); InterlockedDecrement(&g_objects); }
    STDMETHODIMP QueryInterface(REFIID i, void** p) {
        if (!p) return E_POINTER;
        *p = (i == IID_IUnknown || i == IID_IEnumPins) ? this : NULL;
        if (!*p) return E_NOINTERFACE;
        AddRef(); return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() { return InterlockedIncrement(&m_ref); }
    STDMETHODIMP_(ULONG) Release() { LONG r = InterlockedDecrement(&m_ref); if (!r) delete this; return r; }
    STDMETHODIMP Next(ULONG n, IPin** out, ULONG* got) {
        if (!out || (n > 1 && !got)) return E_POINTER;
        ULONG c = 0;
        if (n && !m_pos) { out[0] = m_pin; m_pin->AddRef(); m_pos = 1; c = 1; }
        if (got) *got = c;
        return c == n ? S_OK : S_FALSE;
    }
    STDMETHODIMP Skip(ULONG n) { if (n > 1 - m_pos) { m_pos = 1; return S_FALSE; } m_pos += n; return S_OK; }
    STDMETHODIMP Reset() { m_pos = 0; return S_OK; }
    STDMETHODIMP Clone(IEnumPins** out) {
        if (!out) return E_POINTER;
        *out = new (std::nothrow) PinEnum(m_pin, m_pos);
        return *out ? S_OK : E_OUTOFMEMORY;
    }
};

class TypeEnum : public IEnumMediaTypes {
    LONG m_ref; bool m_single; Format m_fmt; ULONG m_pos;
    ULONG Count() const { return m_single ? 1 : N_TYPES; }
public:
    // single: SetFormat was called, so only that format is offered.
    TypeEnum(bool single, const Format& f, ULONG pos) : m_ref(1), m_single(single), m_fmt(f), m_pos(pos) { InterlockedIncrement(&g_objects); }
    virtual ~TypeEnum() { InterlockedDecrement(&g_objects); }
    STDMETHODIMP QueryInterface(REFIID i, void** p) {
        if (!p) return E_POINTER;
        *p = (i == IID_IUnknown || i == IID_IEnumMediaTypes) ? this : NULL;
        if (!*p) return E_NOINTERFACE;
        AddRef(); return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() { return InterlockedIncrement(&m_ref); }
    STDMETHODIMP_(ULONG) Release() { LONG r = InterlockedDecrement(&m_ref); if (!r) delete this; return r; }
    STDMETHODIMP Next(ULONG n, AM_MEDIA_TYPE** out, ULONG* got) {
        if (!out || (n > 1 && !got)) return E_POINTER;
        ULONG c = 0;
        while (c < n && m_pos < Count()) {
            if (FAILED(NewType(m_single ? m_fmt : FormatAt(m_pos), &out[c]))) break;
            c++; m_pos++;
        }
        if (got) *got = c;
        return c == n ? S_OK : S_FALSE;
    }
    STDMETHODIMP Skip(ULONG n) {
        if (n > Count() - m_pos) { m_pos = Count(); return S_FALSE; }
        m_pos += n; return S_OK;
    }
    STDMETHODIMP Reset() { m_pos = 0; return S_OK; }
    STDMETHODIMP Clone(IEnumMediaTypes** out) {
        if (!out) return E_POINTER;
        *out = new (std::nothrow) TypeEnum(m_single, m_fmt, m_pos);
        return *out ? S_OK : E_OUTOFMEMORY;
    }
};

// ----------------------------------------------------------------- the camera

class Camera;

// The pin is part of the filter and shares its reference count.
class CameraPin : public IPin, public IAMStreamConfig, public IKsProps, public IQualityControl {
public:
    Camera* m_cam;
    IPin* m_peer = NULL;
    IMemInputPin* m_input = NULL;
    IMemAllocator* m_alloc = NULL;
    Format m_fmt = FormatAt(0);
    bool m_chosen = false;
    HANDLE m_thread = NULL, m_stop = NULL;

    explicit CameraPin(Camera* c) : m_cam(c) {}
    virtual ~CameraPin() {}

    STDMETHODIMP QueryInterface(REFIID i, void** p) {
        if (!p) return E_POINTER;
        if (i == IID_IUnknown || i == IID_IPin) *p = static_cast<IPin*>(this);
        else if (i == IID_IAMStreamConfig) *p = static_cast<IAMStreamConfig*>(this);
        else if (i == IID_KsPropertySet) *p = static_cast<IKsProps*>(this);
        else if (i == IID_IQualityControl) *p = static_cast<IQualityControl*>(this);
        else { *p = NULL; return E_NOINTERFACE; }
        AddRef(); return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef();
    STDMETHODIMP_(ULONG) Release();

    // IPin
    STDMETHODIMP Connect(IPin* peer, const AM_MEDIA_TYPE* want);
    STDMETHODIMP ReceiveConnection(IPin*, const AM_MEDIA_TYPE*) { return E_UNEXPECTED; }
    STDMETHODIMP Disconnect();
    STDMETHODIMP ConnectedTo(IPin** p);
    STDMETHODIMP ConnectionMediaType(AM_MEDIA_TYPE* m);
    STDMETHODIMP QueryPinInfo(PIN_INFO* p);
    STDMETHODIMP QueryDirection(PIN_DIRECTION* d) { if (!d) return E_POINTER; *d = PINDIR_OUTPUT; return S_OK; }
    STDMETHODIMP QueryId(LPWSTR* id) {
        if (!id) return E_POINTER;
        *id = (LPWSTR)CoTaskMemAlloc(sizeof(L"Capture"));
        if (!*id) return E_OUTOFMEMORY;
        memcpy(*id, L"Capture", sizeof(L"Capture")); return S_OK;
    }
    STDMETHODIMP QueryAccept(const AM_MEDIA_TYPE* m) { Format f; return ParseType(m, &f) ? S_OK : S_FALSE; }
    STDMETHODIMP EnumMediaTypes(IEnumMediaTypes** e);
    STDMETHODIMP QueryInternalConnections(IPin**, ULONG*) { return E_NOTIMPL; }
    STDMETHODIMP EndOfStream() { return E_UNEXPECTED; }
    STDMETHODIMP BeginFlush() { return E_UNEXPECTED; }
    STDMETHODIMP EndFlush() { return E_UNEXPECTED; }
    STDMETHODIMP NewSegment(REFERENCE_TIME, REFERENCE_TIME, double) { return S_OK; }

    // IAMStreamConfig
    STDMETHODIMP SetFormat(AM_MEDIA_TYPE* m);
    STDMETHODIMP GetFormat(AM_MEDIA_TYPE** m);
    STDMETHODIMP GetNumberOfCapabilities(int* n, int* size) {
        if (!n || !size) return E_POINTER;
        *n = N_TYPES; *size = sizeof(VIDEO_STREAM_CONFIG_CAPS); return S_OK;
    }
    STDMETHODIMP GetStreamCaps(int i, AM_MEDIA_TYPE** m, BYTE* caps);

    // IKsPropertySet: tells apps this is a capture pin
    STDMETHODIMP Set(REFGUID, DWORD, void*, DWORD, void*, DWORD) { return E_NOTIMPL; }
    STDMETHODIMP Get(REFGUID set, DWORD id, void*, DWORD, void* data, DWORD size, DWORD* got) {
        if (set != PROPSET_Pin) return E_PROP_SET_UNSUPPORTED;
        if (id != 0) return E_PROP_ID_UNSUPPORTED;
        if (!data && !got) return E_POINTER;
        if (got) *got = sizeof(GUID);
        if (!data) return S_OK;
        if (size < sizeof(GUID)) return E_UNEXPECTED;
        *(GUID*)data = CATEGORY_Capture; return S_OK;
    }
    STDMETHODIMP QuerySupported(REFGUID set, DWORD id, DWORD* s) {
        if (set != PROPSET_Pin) return E_PROP_SET_UNSUPPORTED;
        if (id != 0) return E_PROP_ID_UNSUPPORTED;
        if (s) *s = 1; // KSPROPERTY_SUPPORT_GET
        return S_OK;
    }

    // IQualityControl: a live camera ignores quality hints
    STDMETHODIMP Notify(IBaseFilter*, Quality) { return S_OK; }
    STDMETHODIMP SetSink(IQualityControl*) { return S_OK; }

    HRESULT TryType(IPin* peer, const Format& f);
    HRESULT AgreeAllocator(IPin* peer, const Format& f);
    void Clear();
    HRESULT StartStream();
    void StopStream();
    static DWORD WINAPI ThreadMain(void* p);
    void Stream();
};

class Camera : public IBaseFilter, public IAMFilterMiscFlags {
public:
    LONG m_ref = 1;
    CRITICAL_SECTION m_lock;       // graph state
    CRITICAL_SECTION m_clockLock;  // clock + start time, also used by the thread
    FILTER_STATE m_state = State_Stopped;
    IReferenceClock* m_clock = NULL;
    REFERENCE_TIME m_start = 0;
    bool m_running = false;
    IFilterGraph* m_graph = NULL;  // not ref-counted, as DirectShow requires
    WCHAR m_name[128];
    CameraPin m_pin;

    Camera() : m_pin(this) {
        InitializeCriticalSection(&m_lock);
        InitializeCriticalSection(&m_clockLock);
        lstrcpynW(m_name, CAMERA_NAME, 128);
        InterlockedIncrement(&g_objects);
    }
    virtual ~Camera() {
        m_pin.StopStream();
        m_pin.Clear();
        if (m_clock) m_clock->Release();
        DeleteCriticalSection(&m_clockLock);
        DeleteCriticalSection(&m_lock);
        InterlockedDecrement(&g_objects);
    }

    STDMETHODIMP QueryInterface(REFIID i, void** p) {
        if (!p) return E_POINTER;
        if (i == IID_IUnknown || i == IID_IPersist || i == IID_IMediaFilter || i == IID_IBaseFilter)
            *p = static_cast<IBaseFilter*>(this);
        else if (i == IID_IAMFilterMiscFlags) *p = static_cast<IAMFilterMiscFlags*>(this);
        else { *p = NULL; return E_NOINTERFACE; }
        AddRef(); return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() { return InterlockedIncrement(&m_ref); }
    STDMETHODIMP_(ULONG) Release() { LONG r = InterlockedDecrement(&m_ref); if (!r) delete this; return r; }

    STDMETHODIMP GetClassID(CLSID* c) { if (!c) return E_POINTER; *c = CLSID_SimpleCam; return S_OK; }
    STDMETHODIMP_(ULONG) GetMiscFlags() { return AM_FILTER_MISC_FLAGS_IS_SOURCE; }

    STDMETHODIMP Stop() {
        Lock l(m_lock);
        { Lock c(m_clockLock); m_running = false; }
        m_pin.StopStream();
        m_state = State_Stopped;
        return S_OK;
    }
    STDMETHODIMP Pause() {
        Lock l(m_lock);
        { Lock c(m_clockLock); m_running = false; }
        if (m_state == State_Stopped) {
            HRESULT hr = m_pin.StartStream();
            if (FAILED(hr)) return hr;
        }
        m_state = State_Paused;
        return S_OK;
    }
    STDMETHODIMP Run(REFERENCE_TIME start) {
        Lock l(m_lock);
        if (m_state == State_Stopped) {
            HRESULT hr = m_pin.StartStream();
            if (FAILED(hr)) return hr;
        }
        { Lock c(m_clockLock); m_start = start; m_running = true; }
        m_state = State_Running;
        return S_OK;
    }
    STDMETHODIMP GetState(DWORD, FILTER_STATE* s) { if (!s) return E_POINTER; *s = m_state; return S_OK; }
    STDMETHODIMP SetSyncSource(IReferenceClock* c) {
        Lock l(m_clockLock);
        if (c) c->AddRef();
        if (m_clock) m_clock->Release();
        m_clock = c; return S_OK;
    }
    STDMETHODIMP GetSyncSource(IReferenceClock** c) {
        if (!c) return E_POINTER;
        Lock l(m_clockLock);
        *c = m_clock;
        if (m_clock) m_clock->AddRef();
        return S_OK;
    }
    STDMETHODIMP EnumPins(IEnumPins** e) {
        if (!e) return E_POINTER;
        *e = new (std::nothrow) PinEnum(&m_pin, 0);
        return *e ? S_OK : E_OUTOFMEMORY;
    }
    STDMETHODIMP FindPin(LPCWSTR id, IPin** p) {
        if (!id || !p) return E_POINTER;
        if (lstrcmpW(id, L"Capture")) { *p = NULL; return VFW_E_NOT_FOUND; }
        *p = &m_pin; m_pin.AddRef(); return S_OK;
    }
    STDMETHODIMP QueryFilterInfo(FILTER_INFO* f) {
        if (!f) return E_POINTER;
        lstrcpynW(f->achName, m_name, 128);
        f->pGraph = m_graph;
        if (m_graph) m_graph->AddRef();
        return S_OK;
    }
    STDMETHODIMP JoinFilterGraph(IFilterGraph* g, LPCWSTR name) {
        Lock l(m_lock);
        m_graph = g;
        lstrcpynW(m_name, name ? name : CAMERA_NAME, 128);
        return S_OK;
    }
    STDMETHODIMP QueryVendorInfo(LPWSTR*) { return E_NOTIMPL; }

    REFERENCE_TIME StreamTime() {
        Lock l(m_clockLock);
        REFERENCE_TIME now = 0;
        if (!m_running || !m_clock || FAILED(m_clock->GetTime(&now))) return -1;
        return now > m_start ? now - m_start : 0;
    }
};

STDMETHODIMP_(ULONG) CameraPin::AddRef() { return m_cam->AddRef(); }
STDMETHODIMP_(ULONG) CameraPin::Release() { return m_cam->Release(); }

STDMETHODIMP CameraPin::EnumMediaTypes(IEnumMediaTypes** e) {
    if (!e) return E_POINTER;
    Lock l(m_cam->m_lock);
    *e = new (std::nothrow) TypeEnum(m_chosen, m_fmt, 0);
    return *e ? S_OK : E_OUTOFMEMORY;
}

void CameraPin::Clear() {
    if (m_alloc) { m_alloc->Release(); m_alloc = NULL; }
    if (m_input) { m_input->Release(); m_input = NULL; }
    if (m_peer) { m_peer->Release(); m_peer = NULL; }
}

HRESULT CameraPin::AgreeAllocator(IPin* peer, const Format& f) {
    HRESULT hr = peer->QueryInterface(IID_IMemInputPin, (void**)&m_input);
    if (FAILED(hr)) return hr;
    ALLOCATOR_PROPERTIES need = {0, 0, 0, 0}, got;
    m_input->GetAllocatorRequirements(&need);
    if (need.cBuffers < 3) need.cBuffers = 3;
    if (need.cbBuffer < (long)ImageBytes(f.o)) need.cbBuffer = ImageBytes(f.o);
    if (need.cbAlign < 1) need.cbAlign = 1;
    // First the other side's allocator, then a standard one.
    for (int own = 0; own < 2; own++) {
        IMemAllocator* a = NULL;
        hr = own ? CoCreateInstance(CLSID_MemoryAllocator, NULL, CLSCTX_INPROC_SERVER, IID_IMemAllocator, (void**)&a)
                 : m_input->GetAllocator(&a);
        if (FAILED(hr) || !a) continue;
        hr = a->SetProperties(&need, &got);
        if (SUCCEEDED(hr) && got.cbBuffer < (long)ImageBytes(f.o)) hr = E_FAIL;
        if (SUCCEEDED(hr)) hr = m_input->NotifyAllocator(a, FALSE);
        if (SUCCEEDED(hr)) { m_alloc = a; return S_OK; }
        a->Release();
    }
    return FAILED(hr) ? hr : VFW_E_NO_ALLOCATOR;
}

HRESULT CameraPin::TryType(IPin* peer, const Format& f) {
    AM_MEDIA_TYPE m;
    HRESULT hr = MakeType(f, &m);
    if (FAILED(hr)) return hr;
    Format before = m_fmt;
    m_fmt = f;
    m_peer = peer; peer->AddRef();  // the peer may query us during ReceiveConnection
    hr = peer->ReceiveConnection(static_cast<IPin*>(this), &m);
    if (SUCCEEDED(hr)) {
        hr = AgreeAllocator(peer, f);
        if (FAILED(hr)) peer->Disconnect();
    }
    if (FAILED(hr)) { Clear(); m_fmt = before; }
    FreeType(m);
    return hr;
}

STDMETHODIMP CameraPin::Connect(IPin* peer, const AM_MEDIA_TYPE* want) {
    if (!peer) return E_POINTER;
    Lock l(m_cam->m_lock);
    if (m_peer) return VFW_E_ALREADY_CONNECTED;
    if (m_cam->m_state != State_Stopped) return VFW_E_NOT_STOPPED;
    PIN_DIRECTION d;
    if (FAILED(peer->QueryDirection(&d)) || d != PINDIR_INPUT) return VFW_E_INVALID_DIRECTION;
    if (want && want->formattype != GUID_NULL) {
        Format f;
        if (!ParseType(want, &f)) return VFW_E_TYPE_NOT_ACCEPTED;
        return FAILED(TryType(peer, f)) ? VFW_E_TYPE_NOT_ACCEPTED : S_OK;
    }
    if (want && want->majortype != GUID_NULL && want->majortype != MEDIATYPE_Video) return VFW_E_TYPE_NOT_ACCEPTED;
    for (int i = 0; i < (m_chosen ? 1 : N_TYPES); i++) {
        Format f = m_chosen ? m_fmt : FormatAt(i);
        const GUID& sub = f.o.kind == PK_YUY2 ? SUB_YUY2 : f.o.kind == PK_NV12 ? SUB_NV12 : SUB_RGB24;
        if (want && want->subtype != GUID_NULL && want->subtype != sub) continue;
        if (SUCCEEDED(TryType(peer, f))) return S_OK;
    }
    return VFW_E_NO_ACCEPTABLE_TYPES;
}

STDMETHODIMP CameraPin::Disconnect() {
    Lock l(m_cam->m_lock);
    if (m_cam->m_state != State_Stopped) return VFW_E_NOT_STOPPED;
    if (!m_peer) return S_FALSE;
    Clear();
    return S_OK;
}
STDMETHODIMP CameraPin::ConnectedTo(IPin** p) {
    if (!p) return E_POINTER;
    Lock l(m_cam->m_lock);
    *p = m_peer;
    if (!m_peer) return VFW_E_NOT_CONNECTED;
    m_peer->AddRef(); return S_OK;
}
STDMETHODIMP CameraPin::ConnectionMediaType(AM_MEDIA_TYPE* m) {
    if (!m) return E_POINTER;
    Lock l(m_cam->m_lock);
    if (!m_peer) { ZeroMemory(m, sizeof(*m)); return VFW_E_NOT_CONNECTED; }
    return MakeType(m_fmt, m);
}
STDMETHODIMP CameraPin::QueryPinInfo(PIN_INFO* p) {
    if (!p) return E_POINTER;
    p->pFilter = m_cam; m_cam->AddRef();
    p->dir = PINDIR_OUTPUT;
    lstrcpynW(p->achName, L"Capture", 128);
    return S_OK;
}

STDMETHODIMP CameraPin::SetFormat(AM_MEDIA_TYPE* m) {
    IFilterGraph* graph = NULL;
    {
        Lock l(m_cam->m_lock);
        if (m_cam->m_state != State_Stopped) return VFW_E_NOT_STOPPED;
        Format f = FormatAt(0);
        if (m && !ParseType(m, &f)) return VFW_E_INVALIDMEDIATYPE;
        if (m_peer) {
            if (m && m_peer->QueryAccept(m) != S_OK) return VFW_E_INVALIDMEDIATYPE;
            graph = m_cam->m_graph;
            if (graph) graph->AddRef();
        }
        m_fmt = f;
        m_chosen = m != NULL;
    }
    HRESULT hr = S_OK;
    if (graph) { hr = graph->Reconnect(static_cast<IPin*>(this)); graph->Release(); }
    return hr;
}
STDMETHODIMP CameraPin::GetFormat(AM_MEDIA_TYPE** m) {
    if (!m) return E_POINTER;
    Lock l(m_cam->m_lock);
    return NewType(m_fmt, m);
}
STDMETHODIMP CameraPin::GetStreamCaps(int i, AM_MEDIA_TYPE** m, BYTE* caps) {
    if (!m || !caps) return E_POINTER;
    if (i < 0) return E_INVALIDARG;
    if (i >= N_TYPES) return S_FALSE;
    Format f = FormatAt(i);
    HRESULT hr = NewType(f, m);
    if (FAILED(hr)) return hr;
    VIDEO_STREAM_CONFIG_CAPS* c = (VIDEO_STREAM_CONFIG_CAPS*)caps;
    ZeroMemory(c, sizeof(*c));
    SIZE s = {f.o.width, f.o.height};
    c->guid = FORMAT_VideoInfo;
    c->InputSize = c->MinCroppingSize = c->MaxCroppingSize = c->MinOutputSize = c->MaxOutputSize = s;
    c->CropGranularityX = c->CropGranularityY = c->CropAlignX = c->CropAlignY = 1;
    c->OutputGranularityX = c->OutputGranularityY = 1;
    c->MinFrameInterval = FRAME_MIN;
    c->MaxFrameInterval = FRAME_MAX;
    double bits = ImageBytes(f.o) * 8.0 * 10000000.0;
    c->MinBitsPerSecond = (LONG)(bits / FRAME_MAX);
    double top = bits / FRAME_MIN;
    c->MaxBitsPerSecond = top > 2147483647.0 ? 2147483647 : (LONG)top;
    return S_OK;
}

HRESULT CameraPin::StartStream() {
    if (!m_peer || m_thread) return S_OK;
    HRESULT hr = m_alloc->Commit();
    if (FAILED(hr)) return hr;
    m_stop = CreateEventW(NULL, TRUE, FALSE, NULL);
    m_thread = m_stop ? CreateThread(NULL, 0, ThreadMain, this, 0, NULL) : NULL;
    if (!m_thread) {
        if (m_stop) CloseHandle(m_stop);
        m_stop = NULL;
        m_alloc->Decommit();
        return E_FAIL;
    }
    return S_OK;
}
void CameraPin::StopStream() {
    if (!m_thread) return;
    SetEvent(m_stop);
    m_alloc->Decommit();  // wakes the thread if it waits for a buffer
    WaitForSingleObject(m_thread, INFINITE);
    CloseHandle(m_thread); CloseHandle(m_stop);
    m_thread = m_stop = NULL;
}
DWORD WINAPI CameraPin::ThreadMain(void* p) {
    HRESULT hr = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    ((CameraPin*)p)->Stream();
    if (SUCCEEDED(hr)) CoUninitialize();
    return 0;
}

// Must not take m_cam->m_lock: Stop() holds it while waiting for this thread.
void CameraPin::Stream() {
    FrameSource source;
    Format f = m_fmt;
    LARGE_INTEGER freq, now;
    QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&now);
    LONGLONG due = now.QuadPart;
    REFERENCE_TIME last = -1;
    bool first = true;
    HANDLE timer = CreateWaitableTimerExW(NULL, NULL, 2 /* high resolution */, TIMER_ALL_ACCESS);
    if (!timer) timer = CreateWaitableTimerW(NULL, FALSE, NULL);
    for (;;) {
        LONGLONG period = f.frame * freq.QuadPart / 10000000;
        QueryPerformanceCounter(&now);
        if (now.QuadPart > due + period * 4) due = now.QuadPart;  // fell behind: do not burst
        LONGLONG left = (due - now.QuadPart) * 10000000 / freq.QuadPart;
        if (left > 0 && timer) {
            LARGE_INTEGER t; t.QuadPart = -left;
            SetWaitableTimer(timer, &t, 0, NULL, NULL, FALSE);
            HANDLE h[2] = {m_stop, timer};
            if (WaitForMultipleObjects(2, h, FALSE, 1000) == WAIT_OBJECT_0) break;
        } else if (WaitForSingleObject(m_stop, 0) == WAIT_OBJECT_0) break;
        due += period;

        IMediaSample* s = NULL;
        if (FAILED(m_alloc->GetBuffer(&s, NULL, NULL, 0)) || !s) {
            if (WaitForSingleObject(m_stop, 10) == WAIT_OBJECT_0) break;
            continue;
        }
        AM_MEDIA_TYPE* change = NULL;  // renderers may ask for another stride
        if (s->GetMediaType(&change) == S_OK && change) {
            Format g;
            if (ParseType(change, &g)) { g.frame = f.frame; f = g; }
            DeleteType(change);
        }
        BYTE* data = NULL;
        DWORD bytes = ImageBytes(f.o);
        if (SUCCEEDED(s->GetPointer(&data)) && data && s->GetSize() >= (long)bytes && source.Render(f.o, data, bytes)) {
            s->SetActualDataLength(bytes);
            s->SetSyncPoint(TRUE);
            s->SetPreroll(FALSE);
            s->SetDiscontinuity(first);
            REFERENCE_TIME t = m_cam->StreamTime();
            if (t >= 0) {
                if (t <= last) t = last + 1;
                last = t;
                REFERENCE_TIME end = t + f.frame;
                s->SetTime(&t, &end);
            } else s->SetTime(NULL, NULL);
            first = false;
            m_input->Receive(s);
        }
        s->Release();
    }
    if (timer) CloseHandle(timer);
}

// --------------------------------------------------- class factory + registration

class Factory : public IClassFactory {
public:
    STDMETHODIMP QueryInterface(REFIID i, void** p) {
        if (!p) return E_POINTER;
        *p = (i == IID_IUnknown || i == IID_IClassFactory) ? this : NULL;
        return *p ? S_OK : E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() { return 2; }
    STDMETHODIMP_(ULONG) Release() { return 1; }
    STDMETHODIMP CreateInstance(IUnknown* outer, REFIID i, void** p) {
        if (!p) return E_POINTER;
        *p = NULL;
        if (outer) return CLASS_E_NOAGGREGATION;
        Camera* c = new (std::nothrow) Camera();
        if (!c) return E_OUTOFMEMORY;
        HRESULT hr = c->QueryInterface(i, p);
        c->Release();
        return hr;
    }
    STDMETHODIMP LockServer(BOOL b) { b ? InterlockedIncrement(&g_objects) : InterlockedDecrement(&g_objects); return S_OK; }
};
static Factory g_factory;

STDAPI DllGetClassObject(REFCLSID c, REFIID i, void** p) {
    if (c != CLSID_SimpleCam) { if (p) *p = NULL; return CLASS_E_CLASSNOTAVAILABLE; }
    return g_factory.QueryInterface(i, p);
}
STDAPI DllCanUnloadNow() { return g_objects ? S_FALSE : S_OK; }

static HRESULT WriteKey(const WCHAR* key, const WCHAR* name, const WCHAR* value) {
    HKEY k;
    LONG e = RegCreateKeyExW(HKEY_LOCAL_MACHINE, key, 0, NULL, 0, KEY_WRITE, NULL, &k, NULL);
    if (e == ERROR_SUCCESS) {
        e = RegSetValueExW(k, name, 0, REG_SZ, (const BYTE*)value, (lstrlenW(value) + 1) * sizeof(WCHAR));
        RegCloseKey(k);
    }
    return HRESULT_FROM_WIN32(e);
}

static HRESULT RegisterCamera(bool add) {
    HRESULT init = CoInitialize(NULL);
    IFilterMapper2* fm = NULL;
    HRESULT hr = CoCreateInstance(CLSID_FilterMapper2, NULL, CLSCTX_INPROC_SERVER, IID_IFilterMapper2, (void**)&fm);
    if (SUCCEEDED(hr)) {
        hr = fm->UnregisterFilter(&CLSID_VideoInputDeviceCategory, NULL, CLSID_SimpleCam);
        if (add) {
            REGPINTYPES type = {&MEDIATYPE_Video, &GUID_NULL};
            REGFILTERPINS pin;
            ZeroMemory(&pin, sizeof(pin));
            pin.strName = (LPWSTR)L"Capture";
            pin.bOutput = TRUE;
            pin.nMediaTypes = 1;
            pin.lpMediaType = &type;
            REGFILTER2 rf;
            ZeroMemory(&rf, sizeof(rf));
            rf.dwVersion = 1;
            rf.dwMerit = MERIT_DO_NOT_USE;
            rf.cPins = 1;
            rf.rgPins = &pin;
            hr = fm->RegisterFilter(CLSID_SimpleCam, CAMERA_NAME, NULL, &CLSID_VideoInputDeviceCategory, NULL, &rf);
        }
        fm->Release();
    }
    if (SUCCEEDED(init)) CoUninitialize();
    return hr;
}

STDAPI DllUnregisterServer() {
    RegisterCamera(false);
    RegDeleteKeyW(HKEY_LOCAL_MACHINE, L"Software\\Classes\\CLSID\\" CLSID_TEXT L"\\InprocServer32");
    RegDeleteKeyW(HKEY_LOCAL_MACHINE, L"Software\\Classes\\CLSID\\" CLSID_TEXT);
    return S_OK;
}
STDAPI DllRegisterServer() {
    WCHAR path[MAX_PATH];
    DWORD n = GetModuleFileNameW(g_dll, path, MAX_PATH);
    if (!n || n >= MAX_PATH) return E_FAIL;
    HRESULT hr = WriteKey(L"Software\\Classes\\CLSID\\" CLSID_TEXT, NULL, CAMERA_NAME);
    if (SUCCEEDED(hr)) hr = WriteKey(L"Software\\Classes\\CLSID\\" CLSID_TEXT L"\\InprocServer32", NULL, path);
    if (SUCCEEDED(hr)) hr = WriteKey(L"Software\\Classes\\CLSID\\" CLSID_TEXT L"\\InprocServer32", L"ThreadingModel", L"Both");
    if (SUCCEEDED(hr)) hr = RegisterCamera(true);
    if (FAILED(hr)) DllUnregisterServer();
    return hr;
}

BOOL WINAPI DllMain(HINSTANCE dll, DWORD why, LPVOID) {
    if (why == DLL_PROCESS_ATTACH) { g_dll = dll; DisableThreadLibraryCalls(dll); }
    return TRUE;
}
