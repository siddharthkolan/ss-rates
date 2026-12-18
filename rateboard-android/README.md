# Shree SS Jew. (rate board) - Gradle project

Wahi app jo pehle bina-SDK pipeline se banti thi, ab asli Android SDK + Gradle se.
UI = app/src/main/assets/index.html (source/make_app_html.py se banta hai), Java = app/src/main/java.

Build (Claude session me): ANDROID_HOME=<sdk> SS_KEYSTORE=<purani key .jks/.p12> SS_STOREPASS=<pass> SS_KEYALIAS=<alias> gradle assembleRelease
Signing key purani wali hi honi chahiye (cert SHA-256 671a8864...b748b709), warna installed apps par update nahi chadhega.
Key repo me kabhi commit mat karo.
