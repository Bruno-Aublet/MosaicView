# Fournisseur de miniatures de l'Explorateur pour les BD (MosaicViewThumbnails.dll)
# Compilation : build.ps1 (64 bits, compilateur Microsoft)

cmake_minimum_required(VERSION 3.20)
project(MosaicViewThumbnails LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Bibliothèque C de Microsoft intégrée à la DLL : elle est chargée par
# dllhost.exe, depuis le dossier de Windows, où rien ne garantit la présence
# des « Visual C++ Redistributable »
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

add_library(MosaicViewThumbnails SHARED
    src/dll_entry.cpp
    src/thumbnail_provider.cpp
    src/archive_cover.cpp
    src/cbz_reader.cpp
    src/epub_order.cpp
    src/tar_reader.cpp
    src/sevenzip.cpp
    src/zip_names.cpp
    src/page_order.cpp
    src/py_text.cpp
    src/image_decode.cpp
    src/pdf_render.cpp
    src/MosaicViewThumbnails.def
    third_party/miniz/miniz.c
)

target_include_directories(MosaicViewThumbnails PRIVATE third_party/miniz)

target_compile_definitions(MosaicViewThumbnails PRIVATE
    UNICODE _UNICODE WIN32_LEAN_AND_MEAN NOMINMAX
    # miniz : lecture seule des ZIP (sans compression, donc sans écriture
    # d'archive), sans accès aux fichiers par lui-même
    MINIZ_NO_STDIO MINIZ_NO_TIME MINIZ_NO_DEFLATE_APIS MINIZ_NO_ZLIB_COMPATIBLE_NAMES
)

# Protections du compilateur et de l'éditeur de liens : la DLL lit des
# fichiers téléchargés sans que l'utilisateur les ouvre
target_compile_options(MosaicViewThumbnails PRIVATE /W4 /sdl /guard:cf /utf-8)
set_source_files_properties(third_party/miniz/miniz.c PROPERTIES COMPILE_OPTIONS "/W3")
target_link_options(MosaicViewThumbnails PRIVATE /guard:cf /DYNAMICBASE /NXCOMPAT /CETCOMPAT)

# windowsapp et shcore : moteur PDF de Windows (Windows.Data.Pdf, C++/WinRT
# du kit de développement Windows) et passage du flux de l'Explorateur à ce
# moteur
set_source_files_properties(src/pdf_render.cpp PROPERTIES COMPILE_OPTIONS "/bigobj")
target_link_libraries(MosaicViewThumbnails PRIVATE windowscodecs shlwapi ole32 oleaut32 uuid advapi32
                      windowsapp shcore)
