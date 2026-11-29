# OpenSMS modernization report (v0.5.5 -> Kivy/KivyMD, option A)

Scope: modernize the existing Kivy/KivyMD app without changing the package name, data formats, API contracts or key flows.
Everything below was verified on a desktop (headless Kivy, simulated phone widths, font scales and system bars) and by
unit tests. **Nothing was built into an APK or run on a phone in this work.** Section 5 lists what must be checked on a device.

## 1. Result in numbers (measured here)

Same scenarios run against the original code and the final code with `tools/ui_layout_check.py`
(every screen, the drawer, the Logs screen and every dialog; light theme):

| Condition | Original | Final |
|---|---|---|
| Normal font, 360 + 320 dp wide: checks passing | 4 of 32 | **32 of 32** |
| ... undersized controls (< 48 dp) | 142 | **0** |
| ... labels unreadable on their button (< 3:1) | 12 | **0** |
| ... clipped / overflowing widgets | 16 | **0** |
| 200 % system font, 360 dp wide: checks passing | 1 of 16 | **16 of 16** |
| Simulated status bar + gesture bar (72 px / 96 px): screens clear of the bars | 0 of 7 (55 widgets under a bar) | **7 of 7** |
| UI thread blocked by one network refresh on a slow hostname lookup (1.5 s) | 7,504 ms | **0 ms** |
| Automated tests | 365 | **556** (+ 9 opt-in real-app tests) |

## 2. What changed, by stage
0. **Safety net.** python-for-android pinned to the CI commit in `buildozer.spec`, `kivy==2.3.1`, a frozen API contract
   (v0.5.5 snapshot, additive changes only), `tools/baseline_metrics.py` for APK size / cold start / frame pacing / memory.
1. **Stability.** Network discovery was scanned five times per refresh on the UI thread; now once, on a worker, with a scan
   cache. Home metrics and CSV export moved off the UI thread. The response-poll thread stopped rescanning every 1.5 s.
2. **Security / privacy.** CSV export uses the share sheet instead of the clipboard; webhook URLs to loopback / link-local /
   `0.0.0.0` are refused (LAN and Tailscale stay allowed) and redirects are not followed; the updater refuses an APK without
   a published SHA-256.
3. **Design system.** `app/ui/tokens.py` (4 dp grid, radii, motion durations, semantic colours) with light and dark values
   that meet WCAG AA, tested on the real KivyMD surfaces. All 49 hard-coded colours and 11 named colours are gone. Optional
   wallpaper colours (Android 12+), off by default.
4. **Screens.** 48 dp targets everywhere, wrapping badges / list rows / dialog actions, responsive grids, empty and error
   states with real actions, a fix for filter chips and scope toggles whose label vanished after a style change.
5. **Motion.** 0.25 s cross-fade between screens, one shared loading shimmer, reduced-effects mode (low-RAM device, system
   animations off, or a Settings switch) that makes screen changes instant and keeps skeletons still.
6. **Accessibility / platform.** Font scale to 200 %, system-bar insets measured at runtime (edge-to-edge on Android 15,
   cutouts), shared Back logic, status-bar icon contrast. Predictive back is built but **off**.
7. **Build.** Four unused packages left out of the APK, build-only images no longer bundled as assets, the icon PNG
   losslessly shrunk (identical pixels), release/size notes in `docs/release-and-size.md`.

## 3. Brief vs outcome
| Requirement | Status |
|---|---|
| Single M3 design system, light/dark | Done (tokens + contrast tests) |
| Dynamic colour with fallback | Done, opt-in; scheme and contrast verified on nine synthetic wallpapers, **not on a phone** |
| Redesign all screens | **Partly.** Layout, touch targets, states and robustness for every screen; a deeper visual redesign was done for Home, Messages and the API screen only |
| WCAG AA contrast, 48 dp targets | Done and tested |
| TalkBack / content descriptions | **Not achievable in Kivy** (no accessibility tree). Would need a native shell |
| Font scaling to 200 % | Done with a limit: control labels, field placeholders, the app bar and list text stop at 130 % (KivyMD cannot wrap them); body text scales fully |
| Reduced motion | Done (system signal + switch) |
| Edge-to-edge | Done (simulated); predictive back **built but off**, needs a device test |
| Shared-element / container transitions | **Not done**: Kivy cannot do true shared elements and an imitation would animate layout |
| 150-400 ms, cheap properties only | Done and enforced by a test |
| Cold start, frame rate, memory targets | **Not measured** (needs a device; tools are ready) |
| No main-thread network/disk I/O | The measured offender is fixed; the rest are small SQLite reads |
| R8, resource shrinking, Baseline Profiles, LeakCanary, Coil | Not applicable to a Python/Kivy app |
| AAB | Not built: Play restricts the SMS permissions the app needs; APK from GitHub is the channel |

## 4. Decisions waiting for you
- **Default listening mode for fresh installs** is still "all networks" (plain HTTP on any network). Switching to Tailscale-only
  would leave a new install unreachable on the LAN until Tailscale is set up.
- **Predictive back**: build once with `OPENSMS_PREDICTIVE_BACK=1` and test Back everywhere on Android 13+.
- **Icon / presplash**: a real size cut means resizing the 1254 px image (changes how the presplash looks).
- **arm64-only build** as a separate artifact (recipe in `docs/release-and-size.md`).
- **High-contrast palette and in-app text size**: not started; a restart-free text-size control is not possible with Kivy.
- Use a real release keystore in the CI secrets; the cached fallback key can be evicted.

## 5. First device pass (in this order)
1. Run `build-apk.yml`. Two unverified build edits to watch: `p4a.commit` in `buildozer.spec`, and `source.exclude_patterns`
   (check the launcher icon and presplash still appear).
2. `python tools/baseline_metrics.py all --apk <apk> --label <device> --out baseline/` on a low-end, a mid-range and a
   flagship phone; compare with the numbers you had before.
3. Android 15 and a camera-cutout phone: top bar and bottom navigation clear of the system bars, portrait and landscape.
4. Largest system font; animations off in developer options; a low-RAM phone: check reduced effects switch on.
5. CSV export share sheet; Settings -> "Match wallpaper colours" on Android 12+ with a light and a dark wallpaper.
6. Back from every screen, dialog and the drawer.

## 6. Tools added
- `tools/ui_layout_check.py`: runs the real app headless per screen / dialog / width, optional `--fontscale`, `--insets`,
  `--dark`, `--seed`; flags small controls, overflow, unreadable labels, clipped text, widgets under system bars.
- `tools/baseline_metrics.py`, `tools/dynamic_color_check.py`, `tools/motion_check.py`.
- Opt-in tests: `OPENSMS_UI_TESTS=1 pytest tests/` (needs `xvfb-run`, Kivy, KivyMD, Pillow).
- Desktop caveat: the KivyMD commit pinned in `requirements.txt` rejects the bottom navigation bar inside its navigation
  layout, so the tools install a small compatibility shim when running on a desktop. Check that a CI-built APK starts.
