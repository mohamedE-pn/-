# Sprix Browser for Android

This is a native Android WebView app. It opens Sprix as a top-level page inside an Android WebView, not inside an iframe hosted by Vercel. That avoids the specific iframe embedding restriction when the site permits WebView access.

## Build
Open this folder in Android Studio, or run:

```sh
gradle assembleDebug
```

The APK is created at `app/build/outputs/apk/debug/app-debug.apk`.

A GitHub Actions workflow also builds the debug APK when Android files change. Download it from the workflow run's Artifacts section.

Note: this does not bypass Sprix authentication, bot protection, network restrictions, or any policy that explicitly blocks Android WebView. If Sprix blocks WebView itself, the site owner must allow it or an authorized integration is needed.
