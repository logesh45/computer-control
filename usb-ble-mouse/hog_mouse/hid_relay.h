/*
 * hid_relay.h
 *
 * Public interface for the HID relay BTstack subsystem.
 * Call btstack_main() from main() before btstack_run_loop_execute().
 */

#ifndef HID_RELAY_H
#define HID_RELAY_H

/*
 * btstack_main() - initialise BTstack and begin advertising as a BLE HID device.
 *
 * Must be called after cyw43_arch_init() and before btstack_run_loop_execute().
 * Returns 0 on success, non-zero on fatal configuration error.
 */
int btstack_main(void);

#endif /* HID_RELAY_H */
