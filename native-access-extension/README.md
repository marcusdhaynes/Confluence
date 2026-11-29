# Confluence Native Access (.mext companion)

Purpose: one-click, zero-prompt screen access in Confluence for a friend
who has already been granted access permissions.

How it works:
- The actual capture and streaming live in Minternet itself
  (Settings -> Confluence screen access): WebView2 extensions cannot
  capture the desktop silently, so Minternet's native host watches for
  Confluence screen requests, captures the screen with system sound and
  answers over WebRTC. The host signs in once; after that no click is
  ever needed on the host PC.
- This extension is the companion inside the browser: it declares the
  Confluence settings section and, on the Confluence site, closes the
  web "share your screen?" prompt if it appears (the native host is
  already handling the request) and notes that native access is on.

Install (host PC, Windows, Minternet):
1. Update Minternet to the build that includes the native screen
   access host.
2. Minternet Settings -> Confluence screen access: sign in once with
   the Somniel/Confluence account and leave access enabled.
3. Settings -> Extensions -> Import (.mext or .zip): choose
   Confluence-Native-Access.mext. Restart Minternet when asked.

After that: the viewer opens Confluence, presses Access on the host's
People card, and the screen appears. Nothing to click on the host PC.
