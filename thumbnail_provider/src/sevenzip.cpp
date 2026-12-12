#include "sevenzip.h"

#include <oleauto.h>

#include <algorithm>
#include <atomic>
#include <cstring>
#include <mutex>

#include "mv_limits.h"
#include "thumbnail_provider.h"

using Microsoft::WRL::ComPtr;

namespace mv::sevenzip {

namespace {

sz::CreateObjectFunc g_create_object = nullptr;
std::once_flag g_load_once;

// 7z.dll désignée dans la clé du fournisseur sous HKLM, chargée une fois
// pour toute la vie du processus
void load_7z() {
    wchar_t clsid[64];
    if (StringFromGUID2(kThumbnailProviderClsid, clsid, 64) == 0) {
        return;
    }
    std::wstring key = std::wstring(L"SOFTWARE\\Classes\\CLSID\\") + clsid;
    wchar_t path[2048];
    DWORD size = sizeof(path);
    if (RegGetValueW(HKEY_LOCAL_MACHINE, key.c_str(), L"SevenZipDll", RRF_RT_REG_SZ, nullptr,
                     path, &size) != ERROR_SUCCESS) {
        return;
    }
    // Chemin complet seulement : jamais une recherche dans les dossiers
    // habituels, où une autre 7z.dll serait prise
    std::wstring dll(path);
    bool absolute = dll.size() > 3 && ((dll[1] == L':' && dll[2] == L'\\') ||
                                       (dll[0] == L'\\' && dll[1] == L'\\'));
    if (!absolute) {
        return;
    }
    HMODULE module = LoadLibraryExW(dll.c_str(), nullptr,
                                    LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (module == nullptr) {
        return;
    }
    g_create_object = reinterpret_cast<sz::CreateObjectFunc>(GetProcAddress(module, "CreateObject"));
}

// Base commune des petits objets COM passés à 7-Zip
template <typename Interface>
class ComObject : public Interface {
public:
    virtual ~ComObject() = default;
    STDMETHOD_(ULONG, AddRef)() override { return ++references_; }
    STDMETHOD_(ULONG, Release)() override {
        ULONG remaining = --references_;
        if (remaining == 0) {
            delete this;
        }
        return remaining;
    }

protected:
    HRESULT answer(REFIID riid, void** object, std::initializer_list<GUID> accepted) {
        if (object == nullptr) {
            return E_POINTER;
        }
        if (riid == IID_IUnknown) {
            *object = static_cast<IUnknown*>(this);
            AddRef();
            return S_OK;
        }
        for (const GUID& id : accepted) {
            if (riid == id) {
                *object = static_cast<Interface*>(this);
                AddRef();
                return S_OK;
            }
        }
        *object = nullptr;
        return E_NOINTERFACE;
    }

private:
    std::atomic<ULONG> references_{1};
};

// Contenu du fichier tel que l'Explorateur le donne, lu par 7-Zip
class InStream final : public ComObject<sz::IInStream> {
public:
    explicit InStream(IStream* stream) : stream_(stream) {}

    STDMETHOD(QueryInterface)(REFIID riid, void** object) override {
        return answer(riid, object, {sz::IID_ISequentialInStream, sz::IID_IInStream});
    }
    STDMETHOD(Read)(void* data, sz::UInt32 size, sz::UInt32* processed) override {
        ULONG received = 0;
        HRESULT hr = size == 0 ? S_OK : stream_->Read(data, size, &received);
        if (processed != nullptr) {
            *processed = received;
        }
        return FAILED(hr) ? hr : S_OK;
    }
    STDMETHOD(Seek)(sz::Int64 offset, sz::UInt32 origin, sz::UInt64* new_position) override {
        LARGE_INTEGER move;
        move.QuadPart = offset;
        ULARGE_INTEGER position{};
        HRESULT hr = stream_->Seek(move, origin, &position);
        if (new_position != nullptr) {
            *new_position = position.QuadPart;
        }
        return hr;
    }

private:
    ComPtr<IStream> stream_;
};

// Ni mot de passe ni volumes suivants : une archive chiffrée ou découpée en
// plusieurs fichiers ne s'ouvre pas, comme dans MosaicView
class OpenCallback final : public ComObject<sz::IArchiveOpenCallback> {
public:
    STDMETHOD(QueryInterface)(REFIID riid, void** object) override {
        return answer(riid, object, {sz::IID_IArchiveOpenCallback});
    }
    STDMETHOD(SetTotal)(const sz::UInt64*, const sz::UInt64*) override { return S_OK; }
    STDMETHOD(SetCompleted)(const sz::UInt64*, const sz::UInt64*) override { return S_OK; }
};

class OutStream final : public ComObject<sz::ISequentialOutStream> {
public:
    explicit OutStream(const Sink& sink) : sink_(sink) {}

    STDMETHOD(QueryInterface)(REFIID riid, void** object) override {
        return answer(riid, object, {sz::IID_ISequentialOutStream});
    }
    STDMETHOD(Write)(const void* data, sz::UInt32 size, sz::UInt32* processed) override {
        if (processed != nullptr) {
            *processed = 0;
        }
        if (stopped_) {
            return E_ABORT;
        }
        if (size > 0 && !sink_(static_cast<const std::uint8_t*>(data), size)) {
            stopped_ = true;
            return E_ABORT;
        }
        if (processed != nullptr) {
            *processed = size;
        }
        return S_OK;
    }
    bool stopped() const { return stopped_; }

private:
    const Sink& sink_;
    bool stopped_ = false;
};

// Données déjà en mémoire, lues par un décodeur
class MemoryInStream final : public ComObject<sz::ISequentialInStream> {
public:
    MemoryInStream(const std::uint8_t* data, std::size_t size) : data_(data), size_(size) {}

    STDMETHOD(QueryInterface)(REFIID riid, void** object) override {
        return answer(riid, object, {sz::IID_ISequentialInStream});
    }
    STDMETHOD(Read)(void* data, sz::UInt32 size, sz::UInt32* processed) override {
        std::size_t count = std::min<std::size_t>(size, size_ - position_);
        if (count > 0) {
            std::memcpy(data, data_ + position_, count);
            position_ += count;
        }
        if (processed != nullptr) {
            *processed = static_cast<sz::UInt32>(count);
        }
        return S_OK;
    }

private:
    const std::uint8_t* data_;
    std::size_t size_;
    std::size_t position_ = 0;
};

class ExtractCallback final : public ComObject<sz::IArchiveExtractCallback> {
public:
    ExtractCallback(sz::UInt32 index, OutStream* out) : index_(index), out_(out) {}

    STDMETHOD(QueryInterface)(REFIID riid, void** object) override {
        return answer(riid, object, {sz::IID_IProgress, sz::IID_IArchiveExtractCallback});
    }
    STDMETHOD(SetTotal)(sz::UInt64) override { return S_OK; }
    // Avancement de l'extraction, membres sautés d'un bloc solide compris :
    // arrêtée au-delà de kMaxDecompressedArchive
    STDMETHOD(SetCompleted)(const sz::UInt64* complete) override {
        if (complete != nullptr && *complete > kMaxDecompressedArchive) {
            return E_ABORT;
        }
        return S_OK;
    }
    STDMETHOD(GetStream)(sz::UInt32 index, sz::ISequentialOutStream** out_stream,
                         sz::Int32 ask_mode) override {
        if (out_stream == nullptr) {
            return E_POINTER;
        }
        *out_stream = nullptr;
        if (ask_mode == sz::kAskExtract && index == index_) {
            out_->AddRef();
            *out_stream = out_.Get();
        }
        return S_OK;
    }
    STDMETHOD(PrepareOperation)(sz::Int32) override { return S_OK; }
    STDMETHOD(SetOperationResult)(sz::Int32 result) override {
        result_ = result;
        return S_OK;
    }
    bool succeeded() const { return result_ == sz::kResultOk; }

private:
    sz::UInt32 index_;
    ComPtr<OutStream> out_;
    sz::Int32 result_ = -1;
};

}  // namespace

bool Archive::open(unsigned char format, IStream* stream) {
    std::call_once(g_load_once, load_7z);
    if (g_create_object == nullptr) {
        return false;
    }
    GUID clsid = sz::format_id(format);
    if (FAILED(g_create_object(&clsid, &sz::IID_IInArchive,
                               reinterpret_cast<void**>(archive_.ReleaseAndGetAddressOf())))) {
        return false;
    }
    // Un seul fil de décompression : 7-Zip lit alors le fichier depuis ce
    // fil seulement, celui où l'Explorateur a donné le flux
    ComPtr<sz::ISetProperties> properties;
    if (SUCCEEDED(archive_->QueryInterface(sz::IID_ISetProperties,
                                           reinterpret_cast<void**>(properties.GetAddressOf())))) {
        const wchar_t* names[] = {L"mt"};
        PROPVARIANT value;
        PropVariantInit(&value);
        value.vt = VT_UI4;
        value.ulVal = 1;
        properties->SetProperties(names, &value, 1);
    }

    LARGE_INTEGER start{};
    if (FAILED(stream->Seek(start, STREAM_SEEK_SET, nullptr))) {
        return false;
    }
    ComPtr<InStream> in;
    in.Attach(new InStream(stream));
    ComPtr<OpenCallback> callback;
    callback.Attach(new OpenCallback());
    // Archive au tout début du fichier seulement, comme le format réel jugé
    // par MosaicView sur les premiers octets
    const sz::UInt64 max_check_start = 0;
    if (archive_->Open(in.Get(), &max_check_start, callback.Get()) != S_OK) {
        archive_.Reset();
        return false;
    }
    // Erreur signalée à l'ouverture d'un 7z : 7z.exe sort alors en erreur, et
    // MosaicView refuse l'archive. Un RAR est lu dans MosaicView par
    // rarfile, qui arrête la liste au premier en-tête abîmé ou manquant sans
    // erreur et garde les membres déjà lus : 7-Zip les donne aussi
    sz::UInt32 tolerated = sz::kErrorFlagDataAfterEnd;
    if (format == sz::kFormatRar || format == sz::kFormatRar5) {
        tolerated |= sz::kErrorFlagHeadersError | sz::kErrorFlagUnexpectedEnd;
    }
    PROPVARIANT flags;
    PropVariantInit(&flags);
    bool refused = SUCCEEDED(archive_->GetArchiveProperty(sz::kpidErrorFlags, &flags)) &&
                   flags.vt == VT_UI4 && (flags.ulVal & ~tolerated) != 0;
    PropVariantClear(&flags);
    if (refused) {
        archive_->Close();
        archive_.Reset();
        return false;
    }
    return true;
}

bool Archive::items(std::vector<Item>& items) {
    items.clear();
    sz::UInt32 count = 0;
    if (!archive_ || FAILED(archive_->GetNumberOfItems(&count)) || count > kMaxArchiveMembers) {
        return false;
    }
    items.resize(count);
    std::uint64_t names_size = 0;
    for (sz::UInt32 i = 0; i < count; ++i) {
        Item& item = items[i];
        PROPVARIANT value;
        PropVariantInit(&value);
        if (FAILED(archive_->GetProperty(i, sz::kpidPath, &value)) || value.vt != VT_BSTR ||
            value.bstrVal == nullptr) {
            PropVariantClear(&value);
            items.clear();
            return false;
        }
        UINT length = SysStringLen(value.bstrVal);
        names_size += static_cast<std::uint64_t>(length) * sizeof(wchar_t);
        if (names_size > kMaxNamesSize) {
            PropVariantClear(&value);
            items.clear();
            return false;
        }
        item.path.assign(value.bstrVal, length);
        PropVariantClear(&value);
        if (SUCCEEDED(archive_->GetProperty(i, sz::kpidIsDir, &value)) && value.vt == VT_BOOL) {
            item.is_dir = value.boolVal != VARIANT_FALSE;
        }
        PropVariantClear(&value);
        if (SUCCEEDED(archive_->GetProperty(i, sz::kpidAttrib, &value)) && value.vt == VT_UI4) {
            item.has_attrib = true;
            item.attrib = value.ulVal;
        }
        PropVariantClear(&value);
        if (SUCCEEDED(archive_->GetProperty(i, sz::kpidSize, &value))) {
            if (value.vt == VT_UI8) {
                item.has_size = true;
                item.size = value.uhVal.QuadPart;
            } else if (value.vt == VT_UI4) {
                item.has_size = true;
                item.size = value.ulVal;
            }
        }
        PropVariantClear(&value);
    }
    return true;
}

bool Archive::stream(std::uint32_t index, const Sink& sink) {
    if (!archive_) {
        return false;
    }
    ComPtr<OutStream> out;
    out.Attach(new OutStream(sink));
    ComPtr<ExtractCallback> callback;
    callback.Attach(new ExtractCallback(index, out.Get()));
    const sz::UInt32 indices[] = {index};
    HRESULT hr = archive_->Extract(indices, 1, 0, callback.Get());
    return hr == S_OK && !out->stopped() && callback->succeeded();
}

DecodeResult decode(std::uint64_t method, const std::uint8_t* props, std::size_t props_size,
                    const std::uint8_t* input, std::size_t input_size, std::uint64_t out_size,
                    std::vector<std::uint8_t>& out) {
    out.clear();
    std::call_once(g_load_once, load_7z);
    if (g_create_object == nullptr) {
        return DecodeResult::Unavailable;
    }
    GUID clsid = sz::decoder_id(method);
    ComPtr<sz::ICompressCoder> coder;
    if (FAILED(g_create_object(&clsid, &sz::IID_ICompressCoder,
                               reinterpret_cast<void**>(coder.GetAddressOf())))) {
        return DecodeResult::Unavailable;
    }
    if (props_size > 0) {
        ComPtr<sz::ICompressSetDecoderProperties2> settings;
        if (FAILED(coder->QueryInterface(sz::IID_ICompressSetDecoderProperties2,
                                         reinterpret_cast<void**>(settings.GetAddressOf())))) {
            return DecodeResult::Unavailable;
        }
        HRESULT hr = settings->SetDecoderProperties2(props, static_cast<sz::UInt32>(props_size));
        if (hr != S_OK) {
            return hr == E_OUTOFMEMORY ? DecodeResult::Unavailable : DecodeResult::DataError;
        }
    }
    if (out_size == 0) {
        return DecodeResult::Ok;
    }
    out.reserve(static_cast<std::size_t>(out_size));
    Sink collect = [&out, out_size](const std::uint8_t* bytes, std::size_t size) {
        std::size_t room = static_cast<std::size_t>(out_size) - out.size();
        std::size_t take = std::min(room, size);
        out.insert(out.end(), bytes, bytes + take);
        // Au-delà de la taille annoncée : lecture arrêtée, comme zipfile
        return take == size && out.size() < out_size;
    };
    ComPtr<MemoryInStream> in;
    in.Attach(new MemoryInStream(input, input_size));
    ComPtr<OutStream> sink;
    sink.Attach(new OutStream(collect));
    const sz::UInt64 in_total = input_size;
    const sz::UInt64 out_total = out_size;
    HRESULT hr = coder->Code(in.Get(), sink.Get(), &in_total, &out_total, nullptr);
    if (hr == S_OK || sink->stopped()) {
        return DecodeResult::Ok;
    }
    out.clear();
    return hr == S_FALSE ? DecodeResult::DataError : DecodeResult::Unavailable;
}

bool Archive::extract(std::uint32_t index, std::vector<std::uint8_t>& data) {
    data.clear();
    Sink collect = [&data](const std::uint8_t* bytes, std::size_t size) {
        // Taille reçue contrôlée pendant la lecture, comme pour un CB7 dans
        // MosaicView : la taille annoncée peut mentir
        if (data.size() + size > kMaxMemberSize) {
            return false;
        }
        data.insert(data.end(), bytes, bytes + size);
        return true;
    };
    if (!stream(index, collect)) {
        data.clear();
        return false;
    }
    return true;
}

}  // namespace mv::sevenzip
