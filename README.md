# CASEVAC marketing site

Static site for CASEVAC: Nearest Trauma Center. Prepared for GitHub Pages at https://casevac.app/.

## Pages

- `index.html` — marketing home (hero, features, Free vs Pro, privacy, FAQ, 911 disclaimer)
- `privacy.html` — privacy policy, written to match the app’s current code
- `terms.html` — terms of use, Apple standard EULA, subscription auto-renew terms
- `support.html` — support page

## Local preview

Open `index.html` in a browser, or from this folder:

```
python3 -m http.server 8080
```

Then visit http://localhost:8080

## TODOs before going public

1. **Support email.** Legal and support pages now use `support@casevac.app`. Confirm the inbox is live before treating it as a public contact address.
2. **App Store URL.** The “Coming soon to the App Store” badge is not a link. After the app is live, turn it into a real App Store link. Do not use a placeholder URL.
3. **Device screenshots.** This draft uses the app icon only, not product shots. When build 23 screenshots are in hand, add captioned iPhone and iPad images to the hero or a gallery.
4. **Seller name.** Legal pages name Casevac Systems, LLC, a Texas limited liability company. Apple’s App Store seller name is set in the Apple Developer account and must be changed there (organization enrollment).
5. **ProConfig URLs.** Done in build 24: `ProConfig.legalBaseURL` is `https://casevac.app`.
6. **Search indexing.** Done at launch: `robots.txt` allows all, `sitemap.xml` lists the public pages, and the `noindex, nofollow` meta tags have been removed.
7. **This is not legal advice.** Have a lawyer review privacy.html and terms.html before App Store submission.

Prices: CASEVAC Pro is $9.99/month or $79.99/year (U.S.), each with a 1-week free trial (app build 26). Request Air Medical (build 24) is described in the Air support section of index.html.

## App screenshots

The home page hero uses the 40-second widescreen promo in `video/` (H.264 MP4, VP9 and AV1 WebM, plus poster stills). The “In the app” gallery uses the files in `img/screens/`. To swap in real device shots later, replace those files (keep the same names, both `.webp` and `.png`). See `img/screens/README.md`.
