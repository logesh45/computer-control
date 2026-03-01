#include <stdio.h>
#include "pico/stdlib.h"
#include "pico/cyw43_arch.h"
#include "btstack.h"

extern int btstack_main(void);

int main() {
    stdio_init_all();

    // Initialize the CYW43 wireless chip
    if (cyw43_arch_init()) {
        printf("CYW43 init failed\n");
        return -1;
    }

    // Run the BTstack HID mouse demo
    btstack_main();
    btstack_run_loop_execute();

    return 0;
}
