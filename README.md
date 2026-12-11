# Sprix Browser

A lightweight Arabic, mobile-first browser-style PWA that opens Sprix Portal by default.

## Deploy
Import this repository/branch into Vercel as a static site. No build command is required; output directory is the repository root.

## Important limitation
This is a browser-style web app, not a full Chromium browser. External websites can block iframe embedding with their own security headers or login-cookie policies. When that happens, use the direct-open link. A web page cannot override those protections or guarantee that an external site will work embedded.