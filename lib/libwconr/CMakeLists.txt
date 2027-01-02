cmake_minimum_required(VERSION 3.15)

project(libwconr
    LANGUAGES C
)

set(CMAKE_C_STANDARD 23)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_POLICY_VERSION_MINIMUM 3.5 CACHE STRING "" FORCE)

# ========= Options =========
option(SANITIZE     "Build with AddressSanitizer + UBSan" OFF)
option(BUILD_TESTS  "Build test executable" OFF)

if(BUILD_TESTS)
    enable_testing()
endif()

if(NOT DEFINED DIST_DIR)
    get_filename_component(CWD_NAME ${CMAKE_SOURCE_DIR} NAME)
    set(DIST_DIR "${CMAKE_SOURCE_DIR}/dist/${CWD_NAME}")
else()
    get_filename_component(DIST_DIR "${DIST_DIR}" ABSOLUTE BASE_DIR "${CMAKE_BINARY_DIR}")
endif()

if(NOT DEFINED TARGET_ARCH)
    if(CMAKE_SIZEOF_VOID_P EQUAL 4)
        set(TARGET_ARCH "i386")
    elseif(CMAKE_SIZEOF_VOID_P EQUAL 8)
        set(TARGET_ARCH "amd64")
    endif()
endif()

# ========= curl =========

include(FetchContent)

set(BUILD_SHARED_LIBS ON CACHE BOOL "Build shared libraries" FORCE)
set(BUILD_CURL_EXE OFF CACHE BOOL "Disable curl executable" FORCE)
set(CURL_STATICLIB OFF CACHE BOOL "Build curl as shared" FORCE)

# only plain HTTP(S) downloads are needed: never pick optional deps found on
# the build machine (e.g. Homebrew nghttp2 on macOS runners -> missing header,
# and extra dylibs the installers would have to ship)
set(USE_NGHTTP2 OFF CACHE BOOL "No HTTP/2" FORCE)
set(USE_LIBIDN2 OFF CACHE BOOL "No IDN" FORCE)
set(CURL_USE_LIBPSL OFF CACHE BOOL "No public suffix list" FORCE)
set(CURL_USE_LIBSSH2 OFF CACHE BOOL "No SSH" FORCE)
set(CURL_BROTLI OFF CACHE BOOL "No brotli" FORCE)
set(CURL_ZSTD OFF CACHE BOOL "No zstd" FORCE)
set(CURL_ZLIB OFF CACHE STRING "No zlib" FORCE)

# the same library everywhere: Schannel and Secure Transport do not read the PEM
# certificates of a protected source. The authorities of the system are chosen in
# pkg_downloader.c
set(CURL_USE_SCHANNEL OFF CACHE BOOL "" FORCE)
set(CURL_USE_SECTRANSP OFF CACHE BOOL "" FORCE)
set(CURL_USE_OPENSSL ON CACHE BOOL "Use OpenSSL" FORCE)

FetchContent_Declare(
  curl
  URL https://curl.se/download/curl-8.24.0.tar.gz
  URL_HASH SHA256=879678355aba249bff88332d297dae28c606dbd435720faa52d166c2abf15ef4
)
FetchContent_MakeAvailable(curl)

set(ENABLE_CJSON_TEST OFF CACHE BOOL "" FORCE)
set(BUILD_SHARED_AND_STATIC_LIBS OFF CACHE BOOL "" FORCE)
set(ENABLE_CUSTOM_COMPILER_FLAGS OFF CACHE BOOL "" FORCE)

FetchContent_Declare(
  cjson
  GIT_REPOSITORY https://github.com/DaveGamble/cJSON.git
  GIT_TAG v1.7.18
)
FetchContent_MakeAvailable(cjson)

set(LIBXML2_WITH_PYTHON OFF CACHE BOOL "" FORCE)
set(LIBXML2_WITH_TESTS OFF CACHE BOOL "" FORCE)
set(LIBXML2_WITH_PROGRAMS OFF CACHE BOOL "" FORCE)
set(LIBXML2_WITH_LZMA OFF CACHE BOOL "" FORCE)
set(LIBXML2_WITH_ZLIB OFF CACHE BOOL "" FORCE)
set(LIBXML2_WITH_ICONV OFF CACHE BOOL "" FORCE)

FetchContent_Declare(
    libxml2
    GIT_REPOSITORY https://gitlab.gnome.org/GNOME/libxml2.git
    GIT_TAG v2.14.5
)

FetchContent_MakeAvailable(libxml2)

find_package(OpenSSL REQUIRED)

#

if(SANITIZE)
    message(STATUS "[WinConveryoR] Sanitizers ON: ASan + UBSan")
    add_compile_options(
        -fsanitize=address,undefined
        -fno-omit-frame-pointer
        -fno-common
        -fstack-protector-all
        -g
    )
    add_link_options(-fsanitize=address,undefined)
endif()

# ===== Tests =====
if(BUILD_TESTS)
    add_subdirectory(
        ${CMAKE_CURRENT_SOURCE_DIR}/../../tests/units/libwconr
        ${CMAKE_CURRENT_BINARY_DIR}/tests/units/libwconr
    )
endif()

# ===== dist deploy =====
add_custom_target(dist ALL)

add_dependencies(dist wconr)

set(LIBWCONR_SOURCES
    src/wcr_event.c
    src/download_package.c
    src/pkg_downloader.c
    src/file_utils.c
    src/pkg_parsing.c
    src/sync_package_list.c
    src/install_package.c
    src/uninstall_package.c
    src/replace_package.c
    src/clean_cache.c
    src/operation.c
    src/pkg_registry.c
    src/wcr_state.c
    src/wcr_client.c
    src/wcr_crypt.c
    src/pkg_specifier.c
    src/pkg_variant.c
    src/str_utils.c
    src/process.c
    src/net_compat.c
    src/integration.c
    src/integration_posix.c
    src/integration_win.c

    src/pars_wizard.c
    src/wizard_endian.c
    src/wizard_section.c
    src/vm.c
    src/vm_parse.c
    src/vm_decode.c
    src/vm_handlers.c
    src/vm_expand.c
    src/vm_visit.c
    src/wizard_options.c
    src/wizard_install_info.c
    src/wizard_runner.c
)


add_library(wconr SHARED ${LIBWCONR_SOURCES})

target_compile_definitions(wconr
    PRIVATE
        WCR_DEFAULT_ASSETS_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../../assets/wizard"
)

# the coverage of the tests is the coverage of the library, not of the test files
if(BUILD_TESTS)
    target_compile_options(wconr PRIVATE --coverage)
    target_link_options(wconr PRIVATE --coverage)
endif()

target_compile_options(wconr
    PRIVATE
        -Wall -Wextra -Werror
        $<IF:$<BOOL:${SANITIZE}>,-O1,-O2>
)

target_link_libraries(wconr
    PRIVATE CURL::libcurl
    LibXml2::LibXml2
    OpenSSL::Crypto
    cjson
)

if(WIN32)
    target_link_libraries(wconr PRIVATE ws2_32 ole32 uuid shell32 advapi32 user32)
else()
    target_link_libraries(wconr PRIVATE pthread)
endif()

target_include_directories(wconr
    PUBLIC
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    PUBLIC
        ${cjson_SOURCE_DIR}
)

set_target_properties(wconr PROPERTIES
    PREFIX ""
    OUTPUT_NAME "libwconr"
    WINDOWS_EXPORT_ALL_SYMBOLS ON
)

# libs
foreach(lib libcurl cjson wconr)
    add_custom_command(TARGET dist POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E make_directory "${DIST_DIR}/lib"
            COMMAND ${CMAKE_COMMAND} -E copy_if_different
                "$<TARGET_FILE:${lib}>"
                "${DIST_DIR}/lib/"
        )
endforeach()

#libxml2
foreach(lib LibXml2)
    if(TARGET ${lib})
        get_target_property(lib_type ${lib} TYPE)
        if(lib_type STREQUAL "SHARED_LIBRARY")
            add_custom_command(TARGET dist POST_BUILD
                COMMAND ${CMAKE_COMMAND} -E make_directory "${DIST_DIR}/lib"
                COMMAND ${CMAKE_COMMAND} -E copy_if_different
                    $<TARGET_FILE:${lib}>
                    "${DIST_DIR}/lib/"
            )
        endif()
    endif()
endforeach()

# OpenSSL runtime (Windows): libwconr.dll imports libcrypto-<N>-x64.dll and libcurl.dll
# libssl-<N>-x64.dll, which are not system DLLs. The first one was never shipped and only worked when another program put
# a matching one in PATH (broke when MSYS2 moved from OpenSSL 3 to 4).
if(WIN32)
    get_filename_component(OPENSSL_LIB_DIR "${OPENSSL_CRYPTO_LIBRARY}" DIRECTORY)
    file(GLOB OPENSSL_DLLS
        "${OPENSSL_LIB_DIR}/../bin/libcrypto-*.dll"
        "${OPENSSL_LIB_DIR}/../bin/libssl-*.dll"
        "${OPENSSL_ROOT_DIR}/bin/libcrypto-*.dll"
        "${OPENSSL_ROOT_DIR}/bin/libssl-*.dll"
    )
    list(REMOVE_DUPLICATES OPENSSL_DLLS)
    if(NOT OPENSSL_DLLS)
        message(FATAL_ERROR "OpenSSL runtime (libcrypto-*.dll) not found near ${OPENSSL_CRYPTO_LIBRARY}")
    endif()
    message(STATUS "[WinConveyoR] shipping OpenSSL runtime: ${OPENSSL_DLLS}")
    foreach(dll ${OPENSSL_DLLS})
        add_custom_command(TARGET dist POST_BUILD
            COMMAND ${CMAKE_COMMAND} -E make_directory "${DIST_DIR}/lib"
            COMMAND ${CMAKE_COMMAND} -E copy_if_different "${dll}" "${DIST_DIR}/lib/"
        )
    endforeach()
endif()

# includes
foreach(lib libwconr)
    add_custom_command(TARGET dist POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E make_directory "${DIST_DIR}/include"
            COMMAND ${CMAKE_COMMAND} -E copy
                "${CMAKE_SOURCE_DIR}/include/libwconr.h"
                "${DIST_DIR}/include/"
    )
endforeach()

if(UNIX AND NOT APPLE)
    find_program(PATCHELF_EXECUTABLE patchelf)
    if(PATCHELF_EXECUTABLE)
        add_custom_command(TARGET dist POST_BUILD
            COMMAND ${CMAKE_COMMAND}
                -DLIB_DIR=${DIST_DIR}/lib
                -DBIN_DIR=${DIST_DIR}/bin
                -P ${CMAKE_SOURCE_DIR}/../../toolchain/strip_soversion.cmake
        )
    else()
        message(WARNING "patchelf not found versioned .so files will be kept")
    endif()
elseif(APPLE)
    find_program(INSTALL_NAME_TOOL_EXECUTABLE install_name_tool)

    if(INSTALL_NAME_TOOL_EXECUTABLE)
        add_custom_command(TARGET dist POST_BUILD
            COMMAND ${CMAKE_COMMAND}
                -DLIB_DIR=${DIST_DIR}/lib
                -DBIN_DIR=${DIST_DIR}/bin
                -P ${CMAKE_SOURCE_DIR}/../../toolchain/strip_dylibversion.cmake
        )
    else()
        message(WARNING
            "install_name_tool not found versioned .dylib files will be kept"
        )
    endif()
endif()
