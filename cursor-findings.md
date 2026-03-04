# Cursor Control & Verification — Findings

## Test Setup

- **Target machine**: macOS with Google Calendar open in Chrome
- **Control**: Pico 2W BLE HID relay (relative mouse via USB serial)
- **Capture**: HDMI capture card at camera index 0 (1920×1080)
- **Verifier**: Gemini 2.5 Flash via Vertex AI structured output

## Key Findings

### 1. Pointer Acceleration Must Be Disabled

macOS pointer acceleration applies a non-linear multiplier to HID deltas — fast movements overshoot, slow movements undershoot. With acceleration **on**, sending `move(348, 171)` landed the cursor at `(540, 235)`.

**Fix**: Disable pointer acceleration on the target machine:
```bash
defaults write .GlobalPreferences com.apple.mouse.scaling -1
```

### 2. Tracking Speed Scales HID Deltas

Even with acceleration off, macOS tracking speed applies a linear scale. With speed set to **low**, we observed:
- X scale: ~0.76× (sent 400 → arrived 300)
- Y scale: ~0.52× (sent 200 → arrived 103)

With speed set to **middle**:
- X scale: ~1.0× (nearly 1:1 ✅)
- Y scale: ~0.72× (sent 200 → arrived 145)

**Fix**: Set tracking speed to middle (or higher) on the target machine. Remaining Y offset can be compensated with a config scaling factor.

### 3. PicoRelay Internal Cursor Sync

`PicoRelay._cursor` initializes to `(960, 540)` (center of 1920×1080). If the real cursor isn't at center, all subsequent relative deltas are wrong:
- If real cursor is at `(638, 393)` but tracker says `(960, 540)`, a `move(348, 171)` computes `dx = -612, dy = -369` instead of the correct `dx = -290, dy = -222`.

**Fix**: Corner-snap calibration — send `dx = -1920, dy = -1080` to guarantee the cursor hits `(0, 0)`, then sync `_cursor = (0, 0)`.

### 4. Gemini Flash Verifier Works Reliably

| Test Case | Expected | Actual | Result |
|-----------|----------|--------|--------|
| Cursor ON Create button | `on_target: True` | `on_target: True` | ✅ |
| Cursor AWAY from Create | `on_target: False` | `on_target: False` | ✅ |

Gemini also:
- Correctly identified cursor type change (arrow → pointing hand on hover)
- Returned accurate target coordinates for the Create button (~230, 200 in camera pixels)
- Provided clear natural language descriptions

### 5. Camera vs Screen Coordinate Mismatch

Gemini reports coordinates in the captured image resolution, which may differ from the screen resolution. The HDMI capture card outputs 1920×1080, but the actual pixel positions Gemini returns (e.g., Create button at 230, 200) are in the camera frame, not the screen's coordinate space.

---

## Architecture: Verify-and-Click Flow

```
1. Corner-snap calibrate (once at session start)
2. Move cursor to target (with scaling compensation)
3. Wait 300ms for cursor to settle
4. Capture HDMI frame
5. Ask Gemini: "Is the cursor on [target]?"
   ├── YES → Click
   └── NO  → Gemini returns (cursor_x, cursor_y) and (target_x, target_y)
             → Compute correction delta
             → Move cursor by delta
             → Go to step 3 (max 2 retries)
```

---

## Next Steps

### Immediate (Code Changes)

1. **Add `calibrate()` to PicoRelay**
   - Corner-snap to `(0, 0)` by sending `-1920, -1080`
   - Call automatically on `connect()` or as explicit method
   - Sets `_cursor = (0, 0)`

2. **Add pointer scaling config**
   - New fields in `default.yaml`: `pointer_scale_x`, `pointer_scale_y`
   - Applied in `PicoRelay.mouse_move()` before computing deltas
   - Default to `1.0, 1.0` (user adjusts per target machine)

3. **Fix verify-and-click coordinate translation**
   - Gemini returns camera-pixel coordinates
   - Need to map camera pixels → screen pixels for correction deltas
   - If camera and screen are both 1920×1080, it's 1:1

4. **Wire calibration into agent startup**
   - Call `pico.calibrate()` in `main.py` after connecting

### Target Machine Setup (One-Time)

5. **Disable pointer acceleration**: `defaults write .GlobalPreferences com.apple.mouse.scaling -1`
6. **Set tracking speed to provide 1:1 mapping** — adjust until `move.py` coordinates match actual cursor position without scaling

### Testing

7. **End-to-end test**: Agent receives "click Create button" → plans action → moves mouse → verifier confirms → clicks
8. **Drift test**: Multiple sequential moves without recalibration to measure accumulated error
