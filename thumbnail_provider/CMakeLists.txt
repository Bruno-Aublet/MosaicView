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

# Code commun aux deux DLL, compilé une seule fois
add_library(mv_thumbnails_core OBJECT
    src/dll_entry.cpp
    src/thumbnail_provider.cpp
    src/archive_cover.cpp
    src/cbz_reader.cpp
    src/epub_order.cpp
    src/mobi_reader.cpp
    src/tar_reader.cpp
    src/sevenzip.cpp
    src/zip_names.cpp
    src/page_order.cpp
    src/py_text.cpp
    src/image_decode.cpp
    src/pdf_render.cpp
    src/djvu_cover.cpp
    third_party/miniz/miniz.c
)

# Bibliothèque Rust des documents DjVu (djvu_cover/, autour de djvu-rs),
# compilée par build.ps1 avant CMake
set(MV_DJVU_COVER_LIB ${CMAKE_SOURCE_DIR}/build/djvu_cover/release/mv_djvu_cover.lib)
if(NOT EXISTS ${MV_DJVU_COVER_LIB})
    message(FATAL_ERROR "mv_djvu_cover.lib introuvable : compiler par build.ps1")
endif()

# MosaicViewThumbnails.dll : la DLL livrée et installée
add_library(MosaicViewThumbnails SHARED src/MosaicViewThumbnails.def)
# MosaicViewThumbnailsTest.dll : la même, plus les exports d'essai de
# thumbnail_provider/tests/ ; reste dans build/, jamais livrée
add_library(MosaicViewThumbnailsTest SHARED src/test_exports.cpp src/MosaicViewThumbnailsTest.def)

set_source_files_properties(third_party/miniz/miniz.c PROPERTIES COMPILE_OPTIONS "/W3")
set_source_files_properties(src/pdf_render.cpp PROPERTIES COMPILE_OPTIONS "/bigobj")

foreach(target mv_thumbnails_core MosaicViewThumbnails MosaicViewThumbnailsTest)
    target_include_directories(${target} PRIVATE third_party/miniz)
    target_compile_definitions(${target} PRIVATE
        UNICODE _UNICODE WIN32_LEAN_AND_MEAN NOMINMAX
        # miniz : lecture seule des ZIP (sans compression, donc sans écriture
        # d'archive), sans accès aux fichiers par lui-même
        MINIZ_NO_STDIO MINIZ_NO_TIME MINIZ_NO_DEFLATE_APIS MINIZ_NO_ZLIB_COMPATIBLE_NAMES
    )
    # Protections du compilateur : la DLL lit des fichiers téléchargés sans
    # que l'utilisateur les ouvre
    target_compile_options(${target} PRIVATE /W4 /sdl /guard:cf /utf-8)
endforeach()

foreach(target MosaicViewThumbnails MosaicViewThumbnailsTest)
    target_link_libraries(${target} PRIVATE mv_thumbnails_core)
    # Protections de l'éditeur de liens
    target_link_options(${target} PRIVATE /guard:cf /DYNAMICBASE /NXCOMPAT /CETCOMPAT)
    # windowsapp et shcore : moteur PDF de Windows (Windows.Data.Pdf, C++/WinRT
    # du kit de développement Windows) et passage du flux de l'Explorateur à
    # ce moteur
    target_link_libraries(${target} PRIVATE windowscodecs shlwapi ole32 oleaut32 uuid advapi32
                          windowsapp shcore)
    # Bibliothèque Rust, et les bibliothèques de Windows qu'elle demande
    # (cargo rustc -- --print native-static-libs)
    target_link_libraries(${target} PRIVATE ${MV_DJVU_COVER_LIB}
                          kernel32 ntdll userenv ws2_32 dbghelp synchronization)
endforeach()
