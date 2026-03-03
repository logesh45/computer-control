/*
 * hid_descriptor.h
 *
 * Combined USB HID report descriptor for a BLE HID relay device.
 * Defines two top-level collections sharing a single GATT HID service:
 *
 *   Report ID 1 – Mouse (relative, 3 buttons + X/Y/Wheel)
 *   Report ID 2 – Keyboard (8-bit modifier, reserved, 6-key rollover)
 *
 * The array is consumed by hids_device_init() and served to the BLE host
 * as the Report Map characteristic value (UUID 0x2A4B).
 *
 * Byte-by-byte comments reference the USB HID Usage Tables v1.12 and the
 * HID Specification 1.11.
 */

#ifndef HID_DESCRIPTOR_H
#define HID_DESCRIPTOR_H

#include <stdint.h>

/*
 * Combined HID report descriptor
 *
 * Mouse collection  (Report ID 1)
 * --------------------------------
 *  Byte 0  : buttons  [bit0=Left, bit1=Right, bit2=Middle, bits3-7=padding]
 *  Byte 1  : X        signed int8 (-127..127) relative
 *  Byte 2  : Y        signed int8 (-127..127) relative
 *  Byte 3  : Wheel    signed int8 (-127..127) relative
 *  ⟹ 4 bytes of report data (excluding the Report ID prefix sent over BLE)
 *
 * Keyboard collection  (Report ID 2)
 * ------------------------------------
 *  Byte 0  : modifier  8×1-bit
 *              bit0 = Left Ctrl   bit4 = Right Ctrl
 *              bit1 = Left Shift  bit5 = Right Shift
 *              bit2 = Left Alt    bit6 = Right Alt
 *              bit3 = Left GUI    bit7 = Right GUI
 *  Byte 1  : reserved (constant 0x00)
 *  Bytes 2-7: keycodes[6]  HID usage 0x00–0x73 (6-key rollover)
 *  ⟹ 8 bytes of report data (excluding the Report ID prefix)
 */
static const uint8_t hid_descriptor[] = {

    /* ------------------------------------------------------------------ */
    /* Mouse – Report ID 1                                                 */
    /* ------------------------------------------------------------------ */
    0x05, 0x01,         /* USAGE_PAGE (Generic Desktop)                    */
    0x09, 0x02,         /* USAGE (Mouse)                                   */
    0xa1, 0x01,         /* COLLECTION (Application)                        */

    0x85, 0x01,         /*   REPORT_ID (1)                                 */

    0x09, 0x01,         /*   USAGE (Pointer)                               */
    0xa1, 0x00,         /*   COLLECTION (Physical)                         */

    /* 3 buttons – 3 bits */
    0x05, 0x09,         /*     USAGE_PAGE (Button)                         */
    0x19, 0x01,         /*     USAGE_MINIMUM (Button 1 – Left)             */
    0x29, 0x03,         /*     USAGE_MAXIMUM (Button 3 – Middle)           */
    0x15, 0x00,         /*     LOGICAL_MINIMUM (0)                         */
    0x25, 0x01,         /*     LOGICAL_MAXIMUM (1)                         */
    0x95, 0x03,         /*     REPORT_COUNT (3)                            */
    0x75, 0x01,         /*     REPORT_SIZE (1)                             */
    0x81, 0x02,         /*     INPUT (Data, Variable, Absolute)            */

    /* 5-bit padding to align to byte boundary */
    0x95, 0x01,         /*     REPORT_COUNT (1)                            */
    0x75, 0x05,         /*     REPORT_SIZE (5)                             */
    0x81, 0x03,         /*     INPUT (Constant, Variable, Absolute)        */

    /* X, Y, Wheel – 3 × signed int8 */
    0x05, 0x01,         /*     USAGE_PAGE (Generic Desktop)                */
    0x09, 0x30,         /*     USAGE (X)                                   */
    0x09, 0x31,         /*     USAGE (Y)                                   */
    0x09, 0x38,         /*     USAGE (Wheel)                               */
    0x15, 0x81,         /*     LOGICAL_MINIMUM (-127)                      */
    0x25, 0x7f,         /*     LOGICAL_MAXIMUM (127)                       */
    0x75, 0x08,         /*     REPORT_SIZE (8)                             */
    0x95, 0x03,         /*     REPORT_COUNT (3)                            */
    0x81, 0x06,         /*     INPUT (Data, Variable, Relative)            */

    0xc0,               /*   END_COLLECTION (Physical)                     */
    0xc0,               /* END_COLLECTION (Application)                    */

    /* ------------------------------------------------------------------ */
    /* Keyboard – Report ID 2                                              */
    /* ------------------------------------------------------------------ */
    0x05, 0x01,         /* USAGE_PAGE (Generic Desktop)                    */
    0x09, 0x06,         /* USAGE (Keyboard)                                */
    0xa1, 0x01,         /* COLLECTION (Application)                        */

    0x85, 0x02,         /*   REPORT_ID (2)                                 */

    /* Modifier byte: 8 × 1-bit modifier keys */
    0x05, 0x07,         /*   USAGE_PAGE (Keyboard/Keypad)                  */
    0x19, 0xe0,         /*   USAGE_MINIMUM (Keyboard Left Control = 0xE0)  */
    0x29, 0xe7,         /*   USAGE_MAXIMUM (Keyboard Right GUI    = 0xE7)  */
    0x15, 0x00,         /*   LOGICAL_MINIMUM (0)                           */
    0x25, 0x01,         /*   LOGICAL_MAXIMUM (1)                           */
    0x75, 0x01,         /*   REPORT_SIZE (1)                               */
    0x95, 0x08,         /*   REPORT_COUNT (8)                              */
    0x81, 0x02,         /*   INPUT (Data, Variable, Absolute)              */

    /* Reserved byte – 8 bits constant */
    0x95, 0x01,         /*   REPORT_COUNT (1)                              */
    0x75, 0x08,         /*   REPORT_SIZE (8)                               */
    0x81, 0x03,         /*   INPUT (Constant, Variable, Absolute)          */

    /* 6-key rollover keycode array */
    0x95, 0x06,         /*   REPORT_COUNT (6)                              */
    0x75, 0x08,         /*   REPORT_SIZE (8)                               */
    0x15, 0x00,         /*   LOGICAL_MINIMUM (0)                           */
    0x25, 0x73,         /*   LOGICAL_MAXIMUM (115)  – usage 0x00..0x73     */
    0x05, 0x07,         /*   USAGE_PAGE (Keyboard/Keypad)                  */
    0x19, 0x00,         /*   USAGE_MINIMUM (0)                             */
    0x29, 0x73,         /*   USAGE_MAXIMUM (115)                           */
    0x81, 0x00,         /*   INPUT (Data, Array, Absolute)                 */

    0xc0,               /* END_COLLECTION (Application)                    */
};

/* Convenience constant for use with hids_device_init() */
#define HID_DESCRIPTOR_SIZE ((uint16_t)sizeof(hid_descriptor))

#endif /* HID_DESCRIPTOR_H */
