// Opens "SimpleCam" the way a normal app does, checks every format and saves a snapshot.
#include <windows.h>
#include <initguid.h>
#include <dshow.h>
#include <stdio.h>
#include <string.h>
#include <vector>
#include "frame_protocol.h"

static const GUID CLSID_Grabber = {0xc1f400a0, 0x3f08, 0x11d3, {0x9f, 0x0b, 0, 0x60, 0x08, 0x03, 0x9e, 0x37}};
static const GUID CLSID_NullOut = {0xc1f400a4, 0x3f08, 0x11d3, {0x9f, 0x0b, 0, 0x60, 0x08, 0x03, 0x9e, 0x37}};
static const GUID IID_Grabber = {0x6b652fff, 0x11fe, 0x4fce, {0x92, 0xad, 0x02, 0x66, 0xb5, 0xd7, 0xc7, 0x8f}};
static const GUID IID_GrabberCB = {0x0579154a, 0x2b53, 0x4994, {0xb0, 0xd0, 0xe7, 0x73, 0x14, 0x8e, 0xff, 0x85}};
struct IGrabCB : IUnknown {
    virtual HRESULT STDMETHODCALLTYPE SampleCB(double, IMediaSample*) = 0;
    virtual HRESULT STDMETHODCALLTYPE BufferCB(double, BYTE*, long) = 0;
};
struct IGrab : IUnknown {
    virtual HRESULT STDMETHODCALLTYPE SetOneShot(BOOL) = 0;
    virtual HRESULT STDMETHODCALLTYPE SetMediaType(const AM_MEDIA_TYPE*) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetConnectedMediaType(AM_MEDIA_TYPE*) = 0;
    virtual HRESULT STDMETHODCALLTYPE SetBufferSamples(BOOL) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetCurrentBuffer(long*, long*) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetCurrentSample(IMediaSample**) = 0;
    virtual HRESULT STDMETHODCALLTYPE SetCallback(IGrabCB*, long) = 0;
};

struct Catcher : IGrabCB {
    CRITICAL_SECTION cs; int frames; LARGE_INTEGER first, latest; std::vector<BYTE> last;
    Catcher() : frames(0) { InitializeCriticalSection(&cs); }
    STDMETHODIMP QueryInterface(REFIID i, void** p) { *p = (i == IID_IUnknown || i == IID_GrabberCB) ? this : NULL; return *p ? S_OK : E_NOINTERFACE; }
    STDMETHODIMP_(ULONG) AddRef() { return 2; }
    STDMETHODIMP_(ULONG) Release() { return 1; }
    STDMETHODIMP SampleCB(double, IMediaSample*) { return S_OK; }
    STDMETHODIMP BufferCB(double, BYTE* p, long n) {
        EnterCriticalSection(&cs); last.assign(p, p + n); QueryPerformanceCounter(&latest); if (++frames == 5) first = latest; LeaveCriticalSection(&cs); return S_OK;
    }
};

static IBaseFilter* FindCamera() {
    ICreateDevEnum* de = NULL; IEnumMoniker* em = NULL; IMoniker* mk = NULL; IBaseFilter* found = NULL;
    CoCreateInstance(CLSID_SystemDeviceEnum, NULL, CLSCTX_INPROC_SERVER, IID_ICreateDevEnum, (void**)&de);
    if (!de || de->CreateClassEnumerator(CLSID_VideoInputDeviceCategory, &em, 0) != S_OK) { printf("  (no cameras)\n"); return NULL; }
    while (em->Next(1, &mk, NULL) == S_OK) {
        IPropertyBag* bag = NULL; VARIANT v; VariantInit(&v);
        if (SUCCEEDED(mk->BindToStorage(NULL, NULL, IID_IPropertyBag, (void**)&bag)) && SUCCEEDED(bag->Read(L"FriendlyName", &v, NULL))) {
            printf("  - %ls\n", v.bstrVal);
            if (!found && !lstrcmpW(v.bstrVal, L"SimpleCam")) {
                HRESULT hr = mk->BindToObject(NULL, NULL, IID_IBaseFilter, (void**)&found);
                if (FAILED(hr)) printf("    could not be opened (0x%08lx)\n", hr);
            }
        }
        VariantClear(&v);
        if (bag) bag->Release();
        mk->Release();
    }
    em->Release(); de->Release();
    return found;
}

static BYTE Clip(int v) { return v < 0 ? 0 : v > 255 ? 255 : (BYTE)v; }
static void ToBgr(const std::vector<BYTE>& in, DWORD fcc, int w, int h, std::vector<BYTE>& out) { // bottom-up BGR24
    out.resize((size_t)w * h * 3);
    for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) {
        BYTE* d = &out[((size_t)(h - 1 - y) * w + x) * 3];
        if (fcc == BI_RGB) { memcpy(d, &in[((size_t)(h - 1 - y) * w + x) * 3], 3); continue; }
        int Y, U, V;
        if (fcc == 0x32595559) { const BYTE* p = &in[((size_t)y * w + (x & ~1)) * 2]; Y = p[(x & 1) * 2]; U = p[1]; V = p[3]; }
        else { Y = in[(size_t)y * w + x]; const BYTE* p = &in[(size_t)w * h + (size_t)(y / 2) * w + (x & ~1)]; U = p[0]; V = p[1]; }
        int c = 298 * (Y - 16) + 128; U -= 128; V -= 128;
        d[0] = Clip((c + 516 * U) >> 8); d[1] = Clip((c - 100 * U - 208 * V) >> 8); d[2] = Clip((c + 409 * V) >> 8);
    }
}
static bool SaveBmp(const char* path, const std::vector<BYTE>& bgr, int w, int h) {
    FILE* f = fopen(path, "wb");
    if (!f) return false;
    BITMAPFILEHEADER fh = {0x4d42, (DWORD)(54 + bgr.size()), 0, 0, 54};
    BITMAPINFOHEADER bh = {40, w, h, 1, 24, BI_RGB, (DWORD)bgr.size(), 0, 0, 0, 0};
    fwrite(&fh, 14, 1, f); fwrite(&bh, 40, 1, f); fwrite(&bgr[0], 1, bgr.size(), f);
    fclose(f);
    return true;
}
static void Free(AM_MEDIA_TYPE* m) { if (m) { if (m->pbFormat) CoTaskMemFree(m->pbFormat); if (m->pUnk) m->pUnk->Release(); CoTaskMemFree(m); } }

static bool Sending() {
    HANDLE h = OpenFileMappingW(FILE_MAP_READ, FALSE, PWC_MAPPING_NAME);
    if (!h) return false;
    const PwcHeader* p = (const PwcHeader*)MapViewOfFile(h, FILE_MAP_READ, 0, 0, sizeof(PwcHeader));
    bool ok = p && p->magic == PWC_MAGIC && GetTickCount() - p->heartbeat < PWC_TIMEOUT_MS;
    if (p) UnmapViewOfFile(p);
    CloseHandle(h);
    return ok;
}

// Runs the camera in one format. index < 0 uses the camera's default.
static bool Test(IBaseFilter* cam, int index, int ms, const char* bmp) {
    IGraphBuilder* g = NULL; IBaseFilter *gf = NULL, *nf = NULL; IGrab* grab = NULL; IMediaControl* mc = NULL;
    IEnumPins* ep = NULL; IPin *out = NULL, *gi = NULL, *go = NULL, *ni = NULL; IAMStreamConfig* sc = NULL;
    AM_MEDIA_TYPE* mt = NULL; Catcher cb; bool ok = false; HRESULT hr; const char* step = "setup";
    BYTE caps[sizeof(VIDEO_STREAM_CONFIG_CAPS)];
    #define TRY(name, x) step = name; if (FAILED(hr = (x))) goto done
    TRY("create graph", CoCreateInstance(CLSID_FilterGraph, NULL, CLSCTX_INPROC_SERVER, IID_IGraphBuilder, (void**)&g));
    TRY("create grabber", CoCreateInstance(CLSID_Grabber, NULL, CLSCTX_INPROC_SERVER, IID_IBaseFilter, (void**)&gf));
    TRY("create output", CoCreateInstance(CLSID_NullOut, NULL, CLSCTX_INPROC_SERVER, IID_IBaseFilter, (void**)&nf));
    TRY("grabber", gf->QueryInterface(IID_Grabber, (void**)&grab));
    TRY("add camera", g->AddFilter(cam, L"cam"));
    TRY("add grabber", g->AddFilter(gf, L"grab"));
    TRY("add output", g->AddFilter(nf, L"null"));
    TRY("camera pin", cam->EnumPins(&ep)); ep->Next(1, &out, NULL); ep->Release();
    TRY("grabber pin", gf->EnumPins(&ep)); ep->Next(1, &gi, NULL); ep->Next(1, &go, NULL); ep->Release();
    TRY("output pin", nf->EnumPins(&ep)); ep->Next(1, &ni, NULL); ep->Release();
    TRY("stream config", out->QueryInterface(IID_IAMStreamConfig, (void**)&sc));
    if (index >= 0) { TRY("read format", sc->GetStreamCaps(index, &mt, caps)); TRY("set format", sc->SetFormat(mt)); }
    else { TRY("get format", sc->GetFormat(&mt)); }
    TRY("connect camera", g->ConnectDirect(out, gi, NULL));
    TRY("connect output", g->ConnectDirect(go, ni, NULL));
    grab->SetBufferSamples(FALSE);
    TRY("callback", grab->SetCallback(&cb, 1));
    TRY("control", g->QueryInterface(IID_IMediaControl, (void**)&mc));
    TRY("run", mc->Run());
    Sleep(ms);
    mc->Stop();
    {
        const BITMAPINFOHEADER& b = ((VIDEOINFOHEADER*)mt->pbFormat)->bmiHeader;
        const char* kind = b.biCompression == BI_RGB ? "RGB24" : b.biCompression == 0x32595559 ? "YUY2" : "NV12";
        LARGE_INTEGER fr; QueryPerformanceFrequency(&fr);
        double secs = cb.frames > 5 ? (double)(cb.latest.QuadPart - cb.first.QuadPart) / fr.QuadPart : 0;
        ok = cb.frames > 5 && cb.last.size() == b.biSizeImage;
        printf("  %-5s %4ldx%-4ld  %5.1f fps  %s\n", kind, b.biWidth, b.biHeight, secs > 0 ? (cb.frames - 5) / secs : 0.0, ok ? "OK" : "FAILED");
        if (ok && bmp) {
            std::vector<BYTE> bgr;
            ToBgr(cb.last, b.biCompression, b.biWidth, b.biHeight, bgr);
            if (SaveBmp(bmp, bgr, b.biWidth, b.biHeight)) printf("  Snapshot saved: %s\n", bmp);
        }
    }
done:
    if (FAILED(hr)) printf("  FAILED at \"%s\" (0x%08lx)\n", step, hr);
    if (grab) grab->SetCallback(NULL, 1);
    Free(mt);
    if (g) g->RemoveFilter(cam);
    IUnknown* all[] = {mc, sc, out, gi, go, ni, grab, gf, nf, g};
    for (IUnknown* u : all) if (u) u->Release();
    return ok;
}

int main(int argc, char** argv) {
    setvbuf(stdout, NULL, _IONBF, 0);
    bool wait = !(argc > 1 && !strcmp(argv[1], "--no-wait"));
    int index = argc > 2 ? atoi(argv[2]) : -1;  // snapshot format, for testing
    CoInitializeEx(NULL, COINIT_MULTITHREADED);
    printf("SimpleCam check (%d-bit)\n\nCameras found:\n", (int)sizeof(void*) * 8);
    IBaseFilter* cam = FindCamera();
    int bad = 0;
    if (!cam) {
        printf("\nRESULT: SimpleCam is not installed. Run driver\\install.bat first.\n");
        bad = 1;
    } else {
        printf("\nFormats:\n");
        for (int i = 0; i < 12; i++) if (!Test(cam, i, 700, NULL)) bad++;
        printf("\nSnapshot:\n");
        if (!Test(cam, index < 0 ? 0 : index, 1000, "snapshot.bmp")) bad++;
        bool s = Sending();
        cam->Release();
        printf("\nPicture source: %s\n", s ? "a program is sending pictures" : "nothing is sending, so \"No camera connected\" is shown");
        if (bad) printf("RESULT: %d check(s) FAILED\n", bad); else printf("RESULT: camera works\n");
    }
    CoUninitialize();
    if (wait) { printf("\nPress Enter to close..."); getchar(); }
    return bad ? 1 : 0;
}
