#pragma once

// Interfaces de 7z.dll (7-Zip), déclarées d'après les en-têtes publics de
// 7-Zip (CPP/7zip/IStream.h, IProgress.h, ICoder.h, Archive/IArchive.h,
// PropID.h, DOC/Methods.txt) : même ordre des méthodes, mêmes identifiants.
// Seules celles dont la DLL se sert figurent ici.

#include <windows.h>
#include <propidl.h>

namespace sz {

using UInt32 = unsigned int;
using Int32 = int;
using UInt64 = unsigned long long;
using Int64 = long long;

// {23170F69-40C1-278A-0000-00gg00ss0000} : interface ss du groupe gg
constexpr GUID interface_id(unsigned char group, unsigned char sub) {
    return GUID{0x23170F69, 0x40C1, 0x278A, {0, 0, 0, group, 0, sub, 0, 0}};
}

// {23170F69-40C1-278A-1000-000110ff0000} : lecteur du format ff
constexpr GUID format_id(unsigned char format) {
    return GUID{0x23170F69, 0x40C1, 0x278A, {0x10, 0x00, 0x00, 0x01, 0x10, format, 0x00, 0x00}};
}

// {23170F69-40C1-2790-mmmmmmmmmmmmmmmm} : décodeur de la méthode m (8 octets,
// poids faible d'abord), créé par CreateObject avec IID_ICompressCoder
constexpr GUID decoder_id(UInt64 method) {
    return GUID{0x23170F69, 0x40C1, 0x2790,
                {static_cast<unsigned char>(method), static_cast<unsigned char>(method >> 8),
                 static_cast<unsigned char>(method >> 16), static_cast<unsigned char>(method >> 24),
                 static_cast<unsigned char>(method >> 32), static_cast<unsigned char>(method >> 40),
                 static_cast<unsigned char>(method >> 48), static_cast<unsigned char>(method >> 56)}};
}

inline constexpr UInt64 kMethodLzma = 0x030101;
inline constexpr UInt64 kMethodBZip2 = 0x040202;

inline constexpr unsigned char kFormatBZip2 = 0x02;
inline constexpr unsigned char kFormatRar = 0x03;   // RAR 1.5 à 4.x
inline constexpr unsigned char kFormat7z = 0x07;
inline constexpr unsigned char kFormatXz = 0x0C;
inline constexpr unsigned char kFormatRar5 = 0xCC;
inline constexpr unsigned char kFormatGZip = 0xEF;

inline constexpr GUID IID_ISequentialInStream = interface_id(3, 0x01);
inline constexpr GUID IID_ISequentialOutStream = interface_id(3, 0x02);
inline constexpr GUID IID_IInStream = interface_id(3, 0x03);
inline constexpr GUID IID_IProgress = interface_id(0, 0x05);
inline constexpr GUID IID_ISetProperties = interface_id(6, 0x03);
inline constexpr GUID IID_IArchiveOpenCallback = interface_id(6, 0x10);
inline constexpr GUID IID_IArchiveExtractCallback = interface_id(6, 0x20);
inline constexpr GUID IID_IInArchive = interface_id(6, 0x60);
inline constexpr GUID IID_ICompressCoder = interface_id(4, 0x05);
inline constexpr GUID IID_ICompressSetDecoderProperties2 = interface_id(4, 0x22);

// Propriétés (PropID.h)
inline constexpr PROPID kpidPath = 3;
inline constexpr PROPID kpidIsDir = 6;
inline constexpr PROPID kpidSize = 7;
inline constexpr PROPID kpidAttrib = 9;
inline constexpr PROPID kpidErrorFlags = 71;

// Erreurs de l'ouverture (kpidErrorFlags) ; « données après la fin » n'est
// qu'un avertissement, pour 7-Zip comme pour MosaicView
inline constexpr UInt32 kErrorFlagHeadersError = 1 << 1;
inline constexpr UInt32 kErrorFlagUnexpectedEnd = 1 << 5;
inline constexpr UInt32 kErrorFlagDataAfterEnd = 1 << 6;

// NExtract::NAskMode et NExtract::NOperationResult
inline constexpr Int32 kAskExtract = 0;
inline constexpr Int32 kResultOk = 0;

struct ISequentialInStream : public IUnknown {
    STDMETHOD(Read)(void* data, UInt32 size, UInt32* processed) = 0;
};

struct IInStream : public ISequentialInStream {
    STDMETHOD(Seek)(Int64 offset, UInt32 origin, UInt64* new_position) = 0;
};

struct ISequentialOutStream : public IUnknown {
    STDMETHOD(Write)(const void* data, UInt32 size, UInt32* processed) = 0;
};

struct IProgress : public IUnknown {
    STDMETHOD(SetTotal)(UInt64 total) = 0;
    STDMETHOD(SetCompleted)(const UInt64* complete) = 0;
};

struct IArchiveOpenCallback : public IUnknown {
    STDMETHOD(SetTotal)(const UInt64* files, const UInt64* bytes) = 0;
    STDMETHOD(SetCompleted)(const UInt64* files, const UInt64* bytes) = 0;
};

struct IArchiveExtractCallback : public IProgress {
    STDMETHOD(GetStream)(UInt32 index, ISequentialOutStream** out_stream, Int32 ask_mode) = 0;
    STDMETHOD(PrepareOperation)(Int32 ask_mode) = 0;
    STDMETHOD(SetOperationResult)(Int32 result) = 0;
};

struct ISetProperties : public IUnknown {
    STDMETHOD(SetProperties)(const wchar_t* const* names, const PROPVARIANT* values, UInt32 count) = 0;
};

struct IInArchive : public IUnknown {
    STDMETHOD(Open)(IInStream* stream, const UInt64* max_check_start_position,
                    IArchiveOpenCallback* open_callback) = 0;
    STDMETHOD(Close)() = 0;
    STDMETHOD(GetNumberOfItems)(UInt32* count) = 0;
    STDMETHOD(GetProperty)(UInt32 index, PROPID prop_id, PROPVARIANT* value) = 0;
    STDMETHOD(Extract)(const UInt32* indices, UInt32 count, Int32 test_mode,
                       IArchiveExtractCallback* extract_callback) = 0;
    STDMETHOD(GetArchiveProperty)(PROPID prop_id, PROPVARIANT* value) = 0;
    STDMETHOD(GetNumberOfProperties)(UInt32* count) = 0;
    STDMETHOD(GetPropertyInfo)(UInt32 index, BSTR* name, PROPID* prop_id, VARTYPE* var_type) = 0;
    STDMETHOD(GetNumberOfArchiveProperties)(UInt32* count) = 0;
    STDMETHOD(GetArchivePropertyInfo)(UInt32 index, BSTR* name, PROPID* prop_id, VARTYPE* var_type) = 0;
};

// Dernier paramètre de Code : ICompressProgressInfo, jamais fourni ici
struct ICompressCoder : public IUnknown {
    STDMETHOD(Code)(ISequentialInStream* in_stream, ISequentialOutStream* out_stream, const UInt64* in_size,
                    const UInt64* out_size, IUnknown* progress) = 0;
};

struct ICompressSetDecoderProperties2 : public IUnknown {
    STDMETHOD(SetDecoderProperties2)(const unsigned char* data, UInt32 size) = 0;
};

// Fonction exportée par 7z.dll
using CreateObjectFunc = HRESULT(WINAPI*)(const GUID* clsid, const GUID* iid, void** object);

}  // namespace sz
