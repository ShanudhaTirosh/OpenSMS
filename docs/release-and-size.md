# Release and APK size notes

## What ships in the APK
- **Native + Python runtime** is the bulk of the download (not measurable from source; use
  `python tools/baseline_metrics.py apk path/to/opensms.apk`, which prints the compressed size per folder and per ABI).
- **App code and assets** bundled from `app/` are about 0.5 MB. The launcher, adaptive and presplash images under
  `app/data/images/` are build inputs only and are excluded from the bundled assets (`source.exclude_patterns`).
- **Python packages left out on purpose:** `docutils`, `Pygments` (only Kivy's `RstDocument` / `CodeInput` use them),
  `plyer` (nothing imports it) and `exceptiongroup` (needed only below Python 3.11; the build uses 3.14).
  `tests/test_stage7_build.py` fails if one comes back or if app code starts importing them.
- **Packages that look unused but are required:** `filetype` (Kivy image loader) and `pycairo` (imported by KivyMD through
  `materialshapes`).

## Smaller downloads
- `android.archs = armeabi-v7a, arm64-v8a` ships both CPU architectures, which roughly doubles the native part. For a
  phone-only audience an arm64-only build is smaller: copy `buildozer.spec`, set `android.archs = arm64-v8a`, and build it
  as a separate artifact. Keep the two-ABI build for the release that existing users update from, so older 32-bit phones are
  not stranded.
- An AAB (`android.release_artifact = aab`) is only useful for Google Play. Play restricts the SMS permissions this app needs
  to default SMS handlers, so GitHub APK distribution is the realistic channel; no AAB is built.

## Signing (in-app updates depend on it)
Android only installs an update over an app signed with the same key. `release.yml` therefore fails when the signing secrets
(`ANDROID_KEYSTORE_B64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`) are missing, unless a
manual run opts in to a debug-signed pre-release. The fallback debug keystore is kept in the GitHub Actions cache, and caches
that are not used for a while are evicted: a new fallback key would break updates for people on the old one. Use a real release
keystore in the secrets for anything users install.

## Predictive back
Off by default. Set `OPENSMS_PREDICTIVE_BACK=1` for a build to add `android:enableOnBackInvokedCallback` to the manifest, then
test Back from every screen, dialog and the drawer on an Android 13+ phone before shipping it.
