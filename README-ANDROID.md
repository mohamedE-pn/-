# Sprix Browser for Android

Native Android WebView browser shell. Opens https://sprix-portal.com/ directly inside Android WebView with JavaScript, DOM storage and cookies enabled for normal sign-in flows.

## Build
Run the GitHub Actions workflow `Build Android APK` on branch `sprix-android-webview`. Download artifact `sprix-browser-debug-apk` and install `app-debug.apk`.

## Note
WebView removes the iframe embedding restriction, but does not bypass the site's own access controls, bot checks, regional restrictions, or WebView blocking. No credentials are collected by this app.
