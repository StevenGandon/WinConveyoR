find_package(PkgConfig REQUIRED)
pkg_check_modules(CRITERION REQUIRED criterion)

add_executable(test_wconr
    test_wizard.c
    test_wcr_client.c
    test_packages.c
    test_vm_decode.c
    test_wizard_file.c
    test_library.c
)
target_link_libraries(test_wconr
    wconr
    OpenSSL::Crypto
    cjson
    ${CRITERION_LIBRARIES}
)
target_include_directories(test_wconr PRIVATE ${CRITERION_INCLUDE_DIRS})

target_compile_definitions(test_wconr PRIVATE
    TEST_FIXTURES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures"
    TEST_ASSETS_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../../../assets/wizard"
)

target_compile_options(test_wconr PRIVATE --coverage -O0 -g)
target_link_options(test_wconr PRIVATE --coverage)

add_test(NAME wconr_tests COMMAND test_wconr --verbose)
