cmake_minimum_required(VERSION 3.13)

# Set PICO_SDK_PATH before including pico_sdk_import
set(PICO_SDK_PATH ${CMAKE_CURRENT_LIST_DIR}/../pico-sdk)

# Set the board to Pico 2W (RP2350 + CYW43439)
set(PICO_BOARD pico2_w)

include(${PICO_SDK_PATH}/pico_sdk_init.cmake)

project(hog_mouse C CXX ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

pico_sdk_init()

add_executable(hog_mouse
    main.c
    hid_relay.c
)

# hid_descriptor.h and hid_relay.h live alongside CMakeLists.txt;
# add the project directory so they are found by #include without a path prefix.
target_include_directories(hog_mouse PRIVATE
    ${CMAKE_CURRENT_LIST_DIR}
)

# NOTE: pico_btstack_make_gatt_header() is intentionally omitted.
# The ATT database (profile_data[]) is embedded directly in hid_relay.c,
# so no .gatt file compilation step is required.

target_link_libraries(hog_mouse
    pico_stdlib
    pico_btstack_ble
    pico_btstack_cyw43
    pico_cyw43_arch_lwip_threadsafe_background
)

# Enable USB output for printf debugging
pico_enable_stdio_usb(hog_mouse 1)
pico_enable_stdio_uart(hog_mouse 0)

pico_add_extra_outputs(hog_mouse)
